"""Idempotent mission qualification, Jalali periods and delayed progress finalization."""
from __future__ import annotations
import json
from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import Session
from app.jalali import TEHRAN, to_jalali
from app.points.models import Mission, MissionEvent, MissionProgress, ClubSettings


def _period(kind: str, at: datetime) -> str:
    jy, jm, _ = to_jalali(*at.astimezone(TEHRAN).timetuple()[:3])
    if kind == "first_order": return "lifetime"
    if kind == "verified_review": return f"{jy:04d}"
    if kind == "orders_in_month": return f"{jy:04d}-{jm:02d}"
    return "campaign"


def _params(row: Mission) -> dict:
    try: return json.loads(row.params_json or "{}")
    except (ValueError, TypeError): return {}


def _event(db: Session, row: Mission, user_id: int, ref_type: str, ref_id: str,
           event_at: datetime, finalize_at: datetime, product_id: int | None = None) -> bool:
    found = db.query(MissionEvent.id).filter_by(mission_id=row.id, ref_type=ref_type, ref_id=ref_id).first()
    if found: return False
    db.add(MissionEvent(mission_id=row.id, user_id=user_id, period_key=_period(row.type, event_at),
        ref_type=ref_type, ref_id=ref_id, product_id=product_id, event_at=event_at, finalize_at=finalize_at))
    # The worker can encounter the same feed row more than once in one batch.
    # Flush here because its sessions may disable autoflush.
    db.flush()
    return True


def track_order(db: Session, order: dict, cfg: ClubSettings, now: datetime | None = None) -> int:
    """Store completed orders and product buys once; reward only after return window."""
    now = now or datetime.now(timezone.utc)
    vendor_orders = order.get("vendor_orders") or []
    if not vendor_orders: return 0
    if any((vo.get("status") or "") not in {"delivered", "completed"} for vo in vendor_orders):
        db.query(MissionEvent).filter(MissionEvent.ref_type == "order",
            MissionEvent.ref_id == str(order.get("order_id")), MissionEvent.status == "pending").update(
                {"status": "reversed"}, synchronize_session=False)
        return 0
    delivered = [datetime.fromisoformat((vo.get("delivered_at") or now.isoformat()).replace("Z", "+00:00"))
                 for vo in vendor_orders]
    delivered_at = max(d if d.tzinfo else d.replace(tzinfo=timezone.utc) for d in delivered)
    due = delivered_at + timedelta(days=max(0, int(cfg.return_window_days or 0)))
    rows = db.query(Mission).filter(Mission.is_active.is_(True),
        (Mission.starts_at.is_(None) | (Mission.starts_at <= now)),
        (Mission.ends_at.is_(None) | (Mission.ends_at >= now)),
        Mission.type.in_(("first_order", "orders_in_month", "buy_product"))).all()
    added = 0
    for mission in rows:
        if mission.type in {"first_order", "orders_in_month"}:
            added += int(_event(db, mission, int(order["user_id"]), "order", str(order["order_id"]), delivered_at, due))
            continue
        params = _params(mission)
        wanted = params.get("product_id")
        for vo in vendor_orders:
            for item in vo.get("items") or []:
                product_id = int(item.get("product_id") or 0)
                if not product_id or (wanted and int(wanted) != product_id): continue
                ref = f"{order['order_id']}:{item.get('id') or product_id}"
                added += int(_event(db, mission, int(order["user_id"]), "order_item", ref, delivered_at, due, product_id))
    return added


def track_external(db: Session, *, user_id: int, event_type: str, ref_id: str,
                   product_id: int | None = None, now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    rows = db.query(Mission).filter_by(type=event_type, is_active=True).filter(
        (Mission.starts_at.is_(None) | (Mission.starts_at <= now)),
        (Mission.ends_at.is_(None) | (Mission.ends_at >= now))).all()
    added = 0
    for mission in rows:
        if event_type == "verified_review":
            wanted = _params(mission).get("product_id")
            if wanted and int(wanted) != int(product_id or 0): continue
        added += int(_event(db, mission, user_id, event_type, str(ref_id), now, now, product_id))
    return added


def finalize_due(db: Session, now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    events = db.query(MissionEvent).filter_by(status="pending").filter(MissionEvent.finalize_at <= now).order_by(MissionEvent.id).all()
    completed = 0
    for event in events:
        mission = db.get(Mission, event.mission_id)
        if not mission or not mission.is_active:
            event.status, event.processed_at = "ignored", now
            continue
        progress = db.query(MissionProgress).filter_by(mission_id=mission.id, user_id=event.user_id,
            period_key=event.period_key).first()
        if progress is None:
            progress = MissionProgress(mission_id=mission.id, user_id=event.user_id,
                period_key=event.period_key, count=0)
            db.add(progress); db.flush()
        event.status, event.processed_at = "qualified", now
        progress.count = int(progress.count or 0) + 1
        params = _params(mission)
        target = max(1, int(params.get("target_count") or params.get("count") or (3 if mission.type == "orders_in_month" else 1)))
        if progress.count >= target and progress.completed_at is None:
            progress.completed_at = now
            progress.claimable_until = now + timedelta(days=max(0, int(mission.claim_days or 0)))
            completed += 1
    return completed
