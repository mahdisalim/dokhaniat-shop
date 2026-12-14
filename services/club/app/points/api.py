import jwt
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func
from sqlalchemy.orm import Session
from app.config import settings
from app.identity_security import decode_access_token, require_customer
from app.db import get_db
from app.points import core
from app.points.models import ClubBatch, ClubLedger, ClubOrderSync, ClubTier, WholesaleTier

router = APIRouter()
bearer = HTTPBearer(auto_error=False)


def _user_id(creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> int:
    if creds is None:
        raise HTTPException(401, detail={"code": "auth_required"})
    try:
        payload = require_customer(decode_access_token(creds.credentials))
        if payload.get("type") != "access":
            raise ValueError("not an access token")
        return int(payload["sub"])
    except Exception as exc:
        raise HTTPException(401, detail={"code": "invalid_token"}) from exc


@router.get("/status")
def club_status(db: Session = Depends(get_db)):
    settings = core.get_settings(db)
    db.commit()
    if not settings.enabled:
        return {"enabled": False, "message_fa": "باشگاه فعال نیست"}
    return {"enabled": True}


@router.get("/me")
def club_me(user_id: int = Depends(_user_id), db: Session = Depends(get_db)):
    cfg = core.get_settings(db)
    now = datetime.now(timezone.utc)
    if not cfg.enabled:
        return {"enabled": False, "balance": 0, "pending_points": 0, "expiring_points_30d": 0,
                "tier": None, "recent_ledger": []}
    account = core.ensure_account(db, user_id)
    tier = db.get(ClubTier, account.tier_id) if account.tier_id else None
    pending = db.query(func.coalesce(func.sum(ClubBatch.points_total), 0)).filter(
        ClubBatch.user_realm == "customer", ClubBatch.user_id == user_id, ClubBatch.status == "pending").scalar() or 0
    expiring = db.query(func.coalesce(func.sum(ClubBatch.points_left), 0)).filter(
        ClubBatch.user_realm == "customer", ClubBatch.user_id == user_id, ClubBatch.status == "available", ClubBatch.points_left > 0,
        ClubBatch.expires_at.is_not(None), ClubBatch.expires_at > now,
        ClubBatch.expires_at <= now + timedelta(days=30)).scalar() or 0
    ledger = db.query(ClubLedger).filter_by(user_realm="customer", user_id=user_id).order_by(
        ClubLedger.created_at.desc(), ClubLedger.id.desc()).limit(30).all()
    db.commit()
    return {"enabled": True, "balance": core.balance(db, user_id, now), "pending_points": int(pending),
            "expiring_points_30d": int(expiring),
            "tier": ({"id": tier.id, "name_fa": tier.name_fa, "min_spend_toman": tier.min_spend_toman,
                      "earn_multiplier_percent": tier.earn_multiplier_percent} if tier else None),
            "recent_ledger": [{"id": row.id, "kind": row.kind, "channel": row.channel, "points": row.points,
                               "note": row.note, "created_at": row.created_at.isoformat() if row.created_at else None}
                              for row in ledger]}


@router.get("/me/wholesale")
def wholesale_me(user_id: int = Depends(_user_id), db: Session = Depends(get_db)):
    cfg = core.get_settings(db)
    now = datetime.now(timezone.utc)
    window_days = max(0, int(cfg.wholesale_window_days or 0))
    enabled = bool(cfg.enabled and cfg.wholesale_tiers_enabled and window_days > 0)
    spend_since = now - timedelta(days=window_days) if enabled else now
    spend = int(db.query(func.coalesce(func.sum(ClubOrderSync.eligible_base_toman), 0)).filter(
        ClubOrderSync.user_id == user_id, ClubOrderSync.channel == "wholesale",
        ClubOrderSync.eligible_at >= spend_since, ClubOrderSync.eligible_at <= now,
        ClubOrderSync.skipped_reason != "self_dealing").scalar() or 0) if enabled else 0
    tiers = db.query(WholesaleTier).filter(WholesaleTier.active.is_(True)).order_by(
        WholesaleTier.min_spend_toman, WholesaleTier.sort_order, WholesaleTier.id).all()
    tiers = tiers if enabled else []
    tier = max((row for row in tiers if row.min_spend_toman <= spend),
               key=lambda row: (row.min_spend_toman, -row.sort_order, -row.id), default=None)
    next_tier = next((row for row in tiers if row.min_spend_toman > spend), None)
    ledger = db.query(ClubLedger).filter(ClubLedger.user_realm == "customer", ClubLedger.user_id == user_id,
        ClubLedger.channel == "wholesale").order_by(ClubLedger.created_at.desc(), ClubLedger.id.desc()).limit(30).all()
    pending = int(db.query(func.coalesce(func.sum(ClubBatch.points_total), 0)).filter(
        ClubBatch.user_realm == "customer", ClubBatch.user_id == user_id, ClubBatch.channel == "wholesale", ClubBatch.status == "pending").scalar() or 0)
    points = int(db.query(func.coalesce(func.sum(ClubBatch.points_left), 0)).filter(
        ClubBatch.user_realm == "customer", ClubBatch.user_id == user_id, ClubBatch.channel == "wholesale", ClubBatch.status == "available",
        (ClubBatch.expires_at.is_(None)) | (ClubBatch.expires_at > now)).scalar() or 0)
    db.commit()
    return {"enabled": bool(cfg.b2b_points_enabled), "tiers_enabled": enabled,
            "window_days": window_days, "balance": max(0, points) if cfg.b2b_points_enabled else 0,
            "pending_points": pending if cfg.b2b_points_enabled else 0, "spend_window_toman": spend,
            "spend_365d_toman": spend,
            "tier": ({"id": tier.id, "name_fa": tier.name_fa, "discount_percent": tier.discount_percent,
                      "discount_cap_toman": tier.discount_cap_toman} if tier else None),
            "next_tier": ({"id": next_tier.id, "name_fa": next_tier.name_fa,
                           "min_spend_toman": next_tier.min_spend_toman,
                           "remaining_toman": max(0, next_tier.min_spend_toman - spend)} if next_tier else None),
            "recent_ledger": [{"id": row.id, "kind": row.kind, "points": row.points,
                               "note": row.note, "created_at": row.created_at.isoformat() if row.created_at else None}
                              for row in ledger] if cfg.b2b_points_enabled else []}
