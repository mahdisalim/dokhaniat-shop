"""Idempotent affiliate commission projection from the existing private order feed."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import settings
from app.jalali import TEHRAN, to_gregorian, to_jalali
from app.points.models import (
    AffiliateCategoryRate,
    AffiliateCommission,
    AffiliateCommissionAdjustment,
    AffiliateLevel,
    AffiliateLink,
    AffiliatePartner,
    AffiliatePayout,
    AffiliatePayoutItem,
    AffiliateTargetedInvite,
    ClubBatch,
    ClubLedger,
    ClubSettings,
    VendorAffiliateBonus,
)

DELIVERED = {"delivered", "completed"}
RETURNED = {"approved", "return_in_transit", "received", "refund_pending", "refunded"}


def _date(value: str | None):
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        return None


def _rate_bp(row) -> int:
    if not row:
        return 0
    basis_points = int(getattr(row, "rate_bp", 0) or 0)
    return max(0, basis_points if basis_points else int(getattr(row, "rate_percent", 0) or 0) * 100)


def _order_items(order: dict, vendor_order: dict) -> list[tuple[int, dict]]:
    """Return each line once, including other sellers' lines for fair order-discount allocation."""
    current_id = int(vendor_order["id"])
    groups = list(order.get("vendor_orders") or [])
    if not any(int(group.get("id") or 0) == current_id for group in groups):
        groups.append(vendor_order)
    result: list[tuple[int, dict]] = []
    seen: set[tuple[int, int]] = set()
    for group in groups:
        group_id = int(group.get("id") or current_id)
        for index, item in enumerate(group.get("items") or []):
            item_id = int(item.get("id") or -(index + 1))
            key = (group_id, item_id)
            if key not in seen:
                seen.add(key)
                result.append((group_id, item))
    return result


def _eligible_lines(order: dict, vendor_order: dict) -> list[tuple[dict, int]]:
    all_items = _order_items(order, vendor_order)
    gross = [max(0, int(item.get("unit_price_toman") or 0)) * max(0, int(item.get("qty") or 0))
             for _, item in all_items]
    gross_total = sum(gross)
    discount = min(gross_total, max(0, int(order.get("discount_toman") or 0)))
    shares = [0 for _ in all_items]
    if gross_total and discount:
        fractions = []
        for index, amount in enumerate(gross):
            shares[index], remainder = divmod(discount * amount, gross_total)
            item_id = int(all_items[index][1].get("id") or index)
            fractions.append((-remainder, item_id, index))
        leftover = discount - sum(shares)
        for _, _, index in sorted(fractions)[:leftover]:
            shares[index] += 1

    returned_qty: dict[int, int] = {}
    for ret in order.get("returns") or []:
        if int(ret.get("vendor_order_id") or 0) != int(vendor_order["id"]):
            continue
        if ret.get("status") not in RETURNED:
            continue
        for line in ret.get("items") or []:
            item_id = int(line.get("order_item_id") or 0)
            returned_qty[item_id] = returned_qty.get(item_id, 0) + max(0, int(line.get("qty") or 0))

    result = []
    canceled = str(vendor_order.get("status") or "").lower() in {"cancelled", "canceled", "refunded"}
    vendor_id = int(vendor_order["id"])
    for index, (group_id, item) in enumerate(all_items):
        if group_id != vendor_id:
            continue
        qty = max(0, int(item.get("qty") or 0))
        amount = max(0, gross[index] - shares[index])
        item_id = int(item.get("id") or -(index + 1))
        returned = min(qty, returned_qty.get(item_id, 0))
        if canceled or qty <= 0:
            amount = 0
        elif returned:
            amount -= amount * returned // qty
        result.append((item, max(0, amount)))
    return result


def _invite_for(db: Session, partner_id: int, vendor_id: int, item: dict, paid_at: datetime | None):
    if paid_at is None:
        return None
    rows = db.query(AffiliateTargetedInvite).filter_by(
        partner_id=partner_id, vendor_id=vendor_id, status="accepted"
    ).all()
    category_id = item.get("category_id")
    product_id = item.get("product_id")
    now = paid_at if paid_at.tzinfo else paid_at.replace(tzinfo=timezone.utc)
    matches = []
    priority = {"all": 0, "category": 1, "product": 2}
    for invite in rows:
        start = invite.starts_at
        end = invite.ends_at
        if start and (start if start.tzinfo else start.replace(tzinfo=timezone.utc)) > now:
            continue
        if end and (end if end.tzinfo else end.replace(tzinfo=timezone.utc)) < now:
            continue
        if invite.scope == "product" and int(invite.scope_id or 0) == int(product_id or 0):
            matches.append(invite)
        elif invite.scope == "category" and int(invite.scope_id or 0) == int(category_id or 0):
            matches.append(invite)
        elif invite.scope == "all":
            matches.append(invite)
    return max(matches, key=lambda row: (priority.get(row.scope, -1), int(row.id))) if matches else None


