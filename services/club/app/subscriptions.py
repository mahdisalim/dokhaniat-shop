"""Customer subscription pricing, purchases, activation, and checkout perks."""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.identity_security import decode_access_token, require_customer
from app.db import get_db
from app.jalali import TEHRAN, add_jalali_months, to_jalali
from app.points import core
from app.points.models import (ClubAccount, ClubOrderSync, ClubTier, EarlyAccessItem, PlanLevel, PlanPerk,
                               PlanPrice, Subscription, SubscriptionMonthlyClaim, SubscriptionPerkUsage,
                               SubscriptionPurchase, VendorB2BTierDiscount, VendorCampaign,
                               VendorCampaignEnrollment, VendorMemberProgram)

router = APIRouter()
bearer = HTTPBearer(auto_error=False)
PRICE_DURATION = {1, 3, 12}
PERK_TYPES = {"free_shipping_count", "free_shipping_threshold", "points_multiplier", "points_cashback",
              "monthly_points_grant", "member_prices", "member_discount", "early_access", "exclusive_rewards",
              "reward_discount", "priority_support", "badge"}
INTERNAL_HEADERS = {"X-Internal-Token"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _user_id(creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> int:
    if creds is None:
        raise HTTPException(401, detail={"code": "auth_required", "message_fa": "برای ادامه وارد حساب شوید"})
    try:
        import jwt
        payload = require_customer(decode_access_token(creds.credentials))
        if payload.get("type") != "access":
            raise ValueError("not an access token")
        return int(payload["sub"])
    except Exception as exc:
        raise HTTPException(401, detail={"code": "invalid_token", "message_fa": "نشست شما معتبر نیست"}) from exc


def _internal(x_internal_token: str | None = Header(None, alias="X-Internal-Token")) -> None:
    import hmac
    expected = settings.internal_api_token.strip()
    if not expected or not x_internal_token or not hmac.compare_digest(expected.encode(), x_internal_token.strip().encode()):
        raise HTTPException(403)


def _perk_rows(db: Session, level_id: int) -> list[dict]:
    out = []
    for row in db.query(PlanPerk).filter_by(level_id=level_id).order_by(PlanPerk.sort_order, PlanPerk.id):
        try:
            params = json.loads(row.params_json or "{}")
        except ValueError:
            params = {}
        out.append({"type": row.type, "params": params})
    return out


def _price_view(row: PlanPrice, now: datetime) -> dict:
    start = row.discount_starts_at
    end = row.discount_ends_at
    if start and start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
    if end and end.tzinfo is None:
        end = end.replace(tzinfo=timezone.utc)
    discount_active = row.discount_type in ("percent", "fixed") and int(row.discount_value or 0) > 0
    discount_active = discount_active and (start is None or start <= now) and (end is None or now <= end)
    base = max(0, int(row.price_toman))
    discount = 0
    if discount_active:
        if row.discount_type == "percent":
            discount = base * min(100, max(0, int(row.discount_value))) // 100
        else:
            discount = min(base, max(0, int(row.discount_value)))
    final = max(0, base - discount)
    badge = ""
    if discount_active:
        badge = f"{int(row.discount_value)}٪ تخفیف" if row.discount_type == "percent" else f"{int(row.discount_value):,} تومان تخفیف"
    return {"plan_price_id": row.id, "duration_months": row.duration_months, "base_price_toman": base,
            "discount_active": bool(discount_active), "discount_type": row.discount_type,
            "discount_value": int(row.discount_value or 0), "discount_badge_fa": badge,
            "final_price_toman": final, "per_month_toman": (final + row.duration_months // 2) // row.duration_months,
            "discount_ends_at": end.isoformat() if end else None}


def _enabled(db: Session) -> bool:
    return bool(core.get_settings(db).enabled)


def active_subscription(db: Session, user_id: int, now: datetime | None = None) -> Subscription | None:
    now = now or _now()
    return (db.query(Subscription).filter(Subscription.user_id == user_id, Subscription.status == "active",
            Subscription.starts_at <= now, Subscription.ends_at > now)
            .order_by(Subscription.ends_at.desc(), Subscription.id.desc()).first())


def latest_extendable_subscription(db: Session, user_id: int, now: datetime | None = None) -> Subscription | None:
    now = now or _now()
    return (db.query(Subscription).filter(Subscription.user_id == user_id, Subscription.status == "active",
            Subscription.ends_at > now).order_by(Subscription.ends_at.desc(), Subscription.id.desc()).first())


def perks_for_subscription(db: Session, sub: Subscription | None) -> list[dict]:
    return _perk_rows(db, sub.level_id) if sub else []


@router.get("/plans")
def list_plans(db: Session = Depends(get_db)):
    cfg = core.get_settings(db)
    if not cfg.enabled:
        return {"enabled": False, "club_title_fa": cfg.club_title_fa, "terms_text_fa": cfg.terms_text_fa, "plans": []}
    now = _now()
    levels = db.query(PlanLevel).filter_by(active=True).order_by(PlanLevel.sort_order, PlanLevel.id).all()
    plans = []
    for level in levels:
        prices = db.query(PlanPrice).filter(PlanPrice.level_id == level.id, PlanPrice.active.is_(True)).order_by(
            PlanPrice.duration_months).all()
        active_prices = [_price_view(price, now) for price in prices if price.duration_months in PRICE_DURATION]
        if not active_prices:
            continue
        plans.append({"level_id": level.id, "level_code": level.code, "title_fa": level.title_fa,
                      "description_fa": level.description_fa, "featured": bool(level.featured),
                      "perks": _perk_rows(db, level.id), "prices": active_prices})
    return {"enabled": True, "club_title_fa": cfg.club_title_fa, "terms_text_fa": cfg.terms_text_fa, "plans": plans}


class PurchaseIn(BaseModel):
    plan_price_id: int = Field(ge=1)
    age_confirmed: bool
    idempotency_key: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_.:-]+$")
    expected_final_price_toman: int | None = Field(None, ge=0)


@router.post("/subscriptions/checkout")
def create_purchase(body: PurchaseIn, user_id: int = Depends(_user_id), db: Session = Depends(get_db)):
    if not body.age_confirmed:
        raise HTTPException(422, detail={"code": "age_confirm_required", "message_fa": "برای خرید اشتراک تأیید کنید که بالای ۱۸ سال دارید"})
    if not _enabled(db):
        raise HTTPException(404, detail={"code": "club_disabled", "message_fa": "اشتراک در حال حاضر فعال نیست"})
    existing = db.query(SubscriptionPurchase).filter_by(user_id=user_id, idempotency_key=body.idempotency_key).first()
    if existing:
        return _purchase_view(existing, created=False)
    pending = db.query(SubscriptionPurchase).filter(SubscriptionPurchase.user_id == user_id,
        SubscriptionPurchase.status == "created", SubscriptionPurchase.expires_at > _now()).first()
    if pending:
        raise HTTPException(409, detail={"code": "subscription_purchase_in_progress", "message_fa": "یک خرید اشتراک در انتظار پرداخت دارید"})
    price = db.query(PlanPrice).join(PlanLevel, PlanLevel.id == PlanPrice.level_id).filter(
        PlanPrice.id == body.plan_price_id, PlanPrice.active.is_(True), PlanLevel.active.is_(True)).first()
    if not price or price.duration_months not in PRICE_DURATION or int(price.price_toman) <= 0:
        raise HTTPException(404, detail={"code": "plan_price_unavailable", "message_fa": "این قیمت اشتراک در دسترس نیست"})
    view = _price_view(price, _now())
    if body.expected_final_price_toman is not None and body.expected_final_price_toman != view["final_price_toman"]:
        raise HTTPException(409, detail={"code": "plan_price_changed", "message_fa": "قیمت اشتراک تغییر کرده است",
                                         "price": view})
    now = _now()
    current = latest_extendable_subscription(db, user_id, now)
    current_end = current.ends_at if current else None
    if current_end is not None and current_end.tzinfo is None:
        current_end = current_end.replace(tzinfo=timezone.utc)
    starts = max(current_end, now) if current_end else now
    anchor = current.anchor_day if current else to_jalali(*starts.astimezone(TEHRAN).timetuple()[:3])[2]
    ends = add_jalali_months(starts, price.duration_months, anchor)
    purchase = SubscriptionPurchase(
        user_id=user_id, level_id=price.level_id, plan_price_id=price.id, duration_months=price.duration_months,
        kind="renewal" if current and current.level_id == price.level_id else "new",
        base_price_toman=view["base_price_toman"], discount_type=view["discount_type"],
        discount_value=view["discount_value"] if view["discount_active"] else 0,
        final_price_toman=view["final_price_toman"], status="created", idempotency_key=body.idempotency_key,
        expires_at=now + timedelta(minutes=15), age_confirmed_at=now, starts_at_snapshot=starts,
        ends_at_snapshot=ends, anchor_day_snapshot=anchor,
        snapshot_json=json.dumps({"level_code": db.get(PlanLevel, price.level_id).code, "price": view,
                                 "perks": _perk_rows(db, price.level_id)}, ensure_ascii=False))
    db.add(purchase)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.query(SubscriptionPurchase).filter_by(user_id=user_id, idempotency_key=body.idempotency_key).first()
        if existing:
            return _purchase_view(existing, created=False)
        raise HTTPException(409, detail={"code": "subscription_purchase_conflict", "message_fa": "خرید اشتراک هم‌زمان ثبت شد؛ دوباره تلاش کنید"})
    db.refresh(purchase)
    return _purchase_view(purchase, created=True)


def _purchase_view(row: SubscriptionPurchase, created: bool) -> dict:
    return {"purchase_id": row.id, "amount_toman": row.final_price_toman, "starts_at": row.starts_at_snapshot.isoformat(),
            "ends_at": row.ends_at_snapshot.isoformat(), "expires_at": row.expires_at.isoformat(),
            "status": row.status, "created": created}


@router.get("/subscriptions/me")
def my_subscription(user_id: int = Depends(_user_id), db: Session = Depends(get_db)):
    sub = active_subscription(db, user_id)
    if not sub:
        return {"active": False, "subscription": None}
    level = db.get(PlanLevel, sub.level_id)
    return {"active": True, "subscription": {"id": sub.id, "level_id": sub.level_id,
            "level_code": level.code if level else "", "title_fa": level.title_fa if level else "",
            "starts_at": sub.starts_at.isoformat(), "ends_at": sub.ends_at.isoformat(),
            "duration_months": sub.duration_months, "perks": _perk_rows(db, sub.level_id)}}


@router.get("/early-access")
def early_access_items(user_id: int = Depends(_user_id), db: Session = Depends(get_db)):
    now = _now()
    if not _enabled(db):
        return {"enabled": False, "items": []}
    sub = active_subscription(db, user_id, now)
    if sub is None:
        return {"enabled": True, "items": []}
    hours = max((max(0, int((perk.get("params") or {}).get("hours") or 0))
                 for perk in perks_for_subscription(db, sub) if perk["type"] == "early_access"), default=0)
    if hours <= 0:
        return {"enabled": True, "items": []}
    rows = (db.query(EarlyAccessItem).filter(EarlyAccessItem.active.is_(True),
            EarlyAccessItem.public_starts_at > now,
            EarlyAccessItem.public_starts_at <= now + timedelta(hours=hours))
            .order_by(EarlyAccessItem.public_starts_at, EarlyAccessItem.id).all())
    return {"enabled": True, "items": [{"product_id": row.product_id, "offer_id": row.offer_id,
            "public_starts_at": row.public_starts_at.isoformat()} for row in rows]}


@router.post("/subscriptions/me/claim-monthly")
def claim_monthly_points(user_id: int = Depends(_user_id), db: Session = Depends(get_db)):
    now = _now()
    if not _enabled(db):
        raise HTTPException(404, detail={"code": "club_disabled"})
    sub = active_subscription(db, user_id, now)
    if sub is None:
        raise HTTPException(409, detail={"code": "subscription_required"})
    perk = next((p for p in perks_for_subscription(db, sub) if p.get("type") == "monthly_points_grant"), None)
    points = max(0, int((perk or {}).get("params", {}).get("points") or 0))
    if points <= 0:
        raise HTTPException(409, detail={"code": "monthly_points_not_configured"})
    period = _period_key(now)
    existing = db.get(SubscriptionMonthlyClaim, (sub.id, period))
    if existing is not None:
        return {"claimed": False, "already_claimed": True, "period_key": period, "points": existing.points}
    claim = SubscriptionMonthlyClaim(subscription_id=sub.id, period_key=period, points=points, claimed_at=now)
    try:
        with db.begin_nested():
            db.add(claim)
            db.flush()
    except IntegrityError:
        existing = db.get(SubscriptionMonthlyClaim, (sub.id, period))
        if existing is not None:
            return {"claimed": False, "already_claimed": True, "period_key": period, "points": existing.points}
        raise
    setting = core.get_settings(db)
    core.credit(db, user_id, points, "sub_grant", f"sub-monthly:{period}", sub.id,
                expires_days=setting.expiry_days, note="امتیاز ماهانه اشتراک", actor="subscription", now=now)
    db.commit()
    return {"claimed": True, "already_claimed": False, "period_key": period, "points": points}


@router.get("/internal/club/purchases/{purchase_id}/payable", dependencies=[Depends(_internal)])
def purchase_payable(purchase_id: int, db: Session = Depends(get_db)):
    row = db.get(SubscriptionPurchase, purchase_id)
    if not row:
        raise HTTPException(404)
    now = _now()
    expires_at = row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=timezone.utc)
    common = {"id": row.id, "user_id": row.user_id, "user_realm": "customer", "amount_toman": row.final_price_toman,
              "expires_at": expires_at.isoformat()}
    if row.status == "paid":
        return {"payable": False, "reason": "paid", **common}
    if row.status != "created":
        return {"payable": False, "reason": row.status, **common}
    if expires_at <= now:
        return {"payable": False, "reason": "expired", **common}
    return {"payable": True, "reason": "", **common}


class MarkPaidIn(BaseModel):
    verified_at: datetime


@router.post("/internal/club/purchases/{purchase_id}/mark-paid", dependencies=[Depends(_internal)])
def purchase_mark_paid(purchase_id: int, body: MarkPaidIn, db: Session = Depends(get_db)):
    row = db.query(SubscriptionPurchase).filter_by(id=purchase_id).with_for_update().first()
    if not row:
        raise HTTPException(404)
    if row.status == "paid":
        return {"paid": True, "subscription_id": row.subscription_id, "already_paid": True}
    if row.status != "created":
        raise HTTPException(409, detail={"code": row.status})
    verified_at = body.verified_at
    if verified_at.tzinfo is None:
        raise HTTPException(422, detail={"code": "verified_at_timezone_required"})
    grace = max(0, int(core.get_settings(db).payment_grace_seconds or 0))
    expires_at = row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=timezone.utc)
    if verified_at.astimezone(timezone.utc) > expires_at + timedelta(seconds=grace):
        raise HTTPException(409, detail={"code": "expired"})
    sub = Subscription(user_id=row.user_id, level_id=row.level_id, anchor_day=row.anchor_day_snapshot,
                       status="active", source="purchase", duration_months=row.duration_months,
                       starts_at=row.starts_at_snapshot, ends_at=row.ends_at_snapshot)
    db.add(sub)
    db.flush()
    row.status = "paid"
    row.paid_at = _now()
    row.subscription_id = sub.id
    cfg = core.get_settings(db)
    if cfg.enabled:
        from app.points.missions_engine import track_external, finalize_due
        track_external(db, user_id=int(row.user_id), event_type="subscription_purchase",
                       ref_id=f"subscription-purchase:{row.id}")
        finalize_due(db)
    db.commit()
    return {"paid": True, "subscription_id": sub.id, "already_paid": False}


