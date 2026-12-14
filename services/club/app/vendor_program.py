"""Vendor membership and paid-plan endpoints for vendor service and payments."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Body, Depends, HTTPException
from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.jalali import TEHRAN, add_jalali_months, to_gregorian, to_jalali
from app.admin import require_admin
from app.points import core
from app.points.models import (ClubSettings, FeaturedSlot, VendorAffiliateBonus, VendorB2BTierDiscount, VendorCampaign,
    VendorCampaignEnrollment, VendorMemberProgram, VendorPlanLevel, VendorPlanPerk, VendorPlanPrice,
    VendorPlanPurchase, VendorPlanSubscription, VendorRebate, VendorStatus, VendorTier)
from app.subscriptions import _internal

router = APIRouter()


def _lock_vendor_plan_flow(db: Session, vendor_id: int) -> None:
    # Serialize checkout and payment transitions for one vendor on PostgreSQL.
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(730042, :vendor_id)"), {"vendor_id": int(vendor_id)})


def _next_jalali_month_start(now: datetime) -> datetime:
    local = now.astimezone(TEHRAN)
    jy, jm, _ = to_jalali(local.year, local.month, local.day)
    index = jy * 12 + jm
    next_year, month_zero = divmod(index, 12)
    gy, gm, gd = to_gregorian(next_year, month_zero + 1, 1)
    return datetime(gy, gm, gd, tzinfo=TEHRAN)


def _tier_matches(tier: VendorTier, metrics: dict) -> bool:
    if int(metrics.get("delivered") or 0) < int(tier.min_delivered or 0):
        return False
    if int(metrics.get("sales_net_toman") or 0) < int(tier.min_sales_toman or 0):
        return False
    if int(metrics.get("age_days") or 0) < int(tier.min_age_days or 0):
        return False
    if tier.min_score is not None and (metrics.get("score") is None or float(metrics["score"]) < float(tier.min_score)):
        return False
    for field in ("cancel", "late", "return"):
        limit = getattr(tier, f"max_{field}_rate_bp")
        actual = metrics.get(f"{field}_rate_bp")
        if limit is not None and (actual is None or int(actual) > int(limit)):
            return False
    return True


def evaluate_vendor_tiers(db: Session, vendor_metrics: list[dict], now: datetime | None = None) -> list[dict]:
    now = now or datetime.now(timezone.utc)
    next_eval = _next_jalali_month_start(now)
    tiers = db.query(VendorTier).filter(VendorTier.active.is_(True)).order_by(
        VendorTier.min_delivered.desc(), VendorTier.min_sales_toman.desc(),
        VendorTier.min_score.desc().nullslast(), VendorTier.min_age_days.desc(),
        VendorTier.sort_order, VendorTier.id).all()
    output = []
    for metrics in vendor_metrics:
        vendor_id = int(metrics.get("vendor_id") or 0)
        if vendor_id <= 0:
            continue
        row = db.get(VendorStatus, vendor_id) or VendorStatus(vendor_id=vendor_id)
        due = row.evaluated_at is None or (row.next_eval_at is not None and _aware(row.next_eval_at) <= now)
        if row.next_eval_at is None:
            due = True
        if due:
            manual = (db.query(VendorTier).filter(VendorTier.id == row.manual_override_tier_id,
                VendorTier.active.is_(True)).first() if row.manual_override_tier_id else None)
            tier = manual or next((candidate for candidate in tiers if _tier_matches(candidate, metrics)), None)
            row.tier_id = tier.id if tier else None
            row.evaluated_at = now
            row.next_eval_at = next_eval
            row.metrics_json = json.dumps(metrics, ensure_ascii=False, sort_keys=True)
            db.add(row)
        tier = db.get(VendorTier, row.tier_id) if row.tier_id else None
        output.append({"vendor_id": vendor_id, "tier_id": row.tier_id,
                       "tier_code": tier.code if tier else "", "badge_fa": tier.badge_fa if tier else "",
                       "evaluated_at": row.evaluated_at.isoformat() if row.evaluated_at else None,
                       "next_eval_at": row.next_eval_at.isoformat() if row.next_eval_at else None,
                       "metrics": json.loads(row.metrics_json or "{}")})
    db.flush()
    return output


def _aware(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _price(row: VendorPlanPrice, now: datetime) -> dict:
    start, end = _aware(row.discount_starts_at), _aware(row.discount_ends_at)
    discount = row.discount_type != "none" and (start is None or start <= now) and (end is None or end > now)
    amount = max(0, int(row.price_toman))
    if discount:
        value = max(0, int(row.discount_value or 0))
        amount = amount - (amount * min(100, value) // 100) if row.discount_type == "percent" else max(0, amount - value)
    return {"id": row.id, "duration_months": row.duration_months, "base_price_toman": row.price_toman,
            "final_price_toman": amount, "discount_type": row.discount_type if discount else "none",
            "discount_value": row.discount_value if discount else 0, "active": row.active}


@router.get("/internal/club/vendor-plans", dependencies=[Depends(_internal)])
def vendor_plans(db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    cfg = db.get(ClubSettings, 1)
    if not cfg or not cfg.vendor_program_enabled:
        return []
    levels = db.query(VendorPlanLevel).filter_by(is_active=True).order_by(VendorPlanLevel.sort_order, VendorPlanLevel.id).all()
    return [{"id": level.id, "code": level.code, "title_fa": level.title_fa,
             "description_fa": level.description_fa,
             "perks": [{"type": p.type, "params": json.loads(p.params_json or "{}")}
                       for p in db.query(VendorPlanPerk).filter_by(level_id=level.id).order_by(VendorPlanPerk.sort_order)],
             "prices": [_price(p, now) for p in db.query(VendorPlanPrice).filter_by(level_id=level.id, active=True).order_by(VendorPlanPrice.duration_months)]}
            for level in levels]


@router.get("/internal/club/vendor-program/status", dependencies=[Depends(_internal)])
def vendor_program_status(db: Session = Depends(get_db)):
    cfg = db.get(ClubSettings, 1)
    return {"enabled": bool(cfg and cfg.vendor_program_enabled),
            "affiliate_enabled": bool(cfg and cfg.affiliate_enabled)}


class VendorCheckoutIn(BaseModel):
    vendor_id: int = Field(ge=1)
    payer_user_id: int = Field(ge=1)
    vendor_plan_price_id: int = Field(ge=1)
    idempotency_key: str = Field(min_length=8, max_length=80)
    expected_final_price_toman: int | None = Field(None, ge=0)


@router.post("/internal/club/vendors/{vendor_id}/plan-checkout", dependencies=[Depends(_internal)])
def checkout_plan(vendor_id: int, body: VendorCheckoutIn, db: Session = Depends(get_db)):
    cfg = db.get(ClubSettings, 1)
    if not cfg or not cfg.vendor_program_enabled:
        raise HTTPException(409, detail={"code": "vendor_program_disabled"})
    if body.vendor_id != vendor_id:
        raise HTTPException(422, detail={"code": "vendor_mismatch"})
    _lock_vendor_plan_flow(db, vendor_id)
    existing = db.query(VendorPlanPurchase).filter_by(vendor_id=vendor_id, idempotency_key=body.idempotency_key).first()
    if existing:
        return {"purchase_id": existing.id, "amount": existing.final_price_toman, "status": existing.status}
    now = datetime.now(timezone.utc)
    pending = db.query(VendorPlanPurchase.id).filter(
        VendorPlanPurchase.vendor_id == vendor_id,
        VendorPlanPurchase.status == "created",
        VendorPlanPurchase.expires_at > now,
    ).first()
    if pending:
        raise HTTPException(409, detail={
            "code": "vendor_plan_purchase_in_progress",
            "message_fa": "پرداخت پلن قبلی فروشنده در حال انجام است",
        })
    price = db.get(VendorPlanPrice, body.vendor_plan_price_id)
    if not price or not price.active:
        raise HTTPException(404, detail={"code": "vendor_plan_price_unavailable"})
    level = db.get(VendorPlanLevel, price.level_id)
    if not level or not level.is_active:
        raise HTTPException(409, detail={"code": "vendor_plan_unavailable"})
    calculated = _price(price, now)
    amount = calculated["final_price_toman"]
    if body.expected_final_price_toman is not None and body.expected_final_price_toman != amount:
        raise HTTPException(409, detail={"code": "vendor_plan_price_changed", "final_price_toman": amount})
    if amount <= 0:
        raise HTTPException(422, detail={"code": "vendor_plan_zero_price"})
    current = db.query(VendorPlanSubscription).filter(VendorPlanSubscription.vendor_id == vendor_id,
        VendorPlanSubscription.status == "active", VendorPlanSubscription.ends_at > now).order_by(
        VendorPlanSubscription.ends_at.desc(), VendorPlanSubscription.id.desc()).first()
    current_end = _aware(current.ends_at) if current else None
    starts = max(current_end, now) if current_end else now
    anchor = current.anchor_day if current else to_jalali(*starts.astimezone(TEHRAN).timetuple()[:3])[2]
    ends = add_jalali_months(starts, price.duration_months, anchor)
    row = VendorPlanPurchase(vendor_id=vendor_id, payer_user_id=body.payer_user_id, level_id=level.id,
        vendor_plan_price_id=price.id, duration_months=price.duration_months, base_price_toman=price.price_toman,
        discount_type=calculated["discount_type"], discount_value=calculated["discount_value"],
        final_price_toman=amount, idempotency_key=body.idempotency_key, expires_at=now + timedelta(minutes=30),
        starts_at_snapshot=starts, ends_at_snapshot=ends, anchor_day_snapshot=anchor,
        snapshot_json=json.dumps({"title_fa": level.title_fa, "price": calculated, "starts_at": starts.isoformat(),
                                 "ends_at": ends.isoformat(), "anchor_day": anchor}, ensure_ascii=False))
    db.add(row); db.commit(); db.refresh(row)
    return {"purchase_id": row.id, "amount": row.final_price_toman, "status": row.status}


@router.get("/internal/club/vendor-purchases/{purchase_id}/payable", dependencies=[Depends(_internal)])
def vendor_purchase_payable(purchase_id: int, db: Session = Depends(get_db)):
    row = db.get(VendorPlanPurchase, purchase_id)
    if not row:
        raise HTTPException(404, detail={"code": "vendor_purchase_not_found"})
    expires_at = _aware(row.expires_at)
    if row.status == "paid":
        reason = "paid"
    elif row.status != "created":
        reason = row.status
    elif expires_at <= datetime.now(timezone.utc):
        reason = "expired"
    else:
        reason = ""
    return {"payable": not reason, "reason": reason, "id": row.id, "user_id": row.payer_user_id,
            "user_realm": "seller", "amount_toman": row.final_price_toman, "expires_at": expires_at.isoformat()}


class VendorMarkPaidIn(BaseModel):
    verified_at: datetime


@router.post("/internal/club/vendor-purchases/{purchase_id}/mark-paid", dependencies=[Depends(_internal)])
def vendor_purchase_mark_paid(purchase_id: int, body: VendorMarkPaidIn, db: Session = Depends(get_db)):
    row = db.query(VendorPlanPurchase).filter_by(id=purchase_id).with_for_update().first()
    if not row:
        raise HTTPException(404, detail={"code": "vendor_purchase_not_found"})
    if row.status == "paid":
        return {"paid": True, "subscription_id": row.subscription_id, "already_paid": True}
    if row.status != "created":
        raise HTTPException(409, detail={"code": "vendor_purchase_not_payable"})
    _lock_vendor_plan_flow(db, row.vendor_id)
    if body.verified_at.tzinfo is None:
        raise HTTPException(422, detail={"code": "verified_at_timezone_required"})
    expires_at = _aware(row.expires_at)
    grace = max(0, int(core.get_settings(db).payment_grace_seconds or 0))
    if body.verified_at.astimezone(timezone.utc) > expires_at + timedelta(seconds=grace):
        raise HTTPException(409, detail={"code": "expired"})
    now = datetime.now(timezone.utc)
    starts = _aware(row.starts_at_snapshot)
    ends = _aware(row.ends_at_snapshot)
    anchor = row.anchor_day_snapshot
    if starts is None or ends is None or anchor is None:
        current = db.query(VendorPlanSubscription).filter(VendorPlanSubscription.vendor_id == row.vendor_id,
            VendorPlanSubscription.status == "active", VendorPlanSubscription.ends_at > now).order_by(
            VendorPlanSubscription.ends_at.desc(), VendorPlanSubscription.id.desc()).first()
        current_end = _aware(current.ends_at) if current else None
        starts = max(current_end, now) if current_end else now
        anchor = current.anchor_day if current else to_jalali(*starts.astimezone(TEHRAN).timetuple()[:3])[2]
        ends = add_jalali_months(starts, row.duration_months, anchor)
    else:
        current = db.query(VendorPlanSubscription).filter(
            VendorPlanSubscription.vendor_id == row.vendor_id,
            VendorPlanSubscription.status == "active",
            VendorPlanSubscription.ends_at > starts,
        ).order_by(VendorPlanSubscription.ends_at.desc(), VendorPlanSubscription.id.desc()).first()
        current_end = _aware(current.ends_at) if current else None
        if current_end is not None and current_end > starts:
            starts = current_end
            ends = add_jalali_months(starts, row.duration_months, anchor)
    sub = VendorPlanSubscription(vendor_id=row.vendor_id, level_id=row.level_id, duration_months=row.duration_months,
        anchor_day=anchor, starts_at=starts, ends_at=ends, source="purchase", status="active")
    db.add(sub); db.flush()
    row.status, row.paid_at, row.subscription_id = "paid", now, sub.id
    db.commit()
    return {"paid": True, "subscription_id": sub.id, "already_paid": False}


@router.get("/internal/club/vendors/{vendor_id}/summary", dependencies=[Depends(_internal)])
def vendor_summary(vendor_id: int, db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    sub = db.query(VendorPlanSubscription).filter(VendorPlanSubscription.vendor_id == vendor_id,
        VendorPlanSubscription.status == "active", VendorPlanSubscription.starts_at <= now,
        VendorPlanSubscription.ends_at > now).order_by(VendorPlanSubscription.ends_at.desc()).first()
    level = db.get(VendorPlanLevel, sub.level_id) if sub else None
    vendor_status = db.get(VendorStatus, vendor_id)
    vendor_tier = db.get(VendorTier, vendor_status.tier_id) if vendor_status and vendor_status.tier_id else None
    perks = [{"type": p.type, "params": json.loads(p.params_json or "{}")}
             for p in db.query(VendorPlanPerk).filter_by(level_id=level.id).order_by(VendorPlanPerk.sort_order)] if level else []
    return {"vendor_id": vendor_id, "tier": (_tier_out(vendor_tier) if vendor_tier else None),
            "tier_metrics": json.loads(vendor_status.metrics_json or "{}") if vendor_status else {},
            "subscription": ({"id": sub.id, "level_id": level.id,
            "title_fa": level.title_fa, "starts_at": sub.starts_at.isoformat(), "ends_at": sub.ends_at.isoformat(),
            "perks": perks} if sub and level else None)}


class MemberProgramIn(BaseModel):
    member_prices_enabled: bool = False
    member_free_shipping: bool = False
    wholesale_extra_pct: int = Field(0, ge=0, le=100)
    accept_terms: bool


class VendorTierIn(BaseModel):
    code: str = Field(min_length=2, max_length=32, pattern=r"^[a-z0-9_-]+$")
    name_fa: str = Field(min_length=1, max_length=80)
    min_delivered: int = Field(0, ge=0)
    min_sales_toman: int = Field(0, ge=0)
    min_score: float | None = Field(None, ge=0, le=5)
    max_cancel_rate_bp: int | None = Field(None, ge=0, le=10000)
    max_late_rate_bp: int | None = Field(None, ge=0, le=10000)
    max_return_rate_bp: int | None = Field(None, ge=0, le=10000)
    min_age_days: int = Field(0, ge=0)
    commission_rebate_pct: int = Field(0, ge=0, le=100)
    featured_slots: int = Field(0, ge=0)
    badge_fa: str = Field("", max_length=80)
    support_priority: bool = False
    active: bool = False
    sort_order: int = 0


def _tier_out(row: VendorTier) -> dict:
    return {key: getattr(row, key) for key in (
        "id", "code", "name_fa", "min_delivered", "min_sales_toman", "min_score",
        "max_cancel_rate_bp", "max_late_rate_bp", "max_return_rate_bp", "min_age_days",
        "commission_rebate_pct", "featured_slots", "badge_fa", "support_priority", "active", "sort_order")}


def _tier_has_threshold(data: dict) -> bool:
    return bool(int(data.get("min_delivered") or 0) > 0 or int(data.get("min_sales_toman") or 0) > 0
        or int(data.get("min_age_days") or 0) > 0 or data.get("min_score") is not None
        or any(data.get(key) is not None for key in ("max_cancel_rate_bp", "max_late_rate_bp", "max_return_rate_bp")))


@router.put("/internal/club/vendors/{vendor_id}/member-program", dependencies=[Depends(_internal)])
def member_program(vendor_id: int, body: MemberProgramIn, db: Session = Depends(get_db)):
    cfg = db.get(ClubSettings, 1)
    if not cfg or not cfg.vendor_program_enabled:
        raise HTTPException(409, detail={"code": "vendor_program_disabled"})
    row = db.get(VendorMemberProgram, vendor_id) or VendorMemberProgram(vendor_id=vendor_id)
    if not body.accept_terms:
        row.left_at = datetime.now(timezone.utc)
        row.member_prices_enabled = row.member_free_shipping = False
        row.wholesale_extra_pct = 0
    else:
        if row.joined_at is None or row.left_at is not None:
            row.joined_at = datetime.now(timezone.utc)
        row.left_at = None
        row.member_prices_enabled = body.member_prices_enabled
        row.member_free_shipping = body.member_free_shipping
        row.wholesale_extra_pct = body.wholesale_extra_pct
        row.terms_version = "club-member-v1"
    db.add(row); db.commit(); db.refresh(row)
    return {"vendor_id": row.vendor_id, "member_prices_enabled": row.member_prices_enabled,
            "member_free_shipping": row.member_free_shipping, "wholesale_extra_pct": row.wholesale_extra_pct,
            "joined_at": row.joined_at.isoformat() if row.joined_at else None,
            "left_at": row.left_at.isoformat() if row.left_at else None, "terms_version": row.terms_version}


@router.get("/internal/club/vendors/{vendor_id}/member-program", dependencies=[Depends(_internal)])
def get_member_program(vendor_id: int, db: Session = Depends(get_db)):
    cfg = db.get(ClubSettings, 1)
    row = db.get(VendorMemberProgram, vendor_id)
    return {"enabled": bool(cfg and cfg.vendor_program_enabled), "vendor_id": vendor_id,
            "member_prices_enabled": bool(row and row.member_prices_enabled),
            "member_free_shipping": bool(row and row.member_free_shipping),
            "wholesale_extra_pct": int(row.wholesale_extra_pct) if row else 0,
            "joined_at": row.joined_at.isoformat() if row and row.joined_at else None,
            "left_at": row.left_at.isoformat() if row and row.left_at else None,
            "terms_version": row.terms_version if row else ""}


@router.get("/internal/club/member-price-vendors", dependencies=[Depends(_internal)])
def member_price_vendors(db: Session = Depends(get_db)):
    cfg = db.get(ClubSettings, 1)
    rows = db.query(VendorMemberProgram).filter(VendorMemberProgram.member_prices_enabled.is_(True),
        VendorMemberProgram.joined_at.is_not(None), VendorMemberProgram.left_at.is_(None)).all()
    return {"enabled": bool(cfg and cfg.vendor_program_enabled),
            "vendors": ([{"vendor_id": row.vendor_id, "enabled": True} for row in rows]
                        if cfg and cfg.vendor_program_enabled else [])}


@router.get("/admin/club/vendor-plan-levels")
def admin_vendor_plans(_: dict = Depends(require_admin), db: Session = Depends(get_db)):
    levels = db.query(VendorPlanLevel).order_by(VendorPlanLevel.sort_order, VendorPlanLevel.id).all()
    return [{"id": l.id, "code": l.code, "title_fa": l.title_fa, "description_fa": l.description_fa,
             "is_active": l.is_active, "sort_order": l.sort_order,
             "prices": [_price(p, datetime.now(timezone.utc)) for p in db.query(VendorPlanPrice).filter_by(level_id=l.id).order_by(VendorPlanPrice.duration_months)],
             "perks": [{"id": p.id, "type": p.type, "params": json.loads(p.params_json or "{}"), "sort_order": p.sort_order}
                       for p in db.query(VendorPlanPerk).filter_by(level_id=l.id).order_by(VendorPlanPerk.sort_order)]} for l in levels]


@router.post("/admin/club/vendor-plan-levels")
def create_vendor_plan(body: dict, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    required = {"code", "title_fa"}
    if not required <= body.keys() or set(body) - {"code", "title_fa", "description_fa", "is_active", "sort_order"}:
        raise HTTPException(422, detail={"code": "invalid_fields"})
    if not 2 <= len(str(body["code"])) <= 48 or not all(c.isalnum() or c in "_-" for c in str(body["code"])):
        raise HTTPException(422, detail={"code": "invalid_plan_code"})
    row = VendorPlanLevel(code=body["code"], title_fa=body["title_fa"], description_fa=body.get("description_fa", ""),
        is_active=bool(body.get("is_active", False)), sort_order=int(body.get("sort_order", 0)))
    db.add(row)
    try: db.commit()
    except Exception:
        db.rollback(); raise HTTPException(409, detail={"code": "vendor_plan_code_exists"})
    db.refresh(row)
    return {"id": row.id, "code": row.code, "title_fa": row.title_fa, "is_active": row.is_active}


@router.patch("/admin/club/vendor-plan-levels/{level_id}")
def patch_vendor_plan(level_id: int, body: dict, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    row = db.get(VendorPlanLevel, level_id)
    allowed = {"title_fa", "description_fa", "is_active", "sort_order"}
    if not row:
        raise HTTPException(404, detail={"code": "vendor_plan_not_found"})
    if set(body) - allowed:
        raise HTTPException(422, detail={"code": "invalid_fields"})
    for key, value in body.items(): setattr(row, key, value)
    db.commit(); db.refresh(row)
    return {"id": row.id, "code": row.code, "title_fa": row.title_fa, "is_active": row.is_active}


@router.put("/admin/club/vendor-plan-levels/{level_id}/prices")
def save_vendor_plan_prices(level_id: int, body: list[dict], _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    if not db.get(VendorPlanLevel, level_id) or len(body) != 3 or {p.get("duration_months") for p in body} != {1, 3, 12}:
        raise HTTPException(422, detail={"code": "price_matrix_requires_1_3_12_months"})
    rows = []
    for item in body:
        if item.get("price_toman", -1) < 0 or item.get("discount_type", "none") not in ("none", "percent", "fixed"):
            raise HTTPException(422, detail={"code": "invalid_vendor_plan_price"})
        dtype, value = item.get("discount_type", "none"), int(item.get("discount_value", 0))
        if value < 0 or (dtype == "percent" and value > 100) or (dtype == "fixed" and value > item["price_toman"]):
            raise HTTPException(422, detail={"code": "invalid_vendor_plan_discount"})
        row = db.query(VendorPlanPrice).filter_by(level_id=level_id, duration_months=item["duration_months"]).first()
        if row is None: row = VendorPlanPrice(level_id=level_id, duration_months=item["duration_months"])
        for key in ("price_toman", "discount_type", "discount_value", "discount_starts_at", "discount_ends_at", "active"):
            if key in item: setattr(row, key, item[key])
        rows.append(row); db.add(row)
    db.commit()
    return [_price(r, datetime.now(timezone.utc)) for r in rows]


@router.put("/admin/club/vendor-plan-levels/{level_id}/perks")
def save_vendor_plan_perks(level_id: int, body: list[dict], _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    allowed = {"commission_rebate_pct", "featured_slots", "badge", "support_priority", "campaign_early_access"}
    if not db.get(VendorPlanLevel, level_id):
        raise HTTPException(404, detail={"code": "vendor_plan_not_found"})
    if any(p.get("type") not in allowed or not isinstance(p.get("params", {}), dict) for p in body):
        raise HTTPException(422, detail={"code": "invalid_vendor_plan_perk"})
    db.query(VendorPlanPerk).filter_by(level_id=level_id).delete()
    rows = [VendorPlanPerk(level_id=level_id, type=p["type"], params_json=json.dumps(p.get("params", {})),
                           sort_order=int(p.get("sort_order", i))) for i, p in enumerate(body)]
    db.add_all(rows); db.commit()
    return [{"type": row.type, "params": json.loads(row.params_json), "sort_order": row.sort_order} for row in rows]


@router.get("/admin/club/vendor-tiers")
def admin_vendor_tiers(_: dict = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.query(VendorTier).order_by(VendorTier.sort_order, VendorTier.id).all()
    return [_tier_out(row) for row in rows]


@router.post("/admin/club/vendor-tiers")
def admin_create_vendor_tier(body: VendorTierIn, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    data = body.model_dump()
    if body.active and not _tier_has_threshold(data):
        raise HTTPException(422, detail={"code": "vendor_tier_threshold_required"})
    row = VendorTier(**data)
    db.add(row)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, detail={"code": "vendor_tier_code_exists"}) from exc
    db.refresh(row)
    return _tier_out(row)


@router.patch("/admin/club/vendor-tiers/{tier_id}")
def admin_patch_vendor_tier(tier_id: int, body: dict, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    row = db.get(VendorTier, tier_id)
    if row is None:
        raise HTTPException(404, detail={"code": "vendor_tier_not_found"})
    allowed = set(VendorTierIn.model_fields) - {"code"}
    if set(body) - allowed:
        raise HTTPException(422, detail={"code": "invalid_fields"})
    merged = _tier_out(row) | body
    if merged.get("active") and not _tier_has_threshold(merged):
        raise HTTPException(422, detail={"code": "vendor_tier_threshold_required"})
    try:
        for key, value in body.items():
            setattr(row, key, value)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(422, detail={"code": "invalid_vendor_tier"}) from exc
    db.refresh(row)
    return _tier_out(row)


@router.get("/admin/club/vendor-status")
def admin_vendor_status(_: dict = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.query(VendorStatus).order_by(VendorStatus.vendor_id).limit(1000).all()
    return [{"vendor_id": row.vendor_id, "tier_id": row.tier_id,
             "tier": _tier_out(db.get(VendorTier, row.tier_id)) if row.tier_id and db.get(VendorTier, row.tier_id) else None,
             "evaluated_at": row.evaluated_at.isoformat() if row.evaluated_at else None,
             "next_eval_at": row.next_eval_at.isoformat() if row.next_eval_at else None,
             "metrics": json.loads(row.metrics_json or "{}"),
             "manual_override_tier_id": row.manual_override_tier_id, "override_reason": row.override_reason}
            for row in rows]


@router.patch("/admin/club/vendor-status/{vendor_id}/override")
def admin_vendor_tier_override(vendor_id: int, body: dict, admin: dict = Depends(require_admin), db: Session = Depends(get_db)):
    if set(body) - {"tier_id", "reason"} or "tier_id" not in body:
        raise HTTPException(422, detail={"code": "invalid_fields"})
    tier_id = body.get("tier_id")
    reason = str(body.get("reason") or "").strip()
    tier = None
    if tier_id is not None:
        try:
            tier_id = int(tier_id)
        except (TypeError, ValueError) as exc:
            raise HTTPException(422, detail={"code": "invalid_tier_id"}) from exc
        tier = db.query(VendorTier).filter(VendorTier.id == tier_id, VendorTier.active.is_(True)).first()
        if tier is None:
            raise HTTPException(422, detail={"code": "active_vendor_tier_required"})
        if len(reason) < 3:
            raise HTTPException(422, detail={"code": "override_reason_required"})
    row = db.get(VendorStatus, vendor_id) or VendorStatus(vendor_id=vendor_id)
    row.manual_override_tier_id = tier.id if tier else None
    row.override_reason = reason[:500] if tier else ""
    row.next_eval_at = datetime.now(timezone.utc)
    db.add(row)
    db.commit()
    return {"vendor_id": vendor_id, "manual_override_tier_id": row.manual_override_tier_id,
            "override_reason": row.override_reason}


class VendorCampaignIn(BaseModel):
    kind: str = Field(pattern=r"^(new_vendor_rebate|sale)$")
    params: dict = Field(default_factory=dict)
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None
    active: bool = False


class FeaturedSlotIn(BaseModel):
    vendor_id: int = Field(ge=1)
    product_id: int | None = Field(None, ge=1)
    offer_id: int | None = Field(None, ge=1)
    placement: str = Field(pattern=r"^(home|category)$")
    category_id: int | None = Field(None, ge=1)
    source: str = Field(default="admin", pattern=r"^(tier|plan|admin)$")
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None
    status: str = Field(default="inactive", pattern=r"^(inactive|active|expired)$")


class B2BDiscountIn(BaseModel):
    b2b_tier_id: int = Field(ge=1)
    extra_pct: int = Field(0, ge=0, le=100)
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None
    active: bool = False


class VendorAffiliateBonusIn(BaseModel):
    scope: str = Field(pattern=r"^(all|category|product)$")
    scope_id: int | None = Field(None, ge=1)
    extra_bp: int = Field(0, ge=0, le=10000)
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None
    active: bool = False


def _validate_vendor_affiliate_bonus(body: VendorAffiliateBonusIn) -> None:
    if (body.scope == "all") != (body.scope_id is None) or (body.starts_at and body.ends_at and body.ends_at <= body.starts_at):
        raise HTTPException(422, detail={"code": "invalid_vendor_affiliate_bonus"})
    if body.active and not (settings.payments_service_url or "").strip():
        raise HTTPException(409, detail={"code": "payments_service_required_for_vendor_affiliate_bonus"})


def _campaign_out(row: VendorCampaign) -> dict:
    return {"id": row.id, "kind": row.kind, "params": json.loads(row.params_json or "{}"),
            "starts_at": row.starts_at.isoformat() if row.starts_at else None,
            "ends_at": row.ends_at.isoformat() if row.ends_at else None, "active": bool(row.active)}


def _validate_campaign(body: VendorCampaignIn) -> dict:
    params = body.params
    if body.kind == "new_vendor_rebate":
        try:
            days = int(params.get("days") or 0)
            pct = int(params.get("pct") or 0)
            cap = int(params.get("cap_toman") or 0)
        except (TypeError, ValueError) as exc:
            raise HTTPException(422, detail={"code": "invalid_campaign_params"}) from exc
        if body.active and (days < 1 or pct < 1 or pct > 100 or cap < 1):
            raise HTTPException(422, detail={"code": "campaign_values_required"})
        return {"days": max(0, days), "pct": min(100, max(0, pct)), "cap_toman": max(0, cap)}
    try:
        pct = int(params.get("min_discount_pct") or 0)
        categories = [int(value) for value in params.get("category_ids", [])]
    except (TypeError, ValueError) as exc:
        raise HTTPException(422, detail={"code": "invalid_campaign_params"}) from exc
    if body.active and (pct < 1 or pct > 100 or not categories):
        raise HTTPException(422, detail={"code": "campaign_values_required"})
    if any(value < 1 for value in categories):
        raise HTTPException(422, detail={"code": "invalid_campaign_categories"})
    return {"min_discount_pct": min(100, max(0, pct)), "category_ids": sorted(set(categories))}


def _campaign_window_valid(body: VendorCampaignIn) -> None:
    if body.starts_at and body.ends_at and _aware(body.ends_at) <= _aware(body.starts_at):
        raise HTTPException(422, detail={"code": "invalid_campaign_dates"})


@router.get("/admin/club/vendor-campaigns")
def admin_vendor_campaigns(_: dict = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.query(VendorCampaign).order_by(VendorCampaign.id.desc()).limit(500).all()
    return [_campaign_out(row) | {"enrollments": db.query(VendorCampaignEnrollment).filter_by(campaign_id=row.id).count()} for row in rows]


@router.post("/admin/club/vendor-campaigns")
def admin_create_vendor_campaign(body: VendorCampaignIn, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    _campaign_window_valid(body)
    params = _validate_campaign(body)
    row = VendorCampaign(kind=body.kind, params_json=json.dumps(params, ensure_ascii=False),
        starts_at=body.starts_at, ends_at=body.ends_at, active=body.active)
    db.add(row); db.commit(); db.refresh(row)
    return _campaign_out(row)


@router.patch("/admin/club/vendor-campaigns/{campaign_id}")
def admin_patch_vendor_campaign(campaign_id: int, body: VendorCampaignIn, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    row = db.get(VendorCampaign, campaign_id)
    if row is None:
        raise HTTPException(404, detail={"code": "vendor_campaign_not_found"})
    _campaign_window_valid(body)
    params = _validate_campaign(body)
    row.kind, row.params_json, row.starts_at, row.ends_at, row.active = body.kind, json.dumps(params, ensure_ascii=False), body.starts_at, body.ends_at, body.active
    db.commit(); db.refresh(row)
    return _campaign_out(row)


@router.get("/internal/club/vendors/{vendor_id}/campaigns", dependencies=[Depends(_internal)])
def vendor_campaigns(vendor_id: int, db: Session = Depends(get_db)):
    cfg = db.get(ClubSettings, 1)
    if not cfg or not cfg.vendor_program_enabled:
        return []
    now = datetime.now(timezone.utc)
    rows = (db.query(VendorCampaign).join(VendorCampaignEnrollment, VendorCampaignEnrollment.campaign_id == VendorCampaign.id)
        .filter(VendorCampaignEnrollment.vendor_id == vendor_id, VendorCampaignEnrollment.status == "active",
            VendorCampaign.active.is_(True)).all())
    return [_campaign_out(row) for row in rows if (not row.starts_at or _aware(row.starts_at) <= now)
            and (not row.ends_at or _aware(row.ends_at) > now)]


@router.post("/internal/club/vendors/{vendor_id}/campaigns/{campaign_id}/enroll", dependencies=[Depends(_internal)])
def vendor_campaign_enroll(vendor_id: int, campaign_id: int, db: Session = Depends(get_db)):
    cfg = db.get(ClubSettings, 1)
    if not cfg or not cfg.vendor_program_enabled:
        raise HTTPException(409, detail={"code": "vendor_program_disabled"})
    campaign = db.query(VendorCampaign).filter_by(id=campaign_id, active=True).first()
    if campaign is None:
        raise HTTPException(404, detail={"code": "vendor_campaign_not_found"})
    now = datetime.now(timezone.utc)
    if ((campaign.starts_at and _aware(campaign.starts_at) > now)
            or (campaign.ends_at and _aware(campaign.ends_at) <= now)):
        raise HTTPException(409, detail={"code": "vendor_campaign_not_open"})
    row = db.query(VendorCampaignEnrollment).filter_by(campaign_id=campaign_id, vendor_id=vendor_id).first()
    if row is None:
        row = VendorCampaignEnrollment(campaign_id=campaign_id, vendor_id=vendor_id, status="active")
        db.add(row)
    else:
        row.status = "active"
    db.commit()
    return {"campaign_id": campaign_id, "vendor_id": vendor_id, "status": row.status}


@router.get("/admin/club/featured")
def admin_featured_slots(_: dict = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.query(FeaturedSlot).order_by(FeaturedSlot.id.desc()).limit(1000).all()
    return [{"id": row.id, "vendor_id": row.vendor_id, "product_id": row.product_id, "offer_id": row.offer_id,
        "placement": row.placement, "category_id": row.category_id, "source": row.source,
        "starts_at": row.starts_at.isoformat() if row.starts_at else None,
        "ends_at": row.ends_at.isoformat() if row.ends_at else None, "status": row.status} for row in rows]


def _check_featured_capacity(db: Session, body: dict, exclude_id: int | None = None) -> None:
    if body.get("status") != "active" or body.get("source") == "admin":
        return
    vendor_id, source = int(body["vendor_id"]), str(body["source"])
    capacity = 0
    if source == "tier":
        status = db.get(VendorStatus, vendor_id)
        tier = db.get(VendorTier, status.tier_id) if status and status.tier_id else None
        capacity = max(0, int(tier.featured_slots or 0)) if tier and tier.active else 0
    elif source == "plan":
        now = datetime.now(timezone.utc)
        sub = db.query(VendorPlanSubscription).filter(VendorPlanSubscription.vendor_id == vendor_id,
            VendorPlanSubscription.status == "active", VendorPlanSubscription.starts_at <= now,
            VendorPlanSubscription.ends_at > now).order_by(VendorPlanSubscription.ends_at.desc()).first()
        if sub:
            perks = db.query(VendorPlanPerk).filter_by(level_id=sub.level_id, type="featured_slots").all()
            capacity = max((max(0, int((json.loads(perk.params_json or "{}").get("count")
                or json.loads(perk.params_json or "{}").get("slots") or 0))) for perk in perks), default=0)
    query = db.query(FeaturedSlot).filter(FeaturedSlot.vendor_id == vendor_id, FeaturedSlot.source == source,
        FeaturedSlot.status == "active")
    if exclude_id is not None:
        query = query.filter(FeaturedSlot.id != exclude_id)
    if query.count() >= capacity:
        raise HTTPException(422, detail={"code": "featured_slot_entitlement_exceeded", "capacity": capacity})


@router.post("/admin/club/featured")
def admin_create_featured_slot(body: FeaturedSlotIn, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    if (body.product_id is None) == (body.offer_id is None) or (body.placement == "category" and body.category_id is None):
        raise HTTPException(422, detail={"code": "featured_target_required"})
    if body.starts_at and body.ends_at and _aware(body.ends_at) <= _aware(body.starts_at):
        raise HTTPException(422, detail={"code": "invalid_featured_dates"})
    _check_featured_capacity(db, body.model_dump())
    row = FeaturedSlot(**body.model_dump())
    db.add(row); db.commit(); db.refresh(row)
    return {"id": row.id, "status": row.status}


@router.patch("/admin/club/featured/{slot_id}")
def admin_patch_featured_slot(slot_id: int, body: dict, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    row = db.get(FeaturedSlot, slot_id)
    if row is None:
        raise HTTPException(404, detail={"code": "featured_slot_not_found"})
    allowed = set(FeaturedSlotIn.model_fields)
    if set(body) - allowed:
        raise HTTPException(422, detail={"code": "invalid_fields"})
    data = {field: getattr(row, field) for field in allowed} | body
    if (data.get("product_id") is None) == (data.get("offer_id") is None) or (data.get("placement") == "category" and data.get("category_id") is None):
        raise HTTPException(422, detail={"code": "featured_target_required"})
    _check_featured_capacity(db, data, exclude_id=row.id)
    for key, value in body.items(): setattr(row, key, value)
    db.commit()
    return {"id": row.id, "status": row.status}


@router.get("/internal/club/featured-slots", dependencies=[Depends(_internal)])
def internal_featured_slots(db: Session = Depends(get_db)):
    cfg = db.get(ClubSettings, 1)
    if not cfg or not cfg.vendor_program_enabled:
        return []
    now = datetime.now(timezone.utc)
    rows = db.query(FeaturedSlot).filter(FeaturedSlot.status == "active").all()
    return [{"id": row.id, "vendor_id": row.vendor_id, "product_id": row.product_id, "offer_id": row.offer_id,
        "placement": row.placement, "category_id": row.category_id, "source": row.source,
        "starts_at": row.starts_at.isoformat() if row.starts_at else None,
        "ends_at": row.ends_at.isoformat() if row.ends_at else None, "status": row.status}
        for row in rows if (not row.starts_at or _aware(row.starts_at) <= now)
        and (not row.ends_at or _aware(row.ends_at) > now)]


@router.get("/admin/club/vendor-b2b-discounts")
def admin_vendor_b2b_discounts(vendor_id: int | None = None, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    query = db.query(VendorB2BTierDiscount)
    if vendor_id is not None:
        query = query.filter(VendorB2BTierDiscount.vendor_id == vendor_id)
    rows = query.order_by(VendorB2BTierDiscount.vendor_id, VendorB2BTierDiscount.b2b_tier_id).all()
    return [{"id": row.id, "vendor_id": row.vendor_id, "b2b_tier_id": row.b2b_tier_id,
        "extra_pct": row.extra_pct, "starts_at": row.starts_at.isoformat() if row.starts_at else None,
        "ends_at": row.ends_at.isoformat() if row.ends_at else None, "active": row.active} for row in rows]


@router.put("/admin/club/vendor-b2b-discounts/{vendor_id}/{tier_id}")
def admin_save_vendor_b2b_discount(vendor_id: int, tier_id: int, body: B2BDiscountIn, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    if tier_id != body.b2b_tier_id or (body.starts_at and body.ends_at and _aware(body.ends_at) <= _aware(body.starts_at)):
        raise HTTPException(422, detail={"code": "invalid_b2b_discount"})
    row = db.query(VendorB2BTierDiscount).filter_by(vendor_id=vendor_id, b2b_tier_id=tier_id).first()
    if row is None:
        row = VendorB2BTierDiscount(vendor_id=vendor_id, b2b_tier_id=tier_id)
    for key, value in body.model_dump().items():
        setattr(row, key, value)
    db.add(row); db.commit(); db.refresh(row)
    return {"id": row.id, "vendor_id": row.vendor_id, "b2b_tier_id": row.b2b_tier_id,
            "extra_pct": row.extra_pct, "active": row.active}


@router.post("/internal/club/wholesale-vendor-discounts", dependencies=[Depends(_internal)])
def wholesale_vendor_discounts(body: dict, db: Session = Depends(get_db)):
    try:
        tier_id = int(body.get("tier_id") or 0)
        vendor_ids = sorted({int(item) for item in (body.get("vendor_ids") or []) if int(item) > 0})
    except (TypeError, ValueError):
        raise HTTPException(422, detail={"code": "invalid_vendor_ids"})
    if tier_id <= 0 or len(vendor_ids) > 5000:
        return {"discounts_pct": {}}
    cfg = db.get(ClubSettings, 1)
    if not cfg or not cfg.vendor_program_enabled:
        return {"discounts_pct": {}}
    now = datetime.now(timezone.utc)
    rows = db.query(VendorB2BTierDiscount).filter(VendorB2BTierDiscount.vendor_id.in_(vendor_ids),
        VendorB2BTierDiscount.b2b_tier_id == tier_id, VendorB2BTierDiscount.active.is_(True)).all() if vendor_ids else []
    discounts = {row.vendor_id: int(row.extra_pct) for row in rows
        if (not row.starts_at or _aware(row.starts_at) <= now) and (not row.ends_at or _aware(row.ends_at) > now)}
    programs = db.query(VendorMemberProgram).filter(VendorMemberProgram.vendor_id.in_(vendor_ids),
        VendorMemberProgram.joined_at.is_not(None), VendorMemberProgram.left_at.is_(None)).all() if vendor_ids else []
    for row in programs:
        discounts[row.vendor_id] = min(100, discounts.get(row.vendor_id, 0) + max(0, int(row.wholesale_extra_pct or 0)))
    return {"discounts_pct": discounts}


@router.get("/admin/club/vendor-affiliate-bonus")
def admin_vendor_affiliate_bonus(vendor_id: int | None = None, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    query = db.query(VendorAffiliateBonus)
    if vendor_id is not None:
        query = query.filter(VendorAffiliateBonus.vendor_id == vendor_id)
    rows = query.order_by(VendorAffiliateBonus.vendor_id, VendorAffiliateBonus.id).limit(1000).all()
    return [{"id": row.id, "vendor_id": row.vendor_id, "scope": row.scope, "scope_id": row.scope_id,
        "extra_bp": row.extra_bp, "starts_at": row.starts_at.isoformat() if row.starts_at else None,
        "ends_at": row.ends_at.isoformat() if row.ends_at else None, "active": row.active} for row in rows]


@router.post("/admin/club/vendors/{vendor_id}/affiliate-bonus")
def admin_create_vendor_affiliate_bonus(vendor_id: int, body: VendorAffiliateBonusIn,
    _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    _validate_vendor_affiliate_bonus(body)
    row = VendorAffiliateBonus(vendor_id=vendor_id)
    for key, value in body.model_dump().items():
        setattr(row, key, value)
    db.add(row); db.commit(); db.refresh(row)
    return {"id": row.id, "vendor_id": row.vendor_id, "scope": row.scope, "scope_id": row.scope_id,
        "extra_bp": row.extra_bp, "active": row.active}


@router.patch("/admin/club/vendors/{vendor_id}/affiliate-bonus/{bonus_id}")
def admin_patch_vendor_affiliate_bonus(vendor_id: int, bonus_id: int, body: VendorAffiliateBonusIn,
    _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    _validate_vendor_affiliate_bonus(body)
    row = db.query(VendorAffiliateBonus).filter_by(id=bonus_id, vendor_id=vendor_id).first()
    if row is None:
        raise HTTPException(404, detail={"code": "vendor_affiliate_bonus_not_found"})
    for key, value in body.model_dump().items():
        setattr(row, key, value)
    db.commit(); db.refresh(row)
    return {"id": row.id, "vendor_id": row.vendor_id, "scope": row.scope, "scope_id": row.scope_id,
        "extra_bp": row.extra_bp, "active": row.active}


@router.put("/internal/club/vendors/{vendor_id}/affiliate-bonus", dependencies=[Depends(_internal)])
def internal_save_vendor_affiliate_bonus(vendor_id: int, body: VendorAffiliateBonusIn, db: Session = Depends(get_db)):
    _validate_vendor_affiliate_bonus(body)
    row = db.query(VendorAffiliateBonus).filter_by(vendor_id=vendor_id, scope=body.scope, scope_id=body.scope_id).first()
    if row is None:
        row = VendorAffiliateBonus(vendor_id=vendor_id, scope=body.scope, scope_id=body.scope_id)
    for key, value in body.model_dump().items():
        setattr(row, key, value)
    db.add(row); db.commit(); db.refresh(row)
    return {"id": row.id, "vendor_id": row.vendor_id, "scope": row.scope, "scope_id": row.scope_id,
        "extra_bp": row.extra_bp, "active": row.active}
