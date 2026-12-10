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
from app.db import get_db
from app.jalali import TEHRAN, add_jalali_months, to_jalali
from app.points import core
from app.points.models import (ClubAccount, ClubOrderSync, ClubTier, EarlyAccessItem, PlanLevel, PlanPerk,
                               PlanPrice, Subscription, SubscriptionMonthlyClaim, SubscriptionPerkUsage,
                               SubscriptionPurchase)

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
        payload = jwt.decode(creds.credentials, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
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
    common = {"id": row.id, "user_id": row.user_id, "amount_toman": row.final_price_toman,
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


def _points_estimate(db: Session, user_id: int, subtotal_toman: int, member_discount_toman: int,
                     point_multiplier_percent: int, cashback_percent: int, cashback_cap_per_order: int,
                     cashback_cap_per_month: int, now: datetime) -> int:
    cfg = core.get_settings(db)
    base = max(0, int(subtotal_toman or 0) - int(member_discount_toman or 0))
    points = core.points_for(base, cfg.earn_every_toman, cfg.earn_points, cfg.points_cap_per_order)
    if cfg.tiers_enabled and int(cfg.tier_window_days or 0) > 0:
        account = db.get(ClubAccount, int(user_id))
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
        from sqlalchemy import func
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
        discount = 0
        if tier and body.subtotal_toman > 0:
            discount = body.subtotal_toman * max(0, min(100, int(tier.discount_percent))) // 100
            if tier.discount_cap_toman is not None:
                discount = min(discount, max(0, int(tier.discount_cap_toman)))
        snapshot = {"wholesale_tier_id": tier.id, "wholesale_tier_name_fa": tier.name_fa,
                    "wholesale_discount_toman": discount, "spend_window_days": window_days,
                    "spend_window_toman": spend} if tier else {}
        return {"enabled": wholesale_enabled, "member": bool(tier), "member_discount_toman": discount,
                "platform_shipping_discount_toman": 0, "point_multiplier_percent": 100,
                "cashback_percent": 0, "cashback_cap_per_order": 0, "points_estimate": 0,
                "reservations": [], "snapshot": snapshot, "wholesale_tier": snapshot}
    if body.channel != "retail" or not enabled:
        return {"enabled": enabled, "member": False, "member_discount_toman": 0,
                "platform_shipping_discount_toman": 0,
                "point_multiplier_percent": 100, "cashback_percent": 0, "cashback_cap_per_order": 0,
                "points_estimate": 0, "reservations": [], "snapshot": {}}
    sub = active_subscription(db, body.user_id, now)
    if not sub:
        # Early-access items remain hidden until their public time, even without an active subscription.
        _check_early_access(db, body.items, [], now)
        estimate = _points_estimate(db, body.user_id, body.subtotal_toman, 0, 100, 0, 0, 0, now)
        return {"enabled": True, "member": False, "member_discount_toman": 0,
                "platform_shipping_discount_toman": 0,
                "point_multiplier_percent": 100, "cashback_percent": 0, "cashback_cap_per_order": 0,
                "points_estimate": estimate, "reservations": [], "snapshot": {}}
    perks = perks_for_subscription(db, sub)
    params = {p["type"]: p["params"] for p in perks}
    member_discount = 0
    p = params.get("member_discount", {})
    minimum = max(0, int(p.get("min_order_toman") or 0))
    if body.subtotal_toman >= minimum:
        member_discount = body.subtotal_toman * min(100, max(0, int(p.get("percent") or 0))) // 100
        cap = p.get("cap_toman")
        if cap is not None:
            member_discount = min(member_discount, max(0, int(cap)))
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
        chosen = [g for g in eligible_groups if g.get("chosen_mode") in allowed_modes and int(g.get("subtotal_toman") or 0) >= minimum]
        chosen = chosen[:max(0, count - used)]
        if chosen:
            platform_discount = selected_shipping(chosen)
        if chosen and platform_discount > 0:
            reservations = [{"perk_type": "free_shipping_count", "period_key": period,
                             "vendor_id": int(g["vendor_id"]), "chosen_mode": g.get("chosen_mode"),
                             "group_subtotal_toman": int(g.get("subtotal_toman") or 0),
                             "cart_subtotal_toman": body.subtotal_toman,
                             "amount_toman": 0, "funded_by": "platform"} for g in chosen]
    threshold = params.get("free_shipping_threshold")
    if not reservations and threshold and eligible_groups and body.subtotal_toman >= max(0, int(threshold.get("min_order_toman") or 0)):
        allowed_modes = set(threshold.get("modes") or ["platform_warehouse", "platform_fulfilment"])
        chosen = [g for g in eligible_groups if g.get("chosen_mode") in allowed_modes]
        if chosen:
            platform_discount = selected_shipping(chosen)
        if chosen and platform_discount > 0:
            reservations = [{"perk_type": "free_shipping_threshold", "period_key": period,
                             "vendor_id": int(g["vendor_id"]), "chosen_mode": g.get("chosen_mode"),
                             "group_subtotal_toman": int(g.get("subtotal_toman") or 0),
                             "cart_subtotal_toman": body.subtotal_toman,
                             "amount_toman": 0, "funded_by": "platform"} for g in chosen]
    _check_early_access(db, body.items, perks, now)
    mult = min(1000, max(100, int(params.get("points_multiplier", {}).get("percent") or 100)))
    cashback = min(100, max(0, int(params.get("points_cashback", {}).get("percent") or 0)))
    cashback_cap = max(0, int(params.get("points_cashback", {}).get("cap_per_order") or 0))
    cashback_month_cap = max(0, int(params.get("points_cashback", {}).get("cap_per_month") or 0))
    points_estimate = _points_estimate(db, body.user_id, body.subtotal_toman, member_discount, mult,
                                       cashback, cashback_cap, cashback_month_cap, now)
    snapshot = {"subscription_id": sub.id, "level_id": sub.level_id, "perks": perks,
                "point_multiplier_percent": mult, "cashback_percent": cashback,
                "cashback_cap_per_order": cashback_cap, "cashback_cap_per_month": cashback_month_cap,
                "member_discount_toman": member_discount,
                "platform_shipping_discount_toman": platform_discount, "period_key": period}
    return {"enabled": True, "member": True, "subscription_id": sub.id, "member_discount_toman": member_discount,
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