class CheckoutQuoteIn(BaseModel):
    user_id: int = Field(ge=1)
    channel: str = "retail"
    checkout_token: str = Field(min_length=8, max_length=80)
    subtotal_toman: int = Field(ge=0)
    platform_shipping_toman: int = Field(ge=0)
    groups: list[dict] = Field(default_factory=list)
    items: list[dict] = Field(default_factory=list)


def _period_key(now: datetime) -> str:
    jy, jm, _ = to_jalali(*now.astimezone(TEHRAN).timetuple()[:3])
    return f"{jy:04d}-{jm:02d}"


def _vendor_campaign_prices(db: Session, items: list[dict], now: datetime) -> tuple[dict[str, int], dict[str, int]]:
    """Return seller-funded campaign prices for enrolled sellers and configured categories."""
    cfg = core.get_settings(db)
    if not cfg.vendor_program_enabled or not items:
        return {}, {}
    vendor_ids_set = set()
    for item in items:
        try:
            vendor_id = int(item.get("vendor_id") or 0)
        except (TypeError, ValueError):
            continue
        if vendor_id > 0:
            vendor_ids_set.add(vendor_id)
    vendor_ids = sorted(vendor_ids_set)
    if not vendor_ids:
        return {}, {}
    enrollments = db.query(VendorCampaignEnrollment).filter(
        VendorCampaignEnrollment.vendor_id.in_(vendor_ids),
        VendorCampaignEnrollment.status == "active").all()
    enrollment_by_campaign_vendor = {(row.campaign_id, row.vendor_id) for row in enrollments}
    if not enrollment_by_campaign_vendor:
        return {}, {}
    campaign_ids = sorted({campaign_id for campaign_id, _ in enrollment_by_campaign_vendor})
    campaigns = db.query(VendorCampaign).filter(
        VendorCampaign.id.in_(campaign_ids), VendorCampaign.kind == "sale",
        VendorCampaign.active.is_(True)).all()
    rules: dict[int, tuple[int, set[int]]] = {}
    for campaign in campaigns:
        starts = campaign.starts_at
        ends = campaign.ends_at
        if starts and starts.tzinfo is None:
            starts = starts.replace(tzinfo=timezone.utc)
        if ends and ends.tzinfo is None:
            ends = ends.replace(tzinfo=timezone.utc)
        if (starts and starts > now) or (ends and ends <= now):
            continue
        try:
            params = json.loads(campaign.params_json or "{}")
            percent = min(100, max(0, int(params.get("min_discount_pct") or 0)))
            categories = {int(value) for value in params.get("category_ids", []) if int(value) > 0}
        except (TypeError, ValueError):
            continue
        if percent > 0 and categories:
            rules[campaign.id] = (percent, categories)
    prices: dict[str, int] = {}
    applied: dict[str, int] = {}
    for item in items:
        try:
            vendor_id = int(item.get("vendor_id") or 0)
            offer_id = int(item.get("offer_id") or 0)
            category_id = int(item.get("category_id") or 0)
            regular = max(0, int(item.get("unit_price_toman") or 0))
            qty = max(0, int(item.get("qty") or 0))
        except (TypeError, ValueError):
            continue
        if vendor_id <= 0 or offer_id <= 0 or category_id <= 0 or regular <= 0 or qty <= 0:
            continue
        candidates = [(percent, campaign_id) for campaign_id, (percent, categories) in rules.items()
                      if (campaign_id, vendor_id) in enrollment_by_campaign_vendor and category_id in categories]
        if not candidates:
            continue
        percent, campaign_id = max(candidates, key=lambda value: (value[0], -value[1]))
        prices[str(offer_id)] = regular * (100 - percent) // 100
        applied[str(offer_id)] = campaign_id
    return prices, applied