def _vendor_bonus(db: Session, vendor_id: int, item: dict, paid_at: datetime | None) -> int:
    if not settings.payments_service_url or not paid_at:
        return 0
    when = paid_at if paid_at.tzinfo else paid_at.replace(tzinfo=timezone.utc)
    rows = db.query(VendorAffiliateBonus).filter_by(vendor_id=vendor_id, active=True).all()
    priority = {"all": 0, "category": 1, "product": 2}
    matches = []
    for row in rows:
        if row.starts_at and (row.starts_at if row.starts_at.tzinfo else row.starts_at.replace(tzinfo=timezone.utc)) > when:
            continue
        if row.ends_at and (row.ends_at if row.ends_at.tzinfo else row.ends_at.replace(tzinfo=timezone.utc)) < when:
            continue
        if row.scope == "product" and int(row.scope_id or 0) == int(item.get("product_id") or 0):
            matches.append(row)
        elif row.scope == "category" and int(row.scope_id or 0) == int(item.get("category_id") or 0):
            matches.append(row)
        elif row.scope == "all":
            matches.append(row)
    selected = max(matches, key=lambda row: (priority.get(row.scope, -1), int(row.id))) if matches else None
    return max(0, int(selected.extra_bp or 0)) if selected else 0


def _commission_totals(db: Session, order: dict, vendor_order: dict, partner: AffiliatePartner,
                       link: AffiliateLink, cfg: ClubSettings):
    vendor_id = int(vendor_order.get("vendor_id") or 0)
    paid_at = _date(order.get("paid_at"))
    rates = {row.category_id: row for row in db.query(AffiliateCategoryRate).filter_by(active=True).all()}
    level = db.get(AffiliateLevel, partner.level_id) if partner.level_id else None
    configured_level_bp = (int(level.bonus_bp or 0) or int(level.bonus_percent or 0) * 100) if level and level.active else 0
    category_total = direct_total = vendor_total = base_total = 0
    detail = []
    for item, base in _eligible_lines(order, vendor_order):
        if base <= 0:
            continue
        category_id = int(item["category_id"]) if item.get("category_id") is not None else None
        rate = rates.get(category_id) or rates.get(None)
        generic_bp = _rate_bp(rate)
        targeted = _invite_for(db, partner.id, vendor_id, item, paid_at)
        # A targeted invitation is an extra vendor-funded commission. The
        # ordinary category/level/direct platform share remains unchanged.
        category_bp = generic_bp
        targeted_bp = max(0, int(targeted.rate_bp or 0)) if targeted else 0
        direct_bp = max(0, int(cfg.affiliate_direct_bonus_bp or 0)) if link.product_id and int(link.product_id) == int(item.get("product_id") or 0) else 0
        category_bp = min(10000, category_bp)
        line_level_bp = min(max(0, 10000 - category_bp), configured_level_bp)
        direct_bp = min(max(0, 10000 - category_bp - line_level_bp), direct_bp)
        platform_bp = category_bp + line_level_bp + direct_bp
        vendor_bp = _vendor_bonus(db, vendor_id, item, paid_at) + targeted_bp
        vendor_bp = min(10000 - platform_bp, vendor_bp)
        category_amount = base * category_bp // 10000
        level_amount = base * line_level_bp // 10000
        direct_amount = base * direct_bp // 10000
        vendor_amount = base * vendor_bp // 10000
        platform_amount = category_amount + level_amount + direct_amount
        base_total += base
        category_total += platform_amount
        direct_total += direct_amount
        vendor_total += vendor_amount
        detail.append({"product_id": int(item.get("product_id") or 0), "category_id": category_id,
            "base_toman": base, "category_rate_bp": category_bp, "level_rate_bp": line_level_bp,
            "direct_rate_bp": direct_bp, "targeted_vendor_rate_bp": targeted_bp,
            "vendor_rate_bp": vendor_bp,
            "platform_toman": platform_amount, "vendor_toman": vendor_amount})
    return {"base": base_total, "platform": category_total, "vendor": vendor_total,
            "amount": category_total + vendor_total, "detail": detail}


