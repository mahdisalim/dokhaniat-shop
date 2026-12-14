"""Customer referral APIs; order ownership and eligibility stay in the Orders service."""
from __future__ import annotations

import re
import secrets
from datetime import datetime, timezone

import httpx
import jwt
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.identity_security import decode_access_token, require_customer
from app.db import get_db
from app.points import core
from app.points.models import (
    ClubBatch,
    ClubLedger,
    ClubOrderSync,
    ClubReferral,
    ClubReferralCampaign,
    ClubReferralCode,
)

router = APIRouter(tags=["club-referrals"])
bearer = HTTPBearer(auto_error=False)
_ALPHA = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def _auth_payload(creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> dict:
    if creds is None:
        raise HTTPException(401, detail={"code": "auth_required"})
    try:
        payload = require_customer(decode_access_token(creds.credentials))
        if payload.get("type") != "access":
            raise ValueError("not an access token")
        int(payload["sub"])
        return payload
    except Exception as exc:
        raise HTTPException(401, detail={"code": "invalid_token"}) from exc


def _user_id(payload: dict = Depends(_auth_payload)) -> int:
    return int(payload["sub"])


def _aware(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def active_campaign(db: Session, now: datetime | None = None) -> ClubReferralCampaign | None:
    now = now or datetime.now(timezone.utc)
    rows = db.query(ClubReferralCampaign).filter(ClubReferralCampaign.active.is_(True)).order_by(
        ClubReferralCampaign.id.desc()).all()
    for row in rows:
        starts_at, ends_at = _aware(row.starts_at), _aware(row.ends_at)
        if starts_at and starts_at > now:
            continue
        if ends_at and ends_at <= now:
            continue
        return row
    return None


def referral_code_of(db: Session, user_id: int) -> str:
    existing = db.get(ClubReferralCode, int(user_id))
    if existing:
        return existing.code
    for _ in range(20):
        code = "".join(secrets.choice(_ALPHA) for _ in range(7))
        row = ClubReferralCode(user_id=int(user_id), code=code)
        try:
            with db.begin_nested():
                db.add(row)
                db.flush()
            return code
        except IntegrityError:
            existing = db.get(ClubReferralCode, int(user_id))
            if existing:
                return existing.code
    raise HTTPException(503, detail={"code": "referral_code_unavailable",
                                     "message_fa": "ساخت کد دعوت فعلاً ممکن نشد"})


def _orders_get(path: str, params: dict | None = None) -> dict:
    base = settings.orders_service_url.strip().rstrip("/")
    token = settings.internal_api_token.strip()
    if not base or not token:
        raise HTTPException(503, detail={"code": "orders_service_unavailable",
                                         "message_fa": "بررسی سفارش‌ها فعلاً در دسترس نیست"})
    try:
        response = httpx.get(f"{base}{path}", params=params,
                             headers={"X-Internal-Token": token}, timeout=5.0)
        response.raise_for_status()
        payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(503, detail={"code": "orders_service_unavailable",
                                         "message_fa": "بررسی سفارش‌ها فعلاً در دسترس نیست"}) from exc
    if not isinstance(payload, dict):
        raise HTTPException(503, detail={"code": "orders_service_unavailable",
                                         "message_fa": "پاسخ سرویس سفارش‌ها معتبر نیست"})
    return payload


def _campaign_side(campaign: ClubReferralCampaign, side: str) -> dict:
    kind = str(getattr(campaign, f"{side}_kind") or "none")
    result: dict = {"kind": kind}
    if kind == "points":
        result["points"] = max(0, int(getattr(campaign, f"{side}_points") or 0))
    elif kind == "code":
        result.update({
            "discount_kind": getattr(campaign, f"{side}_discount_kind") or "",
            "discount_value": max(0, int(getattr(campaign, f"{side}_discount_value") or 0)),
            "max_cap_toman": getattr(campaign, f"{side}_max_cap_toman"),
            "min_order_toman": getattr(campaign, f"{side}_min_order_toman"),
            "code_valid_days": max(0, int(getattr(campaign, f"{side}_code_valid_days") or 0)),
        })
    return result


def _status_fa(status: str) -> str:
    return {
        "registered": "در انتظار سفارش تحویل‌شده",
        "pending": "در حال بررسی مهلت مرجوعی",
        "rewarded": "پاداش ثبت شد",
        "rejected": "واجد شرایط نشد",
    }.get(status, "در انتظار بررسی")


class ClaimBody(BaseModel):
    code: str = Field(min_length=3, max_length=32)


@router.get("/me/referral")
def my_referral(user_id: int = Depends(_user_id), db: Session = Depends(get_db)):
    cfg = core.get_settings(db)
    if not cfg.enabled:
        return {"enabled": False, "active": False, "campaign": None, "code": None,
                "link_path": None, "referrals": [], "claimed_referral": None}

    campaign = active_campaign(db)
    ready = campaign is not None and cfg.return_window_days is not None
    code = referral_code_of(db, user_id) if ready else None
    invited = db.query(ClubReferral).filter(ClubReferral.inviter_user_id == user_id).order_by(
        ClubReferral.created_at.desc(), ClubReferral.id.desc()).limit(200).all()
    claim = db.query(ClubReferral).filter(ClubReferral.invitee_user_id == user_id).first()
    db.commit()
    return {
        "enabled": True,
        "active": ready,
        "campaign": ({
            "name_fa": campaign.name_fa,
            "inviter": _campaign_side(campaign, "inviter"),
            "invitee": _campaign_side(campaign, "invitee"),
            "max_rewards_per_inviter": campaign.max_rewards_per_inviter,
        } if campaign else None),
        "code": code,
        "link_path": f"/?ref={code}" if code else None,
        "referrals": [{
            "id": row.id,
            "status": row.status,
            "status_fa": _status_fa(row.status),
            "reject_reason": row.reject_reason or "",
            "reward_note": row.inviter_reward_note or "",
            "reward_code": row.inviter_reward_code,
            "created_at": row.created_at.isoformat() if row.created_at else None,
        } for row in invited],
        "claimed_referral": ({
            "status": claim.status,
            "status_fa": _status_fa(claim.status),
            "reject_reason": claim.reject_reason or "",
            "reward_code": claim.invitee_reward_code,
            "created_at": claim.created_at.isoformat() if claim.created_at else None,
        } if claim else None),
    }


@router.post("/referral/claim")
def claim_referral(body: ClaimBody, payload: dict = Depends(_auth_payload),
                   user_id: int = Depends(_user_id), db: Session = Depends(get_db)):
    if str(payload.get("role") or "").lower() in {"admin", "super_admin"}:
        raise HTTPException(409, detail={"code": "referral_admin_forbidden",
                                         "message_fa": "حساب مدیر نمی‌تواند کد دعوت ثبت کند"})
    cfg = core.get_settings(db)
    if not cfg.enabled:
        raise HTTPException(409, detail={"code": "club_disabled", "message_fa": "باشگاه فعال نیست"})
    campaign = active_campaign(db)
    if campaign is None:
        raise HTTPException(409, detail={"code": "referral_no_campaign",
                                         "message_fa": "در حال حاضر طرح دعوت دوستان فعالی نیست"})
    if cfg.return_window_days is None:
        raise HTTPException(409, detail={"code": "referral_not_configured",
                                         "message_fa": "تنظیم مهلت مرجوعی باشگاه کامل نشده است"})

    code = re.sub(r"[^A-Za-z0-9]", "", body.code or "").upper()
    owner = db.query(ClubReferralCode).filter(ClubReferralCode.code == code).first() if code else None
    if owner is None:
        raise HTTPException(404, detail={"code": "referral_invalid", "message_fa": "کد دعوت معتبر نیست"})
    if int(owner.user_id) == user_id:
        raise HTTPException(409, detail={"code": "referral_self", "message_fa": "نمی‌توانید از کد دعوت خودتان استفاده کنید"})
    if db.query(ClubReferral.id).filter(ClubReferral.invitee_user_id == user_id).first():
        raise HTTPException(409, detail={"code": "referral_exists", "message_fa": "کد دعوت قبلاً برای حساب شما ثبت شده است"})

    eligibility = _orders_get(f"/internal/club/users/{user_id}/eligibility")
    if eligibility.get("eligible") is not True:
        raise HTTPException(409, detail={"code": "referral_not_new_customer",
                                         "message_fa": "کد دعوت فقط برای مشتریان پیش از اولین سفارش است"})

    row = ClubReferral(campaign_id=campaign.id, inviter_user_id=int(owner.user_id), invitee_user_id=user_id,
                       status="registered")
    try:
        with db.begin_nested():
            db.add(row)
            db.flush()
    except IntegrityError as exc:
        existing = db.query(ClubReferral.id).filter(ClubReferral.invitee_user_id == user_id).first()
        if existing:
            raise HTTPException(409, detail={"code": "referral_exists",
                                             "message_fa": "کد دعوت قبلاً برای حساب شما ثبت شده است"}) from exc
        raise
    db.commit()
    return {"ok": True, "referral_id": row.id, "status": row.status,
            "message_fa": "کد دعوت ثبت شد؛ پاداش پس از سفارش تحویل‌شده بررسی می‌شود"}


@router.get("/me/orders/{order_id}")
def order_points(order_id: int, user_id: int = Depends(_user_id), db: Session = Depends(get_db)):
    cfg = core.get_settings(db)
    if not cfg.enabled:
        return {"enabled": False}
    ownership = _orders_get(f"/internal/club/users/{user_id}/orders/{order_id}/ownership")
    if ownership.get("owned") is not True:
        raise HTTPException(404, detail={"code": "order_not_found"})

    syncs = db.query(ClubOrderSync).filter_by(order_id=order_id, user_id=user_id).all()
    batches: list[tuple[ClubOrderSync, ClubBatch]] = []
    for sync in syncs:
        batch = db.query(ClubBatch).filter_by(vendor_order_id=sync.vendor_order_id, user_id=user_id).first()
        if batch:
            batches.append((sync, batch))
    batch_ids = [batch.id for _, batch in batches]
    spent = 0
    if batch_ids:
        spent = int(db.query(func.coalesce(func.sum(ClubLedger.points), 0)).filter(
            ClubLedger.user_realm == "customer", ClubLedger.user_id == user_id, ClubLedger.kind == "spend", ClubLedger.points < 0,
            ClubLedger.batch_id.in_(batch_ids)).scalar() or 0) * -1
    earned = sum(max(0, int(batch.points_total) - int(sync.reversed_points or 0))
                 for sync, batch in batches if batch.status in {"available", "expired"})
    pending = sum(max(0, int(batch.points_total)) for _, batch in batches if batch.status == "pending")
    due = [batch.finalize_at for _, batch in batches if batch.status == "pending" and batch.finalize_at]
    states = [batch.status for _, batch in batches]
    if pending and earned:
        state = "mixed"
    elif pending:
        state = "pending"
    elif earned:
        state = "available"
    elif states and all(value == "reversed" for value in states):
        state = "reversed"
    else:
        state = "none"
    return {"enabled": True, "points_earned": earned, "pending_points": pending,
            "spent_points": spent, "state": state,
            "finalize_at": min(due).isoformat() if due else None}
