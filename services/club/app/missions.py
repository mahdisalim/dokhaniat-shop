"""Customer mission API and the internal event hooks used by trusted services."""
from __future__ import annotations
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session
from app.db import get_db
from app.points import core
from app.points.models import (ClubAccount, ClubLedger, ClubSettings, Mission, MissionEvent, MissionProgress)
from app.points.missions_engine import track_external, finalize_due, _period
from app.subscriptions import _internal
from app.points.api import _user_id
from app.admin import require_admin

router = APIRouter(tags=["missions"])


def _active_cfg(db: Session):
    cfg = core.get_settings(db)
    if not cfg.enabled: raise HTTPException(404, detail={"code": "club_disabled"})
    return cfg


def _target(mission: Mission) -> int:
    import json
    try: params = json.loads(mission.params_json or "{}")
    except (TypeError, ValueError): params = {}
    return max(1, int(params.get("target_count") or params.get("count") or (3 if mission.type == "orders_in_month" else 1)))


@router.get("/club/missions")
def list_my_missions(user_id: int = Depends(_user_id), db: Session = Depends(get_db)):
    _active_cfg(db)
    now = datetime.now(timezone.utc)
    missions = db.query(Mission).filter(Mission.is_active.is_(True),
        (Mission.starts_at.is_(None) | (Mission.starts_at <= now)),
        (Mission.ends_at.is_(None) | (Mission.ends_at >= now))).order_by(Mission.id).all()
    rows = []
    for mission in missions:
        progress = db.query(MissionProgress).filter_by(mission_id=mission.id, user_id=user_id,
            period_key=_period(mission.type, now)).first()
        target = _target(mission)
        can_claim = bool(progress and progress.completed_at and not progress.claimed_at and
                         progress.claimable_until and progress.claimable_until >= now)
        rows.append({"id": mission.id, "type": mission.type, "params": _safe_params(mission),
            "points": int(mission.points or 0), "target_count": target,
            "count": int(progress.count or 0) if progress else 0,
            "period_key": progress.period_key if progress else "",
            "completed_at": progress.completed_at.isoformat() if progress and progress.completed_at else None,
            "claimable_until": progress.claimable_until.isoformat() if progress and progress.claimable_until else None,
            "claimed_at": progress.claimed_at.isoformat() if progress and progress.claimed_at else None,
            "can_claim": can_claim})
    return rows


def _safe_params(mission):
    import json
    try: return json.loads(mission.params_json or "{}")
    except (TypeError, ValueError): return {}


@router.post("/club/missions/{mission_id}/claim")
def claim(mission_id: int, user_id: int = Depends(_user_id), db: Session = Depends(get_db)):
    _active_cfg(db)
    mission = db.get(Mission, mission_id)
    if not mission or not mission.is_active: raise HTTPException(404, detail={"code": "mission_not_found"})
    now = datetime.now(timezone.utc)
    progress = db.query(MissionProgress).filter_by(mission_id=mission_id, user_id=user_id).filter(
        MissionProgress.completed_at.is_not(None)).order_by(MissionProgress.completed_at.desc()).first()
    if not progress: raise HTTPException(409, detail={"code": "mission_not_completed"})
    if progress.claimed_at: raise HTTPException(409, detail={"code": "mission_already_claimed"})
    if not progress.claimable_until or progress.claimable_until < now:
        raise HTTPException(410, detail={"code": "mission_claim_expired"})
    ref_type = f"mission:{mission_id}"
    if mission.yearly_cap:
        since = now - timedelta(days=365)
        count = db.query(func.count(ClubLedger.id)).filter(ClubLedger.user_id == user_id,
            ClubLedger.kind == "mission_claim", ClubLedger.ref_type == ref_type,
            ClubLedger.created_at >= since).scalar() or 0
        if count >= int(mission.yearly_cap): raise HTTPException(429, detail={"code": "mission_yearly_cap"})
    account = core.ensure_account(db, user_id)
    points = max(0, int(mission.points or 0))
    prior = db.query(ClubLedger.id).filter_by(kind="mission_claim", ref_type=ref_type, ref_id=progress.id).first()
    if prior:
        progress.claimed_at = progress.claimed_at or now
        db.commit()
        raise HTTPException(409, detail={"code": "mission_already_claimed"})
    account.balance_cache = int(account.balance_cache or 0) + points
    db.add(ClubLedger(user_id=user_id, kind="mission_claim", channel="retail", points=points,
        ref_type=ref_type, ref_id=progress.id, note="Mission points claim", actor="customer"))
    progress.claimed_at = now
    db.commit()
    return {"mission_id": mission_id, "points": points, "balance": int(account.balance_cache)}


class ExternalEventIn(BaseModel):
    user_id: int = Field(ge=1)
    event_type: str = Field(pattern="^(verified_review|subscription_purchase)$")
    ref_id: str = Field(min_length=1, max_length=80)
    product_id: int | None = Field(default=None, ge=1)


@router.post("/internal/club/missions/events", dependencies=[Depends(_internal)])
def external_event(body: ExternalEventIn, db: Session = Depends(get_db)):
    _active_cfg(db)
    created = track_external(db, user_id=body.user_id, event_type=body.event_type,
        ref_id=body.ref_id, product_id=body.product_id)
    finalized = finalize_due(db)
    db.commit()
    return {"created": created, "finalized": finalized}


@router.get("/admin/club/missions/status")
def mission_status(_admin: dict = Depends(require_admin), db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    cfg = db.get(ClubSettings, 1)
    lag = int((now - cfg.worker_last_run_at).total_seconds()) if cfg and cfg.worker_last_run_at else None
    return {"active_missions": db.query(func.count(Mission.id)).filter_by(is_active=True).scalar() or 0,
        "pending_events": db.query(func.count(MissionEvent.id)).filter(MissionEvent.status == "pending").scalar() or 0,
        "due_events": db.query(func.count(MissionEvent.id)).filter(MissionEvent.status == "pending",
            MissionEvent.finalize_at <= now).scalar() or 0,
        "claimable_progress": db.query(func.count(MissionProgress.id)).filter(
            MissionProgress.completed_at.is_not(None), MissionProgress.claimed_at.is_(None),
            MissionProgress.claimable_until >= now).scalar() or 0,
        "worker_last_run_at": cfg.worker_last_run_at.isoformat() if cfg and cfg.worker_last_run_at else None,
        "worker_lag_seconds": lag, "checked_at": now.isoformat()}


