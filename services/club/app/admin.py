"""Authenticated administration API for customer club configuration."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

import jwt
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import settings
from app.identity_security import decode_access_token, require_admin as require_admin_principal
from app.db import get_db
from app.jalali import TEHRAN, to_jalali
from app.points import core, engine as points_engine
from app.points.models import (ClubAccount, ClubBatch, ClubLedger, ClubOrderSync, ClubReferral,
    ClubReferralCampaign, ClubReward, ClubRewardPurchase, ClubSettings, ClubTier, EarlyAccessItem,
    Mission, PlanLevel, PlanPerk, PlanPrice, Subscription, SubscriptionPerkUsage, WholesaleTier)
from app.subscriptions import PERK_TYPES

router = APIRouter(prefix="/admin/club", tags=["club-admin"])
bearer = HTTPBearer(auto_error=False)
ALLOWED_MISSION_TYPES = {"first_order", "orders_in_month", "verified_review", "buy_product", "subscription_purchase"}


def require_admin(creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> dict:
    if creds is None:
        raise HTTPException(401, detail="برای ادامه وارد حساب مدیر شوید")
    try:
        payload = decode_access_token(creds.credentials)
    except jwt.InvalidTokenError as exc:
        raise HTTPException(401, detail="نشست شما نامعتبر است؛ دوباره وارد شوید") from exc
    if payload.get("type") != "access":
        raise HTTPException(401, detail="نشست شما نامعتبر است؛ دوباره وارد شوید")
    if payload.get("role") not in ("super_admin", "admin"):
        raise HTTPException(403, detail="دسترسی فقط برای مدیر فروشگاه مجاز است")
    require_admin_principal(payload)
    return payload


def _out(row: Any, omit: tuple[str, ...] = ()) -> dict:
    return {key: value for key, value in vars(row).items()
            if not key.startswith("_") and key not in omit}


def _settings(db: Session) -> ClubSettings:
    return core.get_settings(db)


def _require(row: Any, kind: str):
    if row is None:
        raise HTTPException(404, detail={"code": f"{kind}_not_found"})
    return row


class SettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool | None = None
    club_title_fa: str | None = Field(None, max_length=120)
    terms_text_fa: str | None = None
    earn_every_toman: int | None = Field(None, ge=1)
    earn_points: int | None = Field(None, ge=1)
    points_cap_per_order: int | None = Field(None, ge=0)
    return_window_days: int | None = Field(None, ge=0, le=365)
    earn_on_quote_orders: bool | None = None
    expiry_days: int | None = Field(None, ge=1, le=3650)
    expiry_notice_enabled: bool | None = None
    expiry_notice_days: int | None = Field(None, ge=1, le=365)
    code_prefix: str | None = Field(None, max_length=12)
    cancel_refund_mode: Literal["points", "manual"] | None = None
    tiers_enabled: bool | None = None
    tier_window_days: int | None = Field(None, ge=1, le=3650)
    tier_grace_days: int | None = Field(None, ge=0, le=3650)
    payment_grace_seconds: int | None = Field(None, ge=0)
    vendor_program_enabled: bool | None = None
    wholesale_tiers_enabled: bool | None = None
    wholesale_window_days: int | None = Field(None, ge=0, le=3650)
    affiliate_enabled: bool | None = None
    affiliate_attribution_days: int | None = Field(None, ge=0)
    affiliate_points_per_toman: int | None = Field(None, ge=0)


class B2BPointsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool
    toman_per_point: int | None = Field(None, ge=1)
    cap_per_order: int | None = Field(None, ge=0)
    quote_earn: bool = False


class PlanLevelIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=2, max_length=48, pattern=r"^[a-z0-9_-]+$")
    title_fa: str = Field(min_length=1, max_length=120)
    description_fa: str = Field("", max_length=2000)
    trial_days: int = Field(0, ge=0, le=365)
    featured: bool = False
    active: bool = False
    sort_order: int = 0


class PlanPriceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    duration_months: Literal[1, 3, 12]
    price_toman: int = Field(ge=0)
    discount_type: Literal["none", "percent", "fixed"] = "none"
    discount_value: int = Field(0, ge=0)
    discount_starts_at: datetime | None = None
    discount_ends_at: datetime | None = None
    active: bool = False

    @model_validator(mode="after")
    def validate_discount(self):
        if self.discount_type == "percent" and self.discount_value > 100:
            raise ValueError("discount percentage must be at most 100")
        if self.discount_type == "fixed" and self.discount_value > self.price_toman:
            raise ValueError("fixed discount cannot exceed the base price")
        if self.discount_type == "none" and self.discount_value != 0:
            raise ValueError("discount value must be zero when discount type is none")
        if self.discount_starts_at and self.discount_ends_at:
            if self.discount_starts_at > self.discount_ends_at:
                raise ValueError("discount end must not precede its start")
        return self


class PlanPerkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: str
    params: dict = Field(default_factory=dict)
    sort_order: int = 0


class GrantIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: int = Field(ge=1)
    plan_id: int = Field(ge=1)
    days: int = Field(ge=1, le=3650)
    reason: str = Field(min_length=3, max_length=255)


class AdjustmentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: int = Field(ge=1)
    user_realm: str = Field(default="customer", pattern="^(customer|creator)$")
    points: int
    reason: str = Field(min_length=3, max_length=255)

    @model_validator(mode="after")
    def nonzero(self):
        if self.points == 0:
            raise ValueError("points must not be zero")
        return self


def _parse_utc(value: Any) -> datetime | None:
    if value in (None, ""):
        return None
    try:
        parsed = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(422, detail={"code": "invalid_datetime"}) from exc
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)


def _validate_time_window(values: dict) -> None:
    start = _parse_utc(values.get("starts_at") or values.get("discount_starts_at"))
    end = _parse_utc(values.get("ends_at") or values.get("discount_ends_at"))
    if start and end and start > end:
        raise HTTPException(422, detail={"code": "invalid_date_range"})


@router.get("/settings")
def get_settings(_: dict = Depends(require_admin), db: Session = Depends(get_db)):
    row = _settings(db)
    db.commit()
    return _out(row)


@router.put("/settings")
def put_settings(body: SettingsIn, admin: dict = Depends(require_admin), db: Session = Depends(get_db)):
    row = db.get(ClubSettings, 1)
    is_new = row is None
    if row is None:
        # Validate against an unsaved disabled row so rejected settings do not
        # leave a partially-created settings record in the caller's session.
        row = ClubSettings(id=1, enabled=False, b2b_points_enabled=False)
    values = body.model_dump(exclude_unset=True)
    if values.get("affiliate_enabled") is True:
        attribution_days = values.get("affiliate_attribution_days", row.affiliate_attribution_days)
        points_per_toman = values.get("affiliate_points_per_toman", row.affiliate_points_per_toman)
        if int(attribution_days or 0) <= 0 or int(points_per_toman or 0) <= 0:
            raise HTTPException(422, detail={"code": "affiliate_configuration_required"})
    tiers_enabled = values.get("tiers_enabled", row.tiers_enabled)
    club_enabled = values.get("enabled", row.enabled)
    tier_window_days = values.get("tier_window_days", row.tier_window_days)
    if tiers_enabled and club_enabled and (tier_window_days is None or int(tier_window_days) <= 0):
        raise HTTPException(422, detail={"code": "tier_config_required",
                                         "message_fa": "برای فعال‌کردن سطح‌بندی، باشگاه و بازه خرید را تنظیم کنید"})
    if values.get("tiers_enabled") is True and not club_enabled:
        raise HTTPException(422, detail={"code": "tier_club_required",
                                         "message_fa": "برای فعال‌کردن سطح‌بندی، ابتدا باشگاه را فعال کنید"})
    if values.get("enabled") is True and not (values.get("earn_every_toman", row.earn_every_toman) and values.get("earn_points", row.earn_points)):
        raise HTTPException(422, detail={"code": "points_rate_required", "message_fa": "برای روشن‌کردن باشگاه، نرخ و مقدار امتیاز را ثبت کنید"})
    tiers_enabled = values.get("wholesale_tiers_enabled", row.wholesale_tiers_enabled)
    window_days = values.get("wholesale_window_days", row.wholesale_window_days)
    club_enabled = values.get("enabled", row.enabled)
    if tiers_enabled and (not club_enabled or int(window_days or 0) <= 0):
        raise HTTPException(422, detail={"code": "wholesale_tier_settings_required",
            "message_fa": "برای فعال‌کردن سطح عمده، باشگاه و بازهٔ زمانی خرید را تنظیم کنید"})
    if is_new:
        db.add(row)
    for key, value in values.items():
        setattr(row, key, value)
    if values.get("enabled") is True and row.activated_at is None:
        row.activated_at = datetime.now(timezone.utc)
    if values.get("enabled") is False:
        row.activated_at = None
    try:
        row.updated_by_admin_id = int(admin.get("sub"))
    except (TypeError, ValueError):
        row.updated_by_admin_id = None
    db.commit()
    db.refresh(row)
    return _out(row)


@router.get("/b2b-points-settings")
def get_b2b_points_settings(_: dict = Depends(require_admin), db: Session = Depends(get_db)):
    row = _settings(db)
    db.commit()
    return {"enabled": row.b2b_points_enabled, "toman_per_point": row.b2b_toman_per_point,
            "cap_per_order": row.b2b_points_cap_per_order, "quote_earn": row.b2b_quote_earn,
            "points_per_order": row.earn_points, "return_window_days": row.return_window_days}


@router.put("/b2b-points-settings")
def put_b2b_points_settings(body: B2BPointsIn, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    row = _settings(db)
    if body.enabled and (not body.toman_per_point or not row.earn_points):
        raise HTTPException(422, detail={"code": "b2b_points_rate_required", "message_fa": "نرخ عمده و مقدار امتیاز عمومی را وارد کنید"})
    row.b2b_points_enabled = body.enabled
    row.b2b_toman_per_point = body.toman_per_point
    row.b2b_points_cap_per_order = body.cap_per_order
    row.b2b_quote_earn = body.quote_earn
    db.commit()
    db.refresh(row)
    return get_b2b_points_settings(_, db)


def _crud_list(db: Session, model: Any, limit: int = 500) -> list[dict]:
    return [_out(row) for row in db.query(model).order_by(model.id.desc()).limit(limit).all()]


def _crud_create(db: Session, model: Any, body: dict, allowed: set[str], required: set[str], *, defaults: dict | None = None):
    unknown = set(body) - allowed
    missing = required - set(body)
    if unknown or missing:
        raise HTTPException(422, detail={"code": "invalid_fields", "unknown": sorted(unknown), "missing": sorted(missing)})
    values = {**(defaults or {}), **body}
    _validate_time_window(values)
    row = model(**values)
    db.add(row)
    db.commit()
    db.refresh(row)
    return _out(row)


def _crud_patch(db: Session, model: Any, row_id: int, body: dict, allowed: set[str]):
    row = _require(db.get(model, row_id), model.__tablename__)
    unknown = set(body) - allowed
    if unknown:
        raise HTTPException(422, detail={"code": "invalid_fields", "unknown": sorted(unknown)})
    values = {**_out(row), **body}
    _validate_time_window(values)
    for key, value in body.items():
        setattr(row, key, value)
    db.commit()
    db.refresh(row)
    return _out(row)


TIER_FIELDS = {"name_fa", "min_spend_toman", "earn_multiplier_percent", "reward_discount_percent", "active", "benefits_text_fa", "sort_order"}
REWARD_FIELDS = {"title_fa", "points_cost", "discount_kind", "discount_value", "max_cap_toman", "min_order_toman", "code_valid_days", "min_tier_id", "stock_total", "per_user_limit", "channel_scope", "members_only", "active", "starts_at", "ends_at", "sort_order"}
CAMPAIGN_FIELDS = {"name_fa", "active", "starts_at", "ends_at", "inviter_kind", "inviter_points", "inviter_discount_kind", "inviter_discount_value", "inviter_max_cap_toman", "inviter_min_order_toman", "inviter_code_valid_days", "invitee_kind", "invitee_points", "invitee_discount_kind", "invitee_discount_value", "invitee_max_cap_toman", "invitee_min_order_toman", "invitee_code_valid_days", "max_rewards_per_inviter"}

WHOLESALE_TIER_FIELDS = {"name_fa", "min_spend_toman", "discount_percent", "discount_cap_toman", "active", "sort_order"}


@router.get("/wholesale-tiers")
def list_wholesale_tiers(_: dict = Depends(require_admin), db: Session = Depends(get_db)):
    return [_out(row) for row in db.query(WholesaleTier).order_by(WholesaleTier.sort_order, WholesaleTier.id).all()]


@router.post("/wholesale-tiers")
def create_wholesale_tier(body: dict, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    if "discount_percent" in body and not 0 <= int(body["discount_percent"]) <= 100:
        raise HTTPException(422, detail={"code": "invalid_wholesale_discount"})
    if "min_spend_toman" in body and int(body["min_spend_toman"]) < 0:
        raise HTTPException(422, detail={"code": "invalid_wholesale_spend"})
    if body.get("discount_cap_toman") is not None and int(body["discount_cap_toman"]) < 0:
        raise HTTPException(422, detail={"code": "invalid_wholesale_discount_cap"})
    return _crud_create(db, WholesaleTier, body, WHOLESALE_TIER_FIELDS,
                        {"name_fa", "min_spend_toman", "discount_percent"}, defaults={"active": False})


@router.patch("/wholesale-tiers/{row_id}")
def patch_wholesale_tier(row_id: int, body: dict, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    if "discount_percent" in body and not 0 <= int(body["discount_percent"]) <= 100:
        raise HTTPException(422, detail={"code": "invalid_wholesale_discount"})
    if "min_spend_toman" in body and int(body["min_spend_toman"]) < 0:
        raise HTTPException(422, detail={"code": "invalid_wholesale_spend"})
    if "discount_cap_toman" in body and body["discount_cap_toman"] is not None and int(body["discount_cap_toman"]) < 0:
        raise HTTPException(422, detail={"code": "invalid_wholesale_discount_cap"})
    return _crud_patch(db, WholesaleTier, row_id, body, WHOLESALE_TIER_FIELDS)


@router.delete("/wholesale-tiers/{row_id}")
def disable_wholesale_tier(row_id: int, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    row = _require(db.get(WholesaleTier, row_id), "wholesale_tier")
    row.active = False
    db.commit()
    return {"id": row_id, "active": False}


@router.get("/tiers")
def list_tiers(_: dict = Depends(require_admin), db: Session = Depends(get_db)):
    return _crud_list(db, ClubTier)


@router.post("/tiers")
def create_tier(body: dict, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    return _crud_create(db, ClubTier, body, TIER_FIELDS, {"name_fa"}, defaults={"active": True})


@router.patch("/tiers/{row_id}")
def patch_tier(row_id: int, body: dict, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    return _crud_patch(db, ClubTier, row_id, body, TIER_FIELDS)


@router.delete("/tiers/{row_id}")
def disable_tier(row_id: int, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    row = _require(db.get(ClubTier, row_id), "club_tier")
    row.active = False
    db.commit()
    return {"id": row_id, "active": False}


@router.get("/rewards")
def list_rewards(_: dict = Depends(require_admin), db: Session = Depends(get_db)):
    return _crud_list(db, ClubReward)


@router.post("/rewards")
def create_reward(body: dict, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    row = _crud_create(db, ClubReward, body, REWARD_FIELDS,
        {"title_fa", "points_cost", "discount_kind", "discount_value", "code_valid_days"},
        defaults={"channel_scope": "all", "members_only": False, "active": False})
    return row


@router.patch("/rewards/{row_id}")
def patch_reward(row_id: int, body: dict, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    if "discount_kind" in body and body["discount_kind"] not in ("percent", "fixed"):
        raise HTTPException(422, detail={"code": "invalid_discount_kind"})
    if "channel_scope" in body and body["channel_scope"] not in ("all", "retail", "wholesale"):
        raise HTTPException(422, detail={"code": "invalid_channel_scope"})
    return _crud_patch(db, ClubReward, row_id, body, REWARD_FIELDS)


@router.delete("/rewards/{row_id}")
def disable_reward(row_id: int, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    row = _require(db.get(ClubReward, row_id), "club_reward")
    row.active = False
    db.commit()
    return {"id": row_id, "active": False}


@router.get("/referral-campaigns")
def list_referral_campaigns(_: dict = Depends(require_admin), db: Session = Depends(get_db)):
    return _crud_list(db, ClubReferralCampaign)


@router.post("/referral-campaigns")
def create_referral_campaign(body: dict, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    return _crud_create(db, ClubReferralCampaign, body, CAMPAIGN_FIELDS, {"name_fa"}, defaults={"active": False})


@router.patch("/referral-campaigns/{row_id}")
def patch_referral_campaign(row_id: int, body: dict, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    return _crud_patch(db, ClubReferralCampaign, row_id, body, CAMPAIGN_FIELDS)


@router.delete("/referral-campaigns/{row_id}")
def disable_referral_campaign(row_id: int, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    row = _require(db.get(ClubReferralCampaign, row_id), "referral_campaign")
    row.active = False
    db.commit()
    return {"id": row_id, "active": False}


@router.get("/customers")
def list_customers(q: str | None = None, user_realm: str = Query("customer", pattern="^(customer|creator)$"),
                   limit: int = Query(100, ge=1, le=500),
                   _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    query = db.query(ClubAccount).filter(ClubAccount.user_realm == user_realm)
    if q:
        if not q.isdigit():
            return []
        query = query.filter(ClubAccount.user_id == int(q))
    rows = query.order_by(ClubAccount.user_id.desc()).limit(limit).all()
    return [{"user_id": row.user_id, "user_realm": row.user_realm,
             "balance": core.balance(db, row.user_id, user_realm=user_realm), "tier_id": row.tier_id,
             "ledger_entries": db.query(func.count(ClubLedger.id)).filter(
                 ClubLedger.user_realm == user_realm, ClubLedger.user_id == row.user_id).scalar() or 0,
             "points_earned": db.query(func.coalesce(func.sum(ClubLedger.points), 0)).filter(
                 ClubLedger.user_realm == user_realm, ClubLedger.user_id == row.user_id,
                 ClubLedger.points > 0).scalar() or 0} for row in rows]


@router.post("/adjust")
def adjust_points(body: AdjustmentIn, admin: dict = Depends(require_admin), db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    event = uuid.uuid4().hex[:30]
    if body.points > 0:
        core.credit(db, body.user_id, body.points, "adjust", f"admin_adjust:{event}", 0,
                    "retail", _settings(db).expiry_days, note=body.reason,
                    actor=str(admin.get("sub") or "admin"), now=now, user_realm=body.user_realm)
    else:
        needed = -body.points
        try:
            core.fifo_take(db, body.user_id, needed, reference=f"admin-adjust:{event}", now=now,
                ledger_kind="adjust", actor=str(admin.get("sub") or "admin"), note=body.reason,
                user_realm=body.user_realm)
        except ValueError:
            db.rollback()
            raise HTTPException(409, detail={"code": "insufficient_points"})
    account = core.ensure_account(db, body.user_id, body.user_realm)
    account.balance_cache = core.balance(db, body.user_id, now, body.user_realm)
    db.commit()
    return {"user_id": body.user_id, "user_realm": body.user_realm,
            "balance": account.balance_cache, "adjusted": body.points}


@router.post("/reverse/{vendor_order_id}")
def reverse_order_points(vendor_order_id: int, body: dict, admin: dict = Depends(require_admin), db: Session = Depends(get_db)):
    reason = str(body.get("reason") or "").strip()
    if len(reason) < 3 or len(reason) > 255:
        raise HTTPException(422, detail={"code": "reason_required"})
    sync = _require(db.get(ClubOrderSync, vendor_order_id), "club_order_sync")
    batch = db.query(ClubBatch).filter_by(vendor_order_id=vendor_order_id).with_for_update().first()
    if not batch or batch.status in ("reversed", "expired"):
        return {"vendor_order_id": vendor_order_id, "reversed": False, "points": 0}
    original_status = batch.status
    delta = max(0, int(batch.points_total or 0) - int(sync.reversed_points or 0))
    if delta == 0:
        return {"vendor_order_id": vendor_order_id, "reversed": False, "points": 0}
    now = datetime.now(timezone.utc)
    sync.reversed_points = int(sync.reversed_points or 0) + delta
    deducted = core.reverse_batch(db, sync.user_id, batch, delta, kind="reverse",
        ref_type=f"admin_reverse:{vendor_order_id}", ref_id=vendor_order_id, note=reason, now=now)
    db.commit()
    shortfall = delta - deducted if original_status == "available" else 0
    return {"vendor_order_id": vendor_order_id, "reversed": True, "points": delta, "deducted": deducted,
            "shortfall": shortfall}


@router.get("/referrals")
def list_referrals(status: str | None = None, limit: int = Query(200, ge=1, le=1000),
                   _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    query = db.query(ClubReferral)
    if status:
        query = query.filter(ClubReferral.status == status)
    return [_out(row) for row in query.order_by(ClubReferral.id.desc()).limit(limit).all()]


@router.get("/report/overview")
def report_overview(_: dict = Depends(require_admin), db: Session = Depends(get_db)):
    settings_row = _settings(db)
    db.commit()
    return {"enabled": settings_row.enabled,
        "customers": db.query(func.count(ClubAccount.user_id)).filter(ClubAccount.user_realm == "customer").scalar() or 0,
        "active_tiers": db.query(func.count(ClubTier.id)).filter(ClubTier.active.is_(True)).scalar() or 0,
        "active_rewards": db.query(func.count(ClubReward.id)).filter(ClubReward.active.is_(True)).scalar() or 0,
        "active_subscriptions": db.query(func.count(Subscription.id)).filter(Subscription.status == "active",
            Subscription.ends_at > datetime.now(timezone.utc)).scalar() or 0,
        "points_available": db.query(func.coalesce(func.sum(ClubBatch.points_left), 0)).filter(
            ClubBatch.status == "available").scalar() or 0,
        "points_pending": db.query(func.coalesce(func.sum(ClubBatch.points_total), 0)).filter(
            ClubBatch.status == "pending").scalar() or 0,
        "referrals": db.query(func.count(ClubReferral.id)).scalar() or 0}


@router.post("/run-now")
def run_now(_: dict = Depends(require_admin)):
    from app.worker import run_once
    return {"processed": run_once()}


@router.get("/plan-levels")
def list_plan_levels(_: dict = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.query(PlanLevel).order_by(PlanLevel.sort_order, PlanLevel.id).all()
    return [{**_out(row), "prices": [_out(p) for p in db.query(PlanPrice).filter_by(level_id=row.id).order_by(PlanPrice.duration_months).all()],
             "active_subscriptions": db.query(func.count(Subscription.id)).filter(
                 Subscription.level_id == row.id, Subscription.status == "active",
                 Subscription.ends_at > datetime.now(timezone.utc)).scalar() or 0} for row in rows]


@router.post("/plan-levels")
def create_plan_level(body: PlanLevelIn, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    if db.query(PlanLevel.id).filter_by(code=body.code).first():
        raise HTTPException(409, detail={"code": "plan_code_exists"})
    row = PlanLevel(**body.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return _out(row)


@router.patch("/plan-levels/{level_id}")
def patch_plan_level(level_id: int, body: dict, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    row = _require(db.get(PlanLevel, level_id), "plan_level")
    allowed = set(PlanLevelIn.model_fields)
    if set(body) - allowed:
        raise HTTPException(422, detail={"code": "invalid_fields"})
    if "code" in body and db.query(PlanLevel.id).filter(PlanLevel.code == body["code"], PlanLevel.id != level_id).first():
        raise HTTPException(409, detail={"code": "plan_code_exists"})
    values = PlanLevelIn.model_validate({**_out(row), **body})
    for key, value in values.model_dump().items():
        setattr(row, key, value)
    db.commit()
    db.refresh(row)
    return _out(row)


@router.delete("/plan-levels/{level_id}")
def disable_plan_level(level_id: int, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    row = _require(db.get(PlanLevel, level_id), "plan_level")
    row.active = False
    db.commit()
    return {"id": level_id, "active": False}


@router.get("/plan-levels/{level_id}/perks")
def list_plan_perks(level_id: int, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    _require(db.get(PlanLevel, level_id), "plan_level")
    rows = db.query(PlanPerk).filter_by(level_id=level_id).order_by(PlanPerk.sort_order, PlanPerk.id).all()
    return [{**_out(row), "params": json.loads(row.params_json or "{}")} for row in rows]


@router.put("/plan-levels/{level_id}/perks")
def put_plan_perks(level_id: int, perks: list[PlanPerkIn], _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    _require(db.get(PlanLevel, level_id), "plan_level")
    types = [perk.type for perk in perks]
    if len(types) != len(set(types)) or any(kind not in PERK_TYPES for kind in types):
        raise HTTPException(422, detail={"code": "invalid_perk_type"})
    db.query(PlanPerk).filter_by(level_id=level_id).delete(synchronize_session=False)
    rows = [PlanPerk(level_id=level_id, type=item.type, params_json=json.dumps(item.params, ensure_ascii=False), sort_order=item.sort_order)
            for item in perks]
    db.add_all(rows)
    db.commit()
    return [{**_out(row), "params": json.loads(row.params_json)} for row in rows]


@router.get("/plan-levels/{level_id}/prices")
def get_plan_prices(level_id: int, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    _require(db.get(PlanLevel, level_id), "plan_level")
    rows = {row.duration_months: row for row in db.query(PlanPrice).filter_by(level_id=level_id).all()}
    return [{"duration_months": duration, **(_out(rows[duration]) if duration in rows else {
        "id": None, "level_id": level_id, "price_toman": 0, "discount_type": "none", "discount_value": 0,
        "discount_starts_at": None, "discount_ends_at": None, "active": False})} for duration in (1, 3, 12)]


@router.put("/plan-levels/{level_id}/prices")
def put_plan_prices(level_id: int, prices: list[PlanPriceIn], _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    _require(db.get(PlanLevel, level_id), "plan_level")
    if sorted(item.duration_months for item in prices) != [1, 3, 12]:
        raise HTTPException(422, detail={"code": "complete_price_matrix_required"})
    current = {row.duration_months: row for row in db.query(PlanPrice).filter_by(level_id=level_id).all()}
    for item in prices:
        values = item.model_dump()
        values["discount_starts_at"] = _parse_utc(values["discount_starts_at"])
        values["discount_ends_at"] = _parse_utc(values["discount_ends_at"])
        if item.duration_months in current:
            for key, value in values.items():
                setattr(current[item.duration_months], key, value)
        else:
            db.add(PlanPrice(level_id=level_id, **values))
    db.commit()
    return get_plan_prices(level_id, {}, db)


@router.get("/subscriptions")
def list_subscriptions(q: str | None = None, status: str | None = None, limit: int = Query(200, ge=1, le=1000),
                       _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    query = db.query(Subscription)
    if q and q.isdigit():
        query = query.filter(Subscription.user_id == int(q))
    if status:
        query = query.filter(Subscription.status == status)
    return [_out(row) for row in query.order_by(Subscription.ends_at.desc()).limit(limit).all()]


@router.post("/subscriptions/grant")
def grant_subscription(body: GrantIn, admin: dict = Depends(require_admin), db: Session = Depends(get_db)):
    level = _require(db.get(PlanLevel, body.plan_id), "plan_level")
    now = datetime.now(timezone.utc)
    local = now.astimezone(TEHRAN)
    anchor = to_jalali(local.year, local.month, local.day)[2]
    row = Subscription(user_id=body.user_id, level_id=level.id, anchor_day=anchor, status="active", source="admin",
        duration_months=1, starts_at=now, ends_at=now + timedelta(days=body.days))
    db.add(row)
    db.flush()
    db.add(ClubLedger(user_id=body.user_id, kind="sub_grant", channel="retail", points=0, ref_type="admin_sub_grant",
        ref_id=row.id, note=body.reason, actor=str(admin.get("sub") or "admin"), created_at=now))
    db.commit()
    db.refresh(row)
    return _out(row)


@router.post("/subscriptions/{subscription_id}/revoke")
def revoke_subscription(subscription_id: int, body: dict, admin: dict = Depends(require_admin), db: Session = Depends(get_db)):
    reason = str(body.get("reason") or "").strip()
    if len(reason) < 3 or len(reason) > 255 or set(body) - {"reason", "refund"}:
        raise HTTPException(422, detail={"code": "invalid_revoke_request"})
    row = _require(db.get(Subscription, subscription_id), "subscription")
    if row.status == "revoked":
        return {**_out(row), "refund_requested": bool(body.get("refund")), "refund_processed": False}
    row.status = "revoked"
    db.add(ClubLedger(user_id=row.user_id, kind="adjust", channel="retail", points=0,
        ref_type="admin_sub_revoke", ref_id=row.id, note=reason, actor=str(admin.get("sub") or "admin")))
    db.commit()
    return {**_out(row), "refund_requested": bool(body.get("refund")), "refund_processed": False}


@router.get("/early-access")
def list_early_access(_: dict = Depends(require_admin), db: Session = Depends(get_db)):
    return [_out(row) for row in db.query(EarlyAccessItem).order_by(EarlyAccessItem.public_starts_at.desc()).all()]


@router.post("/early-access")
def create_early_access(body: dict, admin: dict = Depends(require_admin), db: Session = Depends(get_db)):
    allowed = {"product_id", "offer_id", "public_starts_at", "note", "active"}
    if set(body) - allowed or not body.get("product_id") or not body.get("public_starts_at"):
        raise HTTPException(422, detail={"code": "invalid_early_access"})
    row = EarlyAccessItem(product_id=int(body["product_id"]), offer_id=body.get("offer_id"),
        public_starts_at=_parse_utc(body["public_starts_at"]), created_by=int(admin.get("sub") or 0),
        note=str(body.get("note") or "")[:255], active=bool(body.get("active", True)))
    db.add(row)
    db.commit()
    db.refresh(row)
    return _out(row)


@router.patch("/early-access/{row_id}")
def patch_early_access(row_id: int, body: dict, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    row = _require(db.get(EarlyAccessItem, row_id), "early_access")
    allowed = {"offer_id", "public_starts_at", "note", "active"}
    if set(body) - allowed:
        raise HTTPException(422, detail={"code": "invalid_fields"})
    for key, value in body.items():
        setattr(row, key, _parse_utc(value) if key == "public_starts_at" else value)
    db.commit()
    return _out(row)


@router.delete("/early-access/{row_id}")
def delete_early_access(row_id: int, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    row = _require(db.get(EarlyAccessItem, row_id), "early_access")
    row.active = False
    db.commit()
    return {"id": row_id, "active": False}


@router.get("/missions")
def list_missions(_: dict = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.query(Mission).order_by(Mission.id.desc()).all()
    return [{**_out(row), "params": json.loads(row.params_json or "{}")} for row in rows]


def _mission_values(body: dict) -> dict:
    allowed = {"type", "params", "points", "starts_at", "ends_at", "claim_days", "yearly_cap", "is_active"}
    if set(body) - allowed or body.get("type") not in ALLOWED_MISSION_TYPES:
        raise HTTPException(422, detail={"code": "invalid_mission"})
    try:
        points = int(body.get("points", 0))
        claim_days = int(body.get("claim_days", 0))
        yearly_cap = body.get("yearly_cap")
        yearly_cap = int(yearly_cap) if yearly_cap is not None else None
    except (TypeError, ValueError) as exc:
        raise HTTPException(422, detail={"code": "invalid_mission_values"}) from exc
    if points < 0 or claim_days < 0 or (yearly_cap is not None and yearly_cap < 0):
        raise HTTPException(422, detail={"code": "invalid_mission_values"})
    values = dict(body)
    values["points"] = points
    values["claim_days"] = claim_days
    values["yearly_cap"] = yearly_cap
    if values.get("is_active") and claim_days <= 0:
        raise HTTPException(422, detail={"code": "mission_claim_days_required"})
    if not isinstance(values.get("params", {}), dict):
        raise HTTPException(422, detail={"code": "invalid_mission_params"})
    params = dict(values.get("params", {}))
    target_key = "target_count" if "target_count" in params else "count" if "count" in params else None
    if target_key:
        try:
            target_count = int(params[target_key])
        except (TypeError, ValueError) as exc:
            raise HTTPException(422, detail={"code": "invalid_mission_target"}) from exc
        if target_count <= 0:
            raise HTTPException(422, detail={"code": "invalid_mission_target"})
        params["target_count"] = target_count
        params.pop("count", None)
    if values.get("is_active") and points <= 0:
        raise HTTPException(422, detail={"code": "mission_points_required"})
    if values.get("is_active") and values["type"] == "orders_in_month" and target_key is None:
        raise HTTPException(422, detail={"code": "mission_target_required"})
    if values.get("is_active") and values["type"] == "buy_product":
        try:
            product_id = int(params.get("product_id") or 0)
        except (TypeError, ValueError):
            product_id = 0
        if product_id <= 0:
            raise HTTPException(422, detail={"code": "mission_product_required"})
        params["product_id"] = product_id
    if "is_active" in values and not isinstance(values["is_active"], bool):
        raise HTTPException(422, detail={"code": "invalid_mission_values"})
    values["params_json"] = json.dumps(params, ensure_ascii=False)
    values.pop("params", None)
    for key in ("starts_at", "ends_at"):
        values[key] = _parse_utc(values.get(key))
    if values.get("starts_at") and values.get("ends_at") and values["starts_at"] > values["ends_at"]:
        raise HTTPException(422, detail={"code": "invalid_date_range"})
    return values


@router.post("/missions")
def create_mission(body: dict, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    if not {"type", "points"}.issubset(body):
        raise HTTPException(422, detail={"code": "mission_type_and_points_required"})
    row = Mission(**_mission_values(body))
    db.add(row)
    db.commit()
    db.refresh(row)
    return {**_out(row), "params": json.loads(row.params_json or "{}")}


@router.patch("/missions/{mission_id}")
def patch_mission(mission_id: int, body: dict, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    row = _require(db.get(Mission, mission_id), "mission")
    merged = {"type": row.type, "params": json.loads(row.params_json or "{}"), "points": row.points,
        "starts_at": row.starts_at, "ends_at": row.ends_at, "claim_days": row.claim_days,
        "yearly_cap": row.yearly_cap, "is_active": row.is_active, **body}
    values = _mission_values(merged)
    for key, value in values.items():
        setattr(row, key, value)
    db.commit()
    db.refresh(row)
    return {**_out(row), "params": json.loads(row.params_json or "{}")}


@router.delete("/missions/{mission_id}")
def disable_mission(mission_id: int, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    row = _require(db.get(Mission, mission_id), "mission")
    row.is_active = False
    db.commit()
    return {"id": mission_id, "is_active": False}