def _seller_price_discounts(items: list[dict], campaign_prices: dict[str, int],
                           member_prices: dict[str, int]) -> tuple[int, dict[int, int], int]:
    total_discount = 0
    vendor_discounts: dict[int, int] = {}
    campaign_discount = 0
    for item in items:
        try:
            offer_id = int(item.get("offer_id") or 0)
            vendor_id = int(item.get("vendor_id") or 0)
            regular = max(0, int(item.get("unit_price_toman") or 0))
            qty = max(0, int(item.get("qty") or 0))
        except (TypeError, ValueError):
            continue
        if offer_id <= 0 or regular <= 0 or qty <= 0:
            continue
        campaign_price = campaign_prices.get(str(offer_id))
        member_price = member_prices.get(str(offer_id))
        try:
            campaign_price = int(campaign_price) if campaign_price is not None else None
            member_price = int(member_price) if member_price is not None else None
        except (TypeError, ValueError):
            continue
        if campaign_price is not None and not 0 <= campaign_price < regular:
            campaign_price = None
        if member_price is not None and not 0 < member_price < regular:
            member_price = None
        final_price = min([regular] + [value for value in (campaign_price, member_price) if value is not None])
        discount = (regular - final_price) * qty
        total_discount += discount
        vendor_discounts[vendor_id] = vendor_discounts.get(vendor_id, 0) + discount
        if campaign_price is not None and (member_price is None or campaign_price < member_price):
            campaign_discount += (regular - campaign_price) * qty
    return total_discount, vendor_discounts, campaign_discount


