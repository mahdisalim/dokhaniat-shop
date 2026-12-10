import jwt
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func
from sqlalchemy.orm import Session
from app.config import settings
from app.db import get_db
from app.points import core
from app.points.models import ClubBatch, ClubLedger, ClubTier

router = APIRouter()
bearer = HTTPBearer(auto_error=False)


def _user_id(creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> int:
    if creds is None:
        raise HTTPException(401, detail={"code": "auth_required"})
    try:
        payload = jwt.decode(creds.credentials, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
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
        ClubBatch.user_id == user_id, ClubBatch.status == "pending").scalar() or 0
    expiring = db.query(func.coalesce(func.sum(ClubBatch.points_left), 0)).filter(
        ClubBatch.user_id == user_id, ClubBatch.status == "available", ClubBatch.points_left > 0,
        ClubBatch.expires_at.is_not(None), ClubBatch.expires_at > now,
        ClubBatch.expires_at <= now + timedelta(days=30)).scalar() or 0
    ledger = db.query(ClubLedger).filter_by(user_id=user_id).order_by(
        ClubLedger.created_at.desc(), ClubLedger.id.desc()).limit(30).all()
    db.commit()
    return {"enabled": True, "balance": core.balance(db, user_id, now), "pending_points": int(pending),
            "expiring_points_30d": int(expiring),
            "tier": ({"id": tier.id, "name_fa": tier.name_fa, "min_spend_toman": tier.min_spend_toman,
                      "earn_multiplier_percent": tier.earn_multiplier_percent} if tier else None),
            "recent_ledger": [{"id": row.id, "kind": row.kind, "channel": row.channel, "points": row.points,
                               "note": row.note, "created_at": row.created_at.isoformat() if row.created_at else None}
                              for row in ledger]}
