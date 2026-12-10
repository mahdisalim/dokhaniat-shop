"""Vendor membership and paid-plan endpoints for vendor service and payments."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Body, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.jalali import TEHRAN, add_jalali_months, to_jalali
from app.admin import require_admin
from app.points import core
from app.points.models import ClubSettings, VendorMemberProgram, VendorPlanLevel, VendorPlanPerk, VendorPlanPrice, VendorPlanPurchase, VendorPlanSubscription
from app.subscriptions import _internal

router = APIRouter()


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
    return {"enabled": bool(cfg and cfg.vendor_program_enabled)}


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
    existing = db.query(VendorPlanPurchase).filter_by(vendor_id=vendor_id, idempotency_key=body.idempotency_key).first()
    if existing:
        return {"purchase_id": existing.id, "amount": existing.final_price_toman, "status": existing.status}
    price = db.get(VendorPlanPrice, body.vendor_plan_price_id)
    if not price or not price.active:
        raise HTTPException(404, detail={"code": "vendor_plan_price_unavailable"})
    level = db.get(VendorPlanLevel, price.level_id)
    if not level or not level.is_active:
        raise HTTPException(409, detail={"code": "vendor_plan_unavailable"})
    now = datetime.now(timezone.utc)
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
            "amount_toman": row.final_price_toman, "expires_at": expires_at.isoformat()}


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
    perks = [{"type": p.type, "params": json.loads(p.params_json or "{}")}
             for p in db.query(VendorPlanPerk).filter_by(level_id=level.id).order_by(VendorPlanPerk.sort_order)] if level else []
    return {"vendor_id": vendor_id, "subscription": ({"id": sub.id, "level_id": level.id,
            "title_fa": level.title_fa, "starts_at": sub.starts_at.isoformat(), "ends_at": sub.ends_at.isoformat(),
            "perks": perks} if sub and level else None)}


class MemberProgramIn(BaseModel):
    member_prices_enabled: bool = False
    member_free_shipping: bool = False
    wholesale_extra_pct: int = Field(0, ge=0, le=100)
    accept_terms: bool


@router.put("/internal/club/vendors/{vendor_id}/member-program", dependencies=[Depends(_internal)])
def member_program(vendor_id: int, body: MemberProgramIn, db: Session = Depends(get_db)):
    cfg = db.get(ClubSettings, 1)
    if not cfg or not cfg.vendor_program_enabled:
        raise HTTPException(409, detail={"code": "vendor_program_disabled"})
    row = db.get(VendorMemberProgram, vendor_id) or VendorMemberProgram(vendor_id=vendor_id)
    if not body.accept_terms:
        row.left_at = datetime.now(timezone.utc)
        row.member_prices_enabled = row.member_free_shipping = False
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