def _points_estimate(db: Session, user_id: int, subtotal_toman: int, member_discount_toman: int,
                     point_multiplier_percent: int, cashback_percent: int, cashback_cap_per_order: int,
                     cashback_cap_per_month: int, now: datetime) -> int:
    cfg = core.get_settings(db)
    base = max(0, int(subtotal_toman or 0) - int(member_discount_toman or 0))
    points = core.points_for(base, cfg.earn_every_toman, cfg.earn_points, cfg.points_cap_per_order)
    if cfg.tiers_enabled and int(cfg.tier_window_days or 0) > 0:
        account = db.get(ClubAccount, ("customer", int(user_id)))
        tier = db.get(ClubTier, account.tier_id) if account and account.tier_id else None
        if tier and tier.active:
            points = points * min(1000, max(0, int(tier.earn_multiplier_percent or 0))) // 100
    points = points * min(1000, max(100, int(point_multiplier_percent or 100))) // 100
    cashback_percent = min(100, max(0, int(cashback_percent or 0)))
    if not points or not cashback_percent or not cfg.earn_every_toman or not cfg.earn_points:
        return points
    cap_value = max(0, int(cashback_cap_per_order or 0)) or None
    monthly_cap = max(0, int(cashback_cap_per_month or 0))
    if monthly_cap:
        used = int(db.query(func.coalesce(func.sum(ClubOrderSync.cashback_points_planned), 0)).filter(
            ClubOrderSync.user_id == int(user_id), ClubOrderSync.cashback_period == _period_key(now)).scalar() or 0)
        remaining = max(0, monthly_cap - used)
        cap_value = min(cap_value, remaining) if cap_value is not None else remaining
    cashback_toman = base * cashback_percent // 100
    cashback = 0 if cap_value == 0 else core.points_for(
        cashback_toman, cfg.earn_every_toman, cfg.earn_points, cap_value)
    return points + cashback