def _set_vendor_fee_target(row: AffiliateCommission, target: int) -> None:
    row.vendor_fee_target_toman = max(0, int(target or 0))
    remaining_posted = max(0, int(row.vendor_fee_posted_toman or 0) - int(row.vendor_fee_reversed_toman or 0))
    if remaining_posted > row.vendor_fee_target_toman:
        row.vendor_fee_status = "reversal_pending"
    elif remaining_posted == row.vendor_fee_target_toman and remaining_posted > 0:
        row.vendor_fee_status = "posted"
    elif row.vendor_fee_target_toman > 0:
        row.vendor_fee_status = "pending"
    elif remaining_posted == 0 and int(row.vendor_fee_posted_toman or 0) > 0:
        row.vendor_fee_status = "reversed"
    else:
        row.vendor_fee_status = "none"


def process_order(db: Session, order: dict, vendor_order: dict, cfg: ClubSettings) -> bool:
    code = str(order.get("affiliate_code") or "").strip().upper()
    if not code:
        return False
    link = db.query(AffiliateLink).filter_by(code=code, active=True).first()
    if not link:
        return False
    partner = db.get(AffiliatePartner, link.partner_id)
    order_realm = str(order.get("user_realm") or "customer")
    if not partner or partner.status != "active" or (
        partner.user_realm == order_realm and int(partner.user_id) == int(order.get("user_id") or 0)
    ):
        return False

    vo_id = int(vendor_order["id"])
    vendor_id = int(vendor_order.get("vendor_id") or 0)
    if link.vendor_id is not None and int(link.vendor_id) != vendor_id:
        return False
    totals = _commission_totals(db, order, vendor_order, partner, link, cfg)
    rate_bp = totals["amount"] * 10000 // totals["base"] if totals["base"] else 0
    row = db.query(AffiliateCommission).filter_by(vendor_order_id=vo_id).first()
    if row is None:
        row = AffiliateCommission(partner_id=partner.id, order_id=int(order["order_id"]), vendor_order_id=vo_id,
            base_toman=totals["base"], rate_percent=rate_bp // 100, rate_bp=rate_bp,
            amount_toman=totals["amount"], platform_amount_toman=totals["platform"],
            vendor_amount_toman=totals["vendor"], vendor_id=vendor_id,
            vendor_fee_target_toman=totals["vendor"],
            channel="wholesale" if vendor_order.get("channel") == "wholesale" else "retail",
            breakdown_json=json.dumps(totals["detail"], separators=(",", ":")),
            vendor_fee_status="pending" if totals["vendor"] else "none",
            delivered_at=_date(vendor_order.get("delivered_at")),
            payout_mode=partner.payout_mode, status="pending")
        db.add(row)
        db.flush()

    status = vendor_order.get("status") or order.get("status")
    returned = status in {"cancelled", "canceled", "refunded"} or any(
        r.get("status") in RETURNED and int(r.get("vendor_order_id") or 0) == vo_id
        for r in order.get("returns", []))
    if returned:
        if row.status in {"paid", "payout_requested"}:
            _record_paid_reversal(db, row, totals["amount"], totals["vendor"])
        elif row.status in {"pending", "approved", "payout_rejected"}:
            row.base_toman = totals["base"]
            row.amount_toman = totals["amount"]
            row.platform_amount_toman = totals["platform"]
            row.vendor_amount_toman = totals["vendor"]
            row.rate_bp = rate_bp
            row.rate_percent = rate_bp // 100
            row.breakdown_json = json.dumps(totals["detail"], separators=(",", ":"))
            _set_vendor_fee_target(row, totals["vendor"])
            delivered = _date(vendor_order.get("delivered_at"))
            if totals["base"] == 0:
                row.status = "reversed"
            elif delivered and status in DELIVERED:
                row.finalized_at = delivered + timedelta(days=max(0, int(cfg.return_window_days or 0)))
                row.status = "approved" if row.finalized_at <= datetime.now(timezone.utc) else "pending"
            else:
                row.status = "pending"
        return True

    if row.status not in {"pending", "approved", "payout_rejected"}:
        return True
    row.base_toman = totals["base"]
    row.amount_toman = totals["amount"]
    row.platform_amount_toman = totals["platform"]
    row.vendor_amount_toman = totals["vendor"]
    row.vendor_id = vendor_id
    row.channel = "wholesale" if vendor_order.get("channel") == "wholesale" else "retail"
    row.rate_bp = rate_bp
    row.rate_percent = rate_bp // 100
    row.breakdown_json = json.dumps(totals["detail"], separators=(",", ":"))
    _set_vendor_fee_target(row, totals["vendor"])
    row.delivered_at = _date(vendor_order.get("delivered_at")) or row.delivered_at
    delivered = _date(vendor_order.get("delivered_at"))
    if row.status == "pending" and status in DELIVERED and delivered and delivered + timedelta(days=max(0, int(cfg.return_window_days or 0))) <= datetime.now(timezone.utc):
        row.status, row.finalized_at = "approved", row.finalized_at or datetime.now(timezone.utc)
    elif status in DELIVERED and delivered and row.status == "pending":
        row.finalized_at = delivered + timedelta(days=max(0, int(cfg.return_window_days or 0)))
    return True