@router.post("/internal/club/checkout-quote", dependencies=[Depends(_internal)])
def checkout_quote(body: CheckoutQuoteIn, db: Session = Depends(get_db)):
    now = _now()
    enabled = _enabled(db)
    campaign_prices, campaign_ids = _vendor_campaign_prices(db, body.items, now) if body.channel == "retail" else ({}, {})
    seller_price_discount, seller_discount_by_vendor, campaign_discount = _seller_price_discounts(
        body.items, campaign_prices, {})
    seller_priced_subtotal = max(0, int(body.subtotal_toman) - seller_price_discount)
    if body.channel == "wholesale":
        from sqlalchemy import func
        from app.points.models import ClubOrderSync, WholesaleTier
        cfg = core.get_settings(db)
        window_days = max(0, int(cfg.wholesale_window_days or 0))
        wholesale_enabled = bool(cfg.enabled and cfg.wholesale_tiers_enabled and window_days > 0)
        spend_since = now - timedelta(days=window_days) if wholesale_enabled else now
        spend = int(db.query(func.coalesce(func.sum(ClubOrderSync.eligible_base_toman), 0)).filter(
            ClubOrderSync.user_id == body.user_id, ClubOrderSync.channel == "wholesale",
            ClubOrderSync.eligible_at >= spend_since, ClubOrderSync.eligible_at <= now,
            ClubOrderSync.skipped_reason != "self_dealing").scalar() or 0) if wholesale_enabled else 0
        tiers = db.query(WholesaleTier).filter(WholesaleTier.active.is_(True),
            WholesaleTier.min_spend_toman <= spend).order_by(WholesaleTier.min_spend_toman.desc(),
            WholesaleTier.sort_order, WholesaleTier.id).all() if wholesale_enabled else []
        tier = tiers[0] if tiers else None
        vendor_ids = sorted({int(group.get("vendor_id") or 0) for group in body.groups
                             if int(group.get("vendor_id") or 0) > 0})
        vendor_discounts = {}
        if cfg.vendor_program_enabled and tier and vendor_ids:
            rows = db.query(VendorB2BTierDiscount).filter(VendorB2BTierDiscount.vendor_id.in_(vendor_ids),
                VendorB2BTierDiscount.b2b_tier_id == tier.id, VendorB2BTierDiscount.active.is_(True)).all()
            for row in rows:
                starts = row.starts_at if not row.starts_at or row.starts_at.tzinfo else row.starts_at.replace(tzinfo=timezone.utc)
                ends = row.ends_at if not row.ends_at or row.ends_at.tzinfo else row.ends_at.replace(tzinfo=timezone.utc)
                if (starts is None or starts <= now) and (ends is None or ends > now):
                    vendor_discounts[row.vendor_id] = int(row.extra_pct or 0)
        if cfg.vendor_program_enabled and vendor_ids:
            programs = db.query(VendorMemberProgram).filter(VendorMemberProgram.vendor_id.in_(vendor_ids),
                VendorMemberProgram.joined_at.is_not(None), VendorMemberProgram.left_at.is_(None)).all()
            for row in programs:
                vendor_discounts[row.vendor_id] = min(100, vendor_discounts.get(row.vendor_id, 0) + max(0, int(row.wholesale_extra_pct or 0)))
        seller_discount = 0
        if body.items:
            for item in body.items:
                vendor_id = int(item.get("vendor_id") or 0)
                pct = min(100, max(0, int(vendor_discounts.get(vendor_id, 0))))
                price, qty = max(0, int(item.get("unit_price_toman") or 0)), max(0, int(item.get("qty") or 0))
                seller_discount += (price - price * (100 - pct) // 100) * qty
        else:
            for group in body.groups:
                vendor_id = int(group.get("vendor_id") or 0)
                pct = min(100, max(0, int(vendor_discounts.get(vendor_id, 0))))
                seller_discount += max(0, int(group.get("subtotal_toman") or 0)) * pct // 100
        effective_subtotal = max(0, int(body.subtotal_toman) - seller_discount)
        discount = 0
        if tier and effective_subtotal > 0:
            discount = effective_subtotal * max(0, min(100, int(tier.discount_percent))) // 100
            if tier.discount_cap_toman is not None:
                discount = min(discount, max(0, int(tier.discount_cap_toman)))
        snapshot = {"spend_window_days": window_days, "spend_window_toman": spend,
                    "seller_discount_toman": seller_discount, "effective_subtotal_toman": effective_subtotal,
                    "vendor_discounts_pct": vendor_discounts}
        if tier:
            snapshot.update(wholesale_tier_id=tier.id, wholesale_tier_name_fa=tier.name_fa,
                            wholesale_discount_toman=discount)
        return {"enabled": wholesale_enabled, "member": bool(tier), "member_discount_toman": discount,
                "vendor_discounts_pct": vendor_discounts,
                "vendor_campaign_prices_by_offer": campaign_prices,
                "vendor_campaigns_by_offer": campaign_ids,
                "vendor_campaign_discount_toman": campaign_discount,
                "platform_shipping_discount_toman": 0, "point_multiplier_percent": 100,
                "cashback_percent": 0, "cashback_cap_per_order": 0, "points_estimate": 0, "reservations": [],
                "snapshot": snapshot, "wholesale_tier": snapshot}
    if body.channel != "retail" or not enabled:
        return {"enabled": enabled, "member": False, "member_discount_toman": 0, "platform_shipping_discount_toman": 0,
                "vendor_campaign_prices_by_offer": campaign_prices,
                "vendor_campaigns_by_offer": campaign_ids,
                "vendor_campaign_discount_toman": campaign_discount,
                "point_multiplier_percent": 100, "cashback_percent": 0, "cashback_cap_per_order": 0,
                "points_estimate": 0, "reservations": [], "snapshot": {"vendor_campaign_prices_by_offer": campaign_prices,
                    "vendor_campaigns_by_offer": campaign_ids,
                    "vendor_campaign_discount_toman": campaign_discount}}
    sub = active_subscription(db, body.user_id, now)
    if not sub:
        # Early-access items remain hidden until their public time, even without an active subscription.
        _check_early_access(db, body.items, [], now)
        estimate = _points_estimate(db, body.user_id, seller_priced_subtotal, 0, 100, 0, 0, 0, now)
        return {"enabled": True, "member": False, "member_discount_toman": 0,
                "member_prices_by_offer": {},
                "vendor_campaign_prices_by_offer": campaign_prices,
                "vendor_campaigns_by_offer": campaign_ids,
                "vendor_campaign_discount_toman": campaign_discount,
                "platform_shipping_discount_toman": 0, "point_multiplier_percent": 100,
                "cashback_percent": 0, "cashback_cap_per_order": 0,
                "points_estimate": estimate, "reservations": [],
                "snapshot": {"vendor_campaign_prices_by_offer": campaign_prices,
                    "vendor_campaigns_by_offer": campaign_ids,
                    "vendor_campaign_discount_toman": campaign_discount}}
    perks = perks_for_subscription(db, sub)
    params = {p["type"]: p["params"] for p in perks}
    member_prices_by_offer = {}
    cfg = core.get_settings(db)
    if cfg.vendor_program_enabled and body.items:
        vendor_ids = sorted({int(item.get("vendor_id") or 0) for item in body.items
                             if int(item.get("vendor_id") or 0) > 0})
        enrolled = {row.vendor_id for row in db.query(VendorMemberProgram).filter(
            VendorMemberProgram.vendor_id.in_(vendor_ids), VendorMemberProgram.member_prices_enabled.is_(True),
            VendorMemberProgram.joined_at.is_not(None), VendorMemberProgram.left_at.is_(None)).all()} if vendor_ids else set()
        for item in body.items:
            offer_id = int(item.get("offer_id") or 0)
            vendor_id = int(item.get("vendor_id") or 0)
            member_price = item.get("member_price_toman")
            regular_price = int(item.get("unit_price_toman") or 0)
            if offer_id > 0 and vendor_id in enrolled and member_price is not None:
                member_price = int(member_price)
                if 0 < member_price < regular_price:
                    member_prices_by_offer[offer_id] = member_price
    seller_price_discount, seller_discount_by_vendor, campaign_discount = _seller_price_discounts(
        body.items, campaign_prices, member_prices_by_offer)
    seller_priced_subtotal = max(0, int(body.subtotal_toman) - seller_price_discount)
    member_discount = 0
    p = params.get("member_discount", {})
    minimum = max(0, int(p.get("min_order_toman") or 0))
    if seller_priced_subtotal >= minimum:
        member_discount = seller_priced_subtotal * min(100, max(0, int(p.get("percent") or 0))) // 100
        cap = p.get("cap_toman")
        if cap is not None:
            member_discount = min(member_discount, max(0, int(cap)))
    vendor_free_shipping_ids: list[int] = []
    if cfg.vendor_program_enabled:
        eligible_vendor_ids = sorted({int(group.get("vendor_id") or 0) for group in body.groups
            if str(group.get("chosen_mode") or "") == "vendor_direct"
            and int(group.get("shipping_fee_toman") or 0) > 0 and int(group.get("vendor_id") or 0) > 0})
        if eligible_vendor_ids:
            opted_in = {row.vendor_id for row in db.query(VendorMemberProgram).filter(
                VendorMemberProgram.vendor_id.in_(eligible_vendor_ids), VendorMemberProgram.member_free_shipping.is_(True),
                VendorMemberProgram.joined_at.is_not(None), VendorMemberProgram.left_at.is_(None)).all()}
            vendor_free_shipping_ids = sorted(opted_in)
    eligible_groups = [g for g in body.groups if str(g.get("chosen_mode") or "") in
                       ("platform_warehouse", "platform_fulfilment") and int(g.get("shipping_fee_toman") or 0) > 0]
    eligible_groups.sort(key=lambda g: int(g.get("shipping_fee_toman") or 0), reverse=True)
    def selected_shipping(groups: list[dict]) -> int:
        selected_total = sum(max(0, int(group.get("shipping_fee_toman") or 0)) for group in groups)
        return min(max(0, int(body.platform_shipping_toman)), selected_total)
    platform_discount = 0
    reservations = []
    period = _period_key(now)
    count_perk = params.get("free_shipping_count")
    if count_perk and eligible_groups:
        count = max(0, int(count_perk.get("count_per_month") or 0))
        used = db.query(SubscriptionPerkUsage).filter(SubscriptionPerkUsage.subscription_id == sub.id,
            SubscriptionPerkUsage.perk_type == "free_shipping_count", SubscriptionPerkUsage.period_key == period,
            SubscriptionPerkUsage.status.in_(("reserved", "consumed"))).count()
        minimum = max(0, int(count_perk.get("min_order_toman") or 0))
        allowed_modes = set(count_perk.get("modes") or ["platform_warehouse", "platform_fulfilment"])
        chosen = [g for g in eligible_groups if g.get("chosen_mode") in allowed_modes and
                  max(0, int(g.get("subtotal_toman") or 0) - seller_discount_by_vendor.get(int(g.get("vendor_id") or 0), 0)) >= minimum]
        chosen = chosen[:max(0, count - used)]
        if chosen:
            platform_discount = selected_shipping(chosen)
        if chosen and platform_discount > 0:
            reservations = [{"perk_type": "free_shipping_count", "period_key": period,
                             "vendor_id": int(g["vendor_id"]), "chosen_mode": g.get("chosen_mode"),
                             "group_subtotal_toman": max(0, int(g.get("subtotal_toman") or 0) - seller_discount_by_vendor.get(int(g.get("vendor_id") or 0), 0)),
                             "cart_subtotal_toman": seller_priced_subtotal,
                             "amount_toman": 0, "funded_by": "platform"} for g in chosen]
    threshold = params.get("free_shipping_threshold")
    if not reservations and threshold and eligible_groups and seller_priced_subtotal >= max(0, int(threshold.get("min_order_toman") or 0)):
        allowed_modes = set(threshold.get("modes") or ["platform_warehouse", "platform_fulfilment"])
        chosen = [g for g in eligible_groups if g.get("chosen_mode") in allowed_modes]
        if chosen:
            platform_discount = selected_shipping(chosen)
        if chosen and platform_discount > 0:
            reservations = [{"perk_type": "free_shipping_threshold", "period_key": period,
                             "vendor_id": int(g["vendor_id"]), "chosen_mode": g.get("chosen_mode"),
                             "group_subtotal_toman": max(0, int(g.get("subtotal_toman") or 0) - seller_discount_by_vendor.get(int(g.get("vendor_id") or 0), 0)),
                             "cart_subtotal_toman": seller_priced_subtotal,
                             "amount_toman": 0, "funded_by": "platform"} for g in chosen]
    _check_early_access(db, body.items, perks, now)
    mult = min(1000, max(100, int(params.get("points_multiplier", {}).get("percent") or 100)))
    cashback = min(100, max(0, int(params.get("points_cashback", {}).get("percent") or 0)))
    cashback_cap = max(0, int(params.get("points_cashback", {}).get("cap_per_order") or 0))
    cashback_month_cap = max(0, int(params.get("points_cashback", {}).get("cap_per_month") or 0))
    points_estimate = _points_estimate(db, body.user_id, seller_priced_subtotal, member_discount,
                                       mult, cashback, cashback_cap, cashback_month_cap, now)
    snapshot = {"subscription_id": sub.id, "level_id": sub.level_id, "perks": perks,
                "point_multiplier_percent": mult, "cashback_percent": cashback,
                "cashback_cap_per_order": cashback_cap, "cashback_cap_per_month": cashback_month_cap,
                "member_discount_toman": member_discount,
                "vendor_campaign_prices_by_offer": campaign_prices,
                "vendor_campaigns_by_offer": campaign_ids,
                "vendor_campaign_discount_toman": campaign_discount,
                "platform_shipping_discount_toman": platform_discount, "vendor_free_shipping_vendor_ids": vendor_free_shipping_ids,
                "period_key": period}
    return {"enabled": True, "member": True, "subscription_id": sub.id, "member_discount_toman": member_discount,
            "member_prices_by_offer": member_prices_by_offer,
            "vendor_campaign_prices_by_offer": campaign_prices,
            "vendor_campaigns_by_offer": campaign_ids,
            "vendor_campaign_discount_toman": campaign_discount,
            "vendor_free_shipping_vendor_ids": vendor_free_shipping_ids,
            "platform_shipping_discount_toman": platform_discount, "point_multiplier_percent": mult,
            "cashback_percent": cashback, "cashback_cap_per_order": cashback_cap,
            "cashback_cap_per_month": cashback_month_cap, "points_estimate": points_estimate,
            "reservations": reservations, "snapshot": snapshot}


def _check_early_access(db: Session, items: list[dict], perks: list[dict], now: datetime) -> None:
    early_hours = 0
    for perk in perks:
        if perk["type"] == "early_access":
            early_hours = max(early_hours, max(0, int(perk["params"].get("hours") or 0)))
    for item in items:
        product_id = item.get("product_id")
        if not product_id:
            continue
        query = db.query(EarlyAccessItem).filter(EarlyAccessItem.product_id == int(product_id), EarlyAccessItem.active.is_(True))
        offer_id = item.get("offer_id")
        if offer_id is not None:
            query = query.filter(or_(EarlyAccessItem.offer_id.is_(None), EarlyAccessItem.offer_id == int(offer_id)))
        rows = query.all()
        for row in rows:
            start = row.public_starts_at
            if start.tzinfo is None:
                start = start.replace(tzinfo=timezone.utc)
            if now < start - timedelta(hours=early_hours):
                raise HTTPException(409, detail={"code": "early_access_not_started", "message_fa": "زمان دسترسی به این کالا هنوز نرسیده است"})


class ReservationIn(BaseModel):
    checkout_token: str = Field(min_length=8, max_length=80)
    user_id: int = Field(ge=1)
    reservations: list[dict] = Field(default_factory=list)


@router.post("/internal/club/perk-reservations", dependencies=[Depends(_internal)])
def reserve_perks(body: ReservationIn, db: Session = Depends(get_db)):
    now = _now()
    existing = db.query(SubscriptionPerkUsage).filter_by(checkout_token=body.checkout_token).all()
    if existing:
        reusable = all(row.status in ("reserved", "consumed") for row in existing)
        return {"reserved": reusable, "count": len(existing), "reused": reusable}
    valid_types = {"free_shipping_count", "free_shipping_threshold"}
    sub = active_subscription(db, body.user_id, now)
    if body.reservations and not sub:
        raise HTTPException(409, detail={"code": "subscription_expired"})
    if sub:
        sub = db.query(Subscription).filter_by(id=sub.id).with_for_update().first()
    params = {p["type"]: p["params"] for p in perks_for_subscription(db, sub)}
    period = _period_key(now)
    count_perk = params.get("free_shipping_count") or {}
    threshold_perk = params.get("free_shipping_threshold") or {}
    current_count = db.query(SubscriptionPerkUsage).filter(
        SubscriptionPerkUsage.subscription_id == (sub.id if sub else 0),
        SubscriptionPerkUsage.perk_type == "free_shipping_count",
        SubscriptionPerkUsage.period_key == period,
        SubscriptionPerkUsage.status.in_(("reserved", "consumed"))).count()
    requested_count = 0
    for item in body.reservations:
        perk_type = str(item.get("perk_type") or "")
        if perk_type not in valid_types:
            raise HTTPException(422, detail={"code": "invalid_perk_reservation"})
        if item.get("period_key") != period:
            raise HTTPException(409, detail={"code": "perk_period_changed"})
        if perk_type == "free_shipping_count":
            minimum = max(0, int(count_perk.get("min_order_toman") or 0))
            modes = set(count_perk.get("modes") or ["platform_warehouse", "platform_fulfilment"])
            if not count_perk or item.get("chosen_mode") not in modes or int(item.get("group_subtotal_toman") or 0) < minimum:
                raise HTTPException(409, detail={"code": "perk_not_eligible"})
            requested_count += 1
        else:
            minimum = max(0, int(threshold_perk.get("min_order_toman") or 0))
            modes = set(threshold_perk.get("modes") or ["platform_warehouse", "platform_fulfilment"])
            if (not threshold_perk or item.get("chosen_mode") not in modes
                    or int(item.get("cart_subtotal_toman") or 0) < minimum):
                raise HTTPException(409, detail={"code": "perk_not_eligible"})
        if sub is None:
            raise HTTPException(409, detail={"code": "subscription_expired"})
        db.add(SubscriptionPerkUsage(subscription_id=sub.id, user_id=body.user_id, perk_type=perk_type,
            period_key=str(item.get("period_key") or _period_key(now)), vendor_id=int(item["vendor_id"]),
            checkout_token=body.checkout_token, amount_toman=max(0, int(item.get("amount_toman") or 0)),
            funded_by=str(item.get("funded_by") or "platform"), status="reserved",
            reserved_until=now + timedelta(seconds=900)))
    if requested_count + current_count > max(0, int(count_perk.get("count_per_month") or 0)):
        db.rollback()
        raise HTTPException(409, detail={"code": "perk_limit_reached"})
    db.commit()
    return {"reserved": True, "count": len(body.reservations), "reused": False}


class BindIn(BaseModel):
    order_id: int = Field(ge=1)
    vendor_order_ids: dict[str, int] = Field(default_factory=dict)


@router.post("/internal/club/perk-reservations/{checkout_token}/bind", dependencies=[Depends(_internal)])
def bind_perks(checkout_token: str, body: BindIn, db: Session = Depends(get_db)):
    rows = db.query(SubscriptionPerkUsage).filter_by(checkout_token=checkout_token).all()
    for row in rows:
        row.order_id = body.order_id
        if row.vendor_id is not None and str(row.vendor_id) in body.vendor_order_ids:
            row.vendor_order_id = int(body.vendor_order_ids[str(row.vendor_id)])
        row.status = "consumed"
    db.commit()
    return {"bound": len(rows)}


def bind_reservations_from_feed(db: Session, order: dict) -> int:
    """Recover a post-checkout bind when the fail-open orders callback could not reach club."""
    snapshot = order.get("club_snapshot") or {}
    if isinstance(snapshot, str):
        try:
            snapshot = json.loads(snapshot or "{}")
        except (TypeError, ValueError):
            snapshot = {}
    token = str(snapshot.get("checkout_token") or "").strip()
    if not token:
        return 0
    rows = db.query(SubscriptionPerkUsage).filter_by(checkout_token=token, status="reserved").with_for_update().all()
    if not rows:
        return 0
    vendor_ids = {str(int(row.get("vendor_id") or 0)): int(row["id"])
                  for row in order.get("vendor_orders") or [] if row.get("id") is not None}
    for row in rows:
        row.order_id = int(order["order_id"])
        if row.vendor_id is not None and str(int(row.vendor_id)) in vendor_ids:
            row.vendor_order_id = vendor_ids[str(int(row.vendor_id))]
        row.status = "consumed"
    db.flush()
    return len(rows)


@router.delete("/internal/club/perk-reservations/{checkout_token}", dependencies=[Depends(_internal)])
def release_perks(checkout_token: str, db: Session = Depends(get_db)):
    rows = db.query(SubscriptionPerkUsage).filter_by(checkout_token=checkout_token, status="reserved").all()
    for row in rows:
        row.status = "released"
    db.commit()
    return {"released": len(rows)}


@router.get("/internal/club/members/{user_id}", dependencies=[Depends(_internal)])
def member_summary(user_id: int, db: Session = Depends(get_db)):
    sub = active_subscription(db, user_id)
    if not sub:
        return {"member": False, "plan_code": "", "perks": [], "subscription_id": None}
    level = db.get(PlanLevel, sub.level_id)
    return {"member": True, "plan_code": level.code if level else "", "perks": _perk_rows(db, sub.level_id),
            "subscription_id": sub.id, "ends_at": sub.ends_at.isoformat()}