def _record_paid_reversal(db: Session, commission: AffiliateCommission, current_amount: int,
                          current_vendor_amount: int) -> None:
    """Keep paid commissions immutable and put only the returned balance in admin review."""
    _set_vendor_fee_target(commission, current_vendor_amount)
    delta = max(0, int(current_amount or 0)) - max(0, int(commission.amount_toman or 0))
    if delta >= 0:
        return
    adjustment = db.query(AffiliateCommissionAdjustment).filter_by(commission_id=commission.id).first()
    if adjustment is None:
        adjustment = AffiliateCommissionAdjustment(commission_id=commission.id)
        db.add(adjustment)
    adjustment.amount_toman = delta
    adjustment.reason = "return_after_payout"
    adjustment.status = "needs_review"
    adjustment.resolved_at = None
    db.flush()

    payout_item = db.query(AffiliatePayoutItem).filter_by(commission_id=commission.id).first()
    payout = db.get(AffiliatePayout, payout_item.payout_id) if payout_item else None
    if payout and commission.status == "payout_requested" and payout.status in {"requested", "approved", "exported"}:
        payout.status = "review_required"

    if payout and payout.mode == "points" and payout.status == "approved":
        source = db.query(ClubLedger).filter_by(
            kind="affiliate", ref_type="affiliate_payout", ref_id=payout.id).first()
        batch = db.get(ClubBatch, source.batch_id) if source and source.batch_id else None
        cfg = db.get(ClubSettings, 1)
        points_per_toman = int(cfg.affiliate_points_per_toman or 0) if cfg else 0
        if batch and points_per_toman > 0:
            from app.points import core
            core.reverse_batch(
                db,
                batch.user_id,
                batch,
                abs(delta) * points_per_toman,
                kind="affiliate_reversal",
                ref_type="affiliate_reversal",
                ref_id=commission.id,
                note="Affiliate commission reversed after return",
                user_realm=batch.user_realm,
            )
    db.flush()


def finalize_due(db: Session, cfg: ClubSettings) -> int:
    now = datetime.now(timezone.utc)
    return db.query(AffiliateCommission).filter_by(status="pending").filter(
        AffiliateCommission.finalized_at.is_not(None), AffiliateCommission.finalized_at <= now).update(
            {"status": "approved"}, synchronize_session=False)


def evaluate_monthly_levels(db: Session, cfg: ClubSettings, now: datetime | None = None) -> int:
    """Apply levels from confirmed prior-Jalali-month orders, effective for this month."""
    if not cfg.affiliate_enabled:
        return 0
    local_now = (now or datetime.now(timezone.utc)).astimezone(TEHRAN)
    year, month, _ = to_jalali(local_now.year, local_now.month, local_now.day)
    this_start = datetime(*to_gregorian(year, month, 1), tzinfo=TEHRAN)
    prev_year, prev_month = (year - 1, 12) if month == 1 else (year, month - 1)
    prev_start = datetime(*to_gregorian(prev_year, prev_month, 1), tzinfo=TEHRAN)
    start_utc, end_utc = prev_start.astimezone(timezone.utc), this_start.astimezone(timezone.utc)
    period = f"{year:04d}-{month:02d}"
    counts = dict(db.query(AffiliateCommission.partner_id, func.count(AffiliateCommission.id))
        .filter(AffiliateCommission.delivered_at >= start_utc,
                AffiliateCommission.delivered_at < end_utc,
                AffiliateCommission.status.in_(["approved", "paid", "payout_requested"]))
        .group_by(AffiliateCommission.partner_id).all())
    levels = db.query(AffiliateLevel).filter_by(active=True).order_by(AffiliateLevel.min_orders, AffiliateLevel.id).all()
    updated = 0
    for partner in db.query(AffiliatePartner).filter_by(status="active").all():
        count = int(counts.get(partner.id, 0))
        eligible = [level for level in levels if int(level.min_orders or 0) <= count]
        selected = max(eligible, key=lambda level: (int(level.min_orders or 0), int(level.id))) if eligible else None
        next_id = selected.id if selected else None
        if partner.level_id != next_id or partner.level_period_key != period:
            partner.level_id, partner.level_period_key = next_id, period
            updated += 1
    return updated
