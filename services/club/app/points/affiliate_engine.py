"""Idempotent affiliate commission projection from the existing private order feed."""
from __future__ import annotations
from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import Session
from app.points.engine import eligible_base
from app.points.models import (AffiliateAttribution, AffiliateCategoryRate, AffiliateCommission,
    AffiliateCommissionAdjustment, AffiliateLevel, AffiliateLink, AffiliatePartner, AffiliatePayout,
    AffiliatePayoutItem, ClubBatch, ClubLedger, ClubSettings)

DELIVERED = {"delivered", "completed"}
RETURNED = {"approved", "return_in_transit", "received", "refund_pending", "refunded"}


def _date(value: str | None):
    if not value: return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except (ValueError, TypeError): return None


def process_order(db: Session, order: dict, vendor_order: dict, cfg: ClubSettings) -> bool:
    code = str(order.get("affiliate_code") or "").strip().upper()
    if not code: return False
    link = db.query(AffiliateLink).filter_by(code=code, active=True).first()
    if not link: return False
    partner = db.get(AffiliatePartner, link.partner_id)
    if not partner or partner.status != "active" or int(partner.user_id) == int(order.get("user_id") or 0): return False
    vo_id = int(vendor_order["id"])
    row = db.query(AffiliateCommission).filter_by(vendor_order_id=vo_id).first()
    base = eligible_base(order, vendor_order)
    category_ids = {int(i["category_id"]) for i in vendor_order.get("items", []) if i.get("category_id") is not None}
    rates = db.query(AffiliateCategoryRate).filter(AffiliateCategoryRate.active.is_(True)).all()
    rate = max((int(r.rate_percent) for r in rates if r.category_id in category_ids), default=0)
    if rate == 0:
        general = next((r for r in rates if r.category_id is None), None)
        rate = int(general.rate_percent) if general else 0
    if row is None:
        row = AffiliateCommission(partner_id=partner.id, order_id=int(order["order_id"]), vendor_order_id=vo_id,
            base_toman=base, rate_percent=rate, amount_toman=base * rate // 100,
            payout_mode=partner.payout_mode, status="pending")
        db.add(row); db.flush()
    elif row.status in {"pending", "approved", "payout_rejected"}:
        row.base_toman, row.amount_toman = base, base * int(row.rate_percent) // 100
    status = vendor_order.get("status") or order.get("status")
    returned = status in {"cancelled", "canceled", "refunded"} or any(
        r.get("status") in RETURNED and int(r.get("vendor_order_id") or 0) == vo_id
        for r in order.get("returns", []))
    if returned:
        if row.status in {"paid", "payout_requested"}:
            _record_paid_reversal(db, row)
        elif row.status in {"pending", "approved", "payout_rejected"}:
            row.status = "reversed"
        return True
    delivered = _date(vendor_order.get("delivered_at"))
    if row.status == "pending" and status in DELIVERED and delivered and delivered + timedelta(days=max(0, int(cfg.return_window_days or 0))) <= datetime.now(timezone.utc):
        row.status, row.finalized_at = "approved", row.finalized_at or datetime.now(timezone.utc)
    elif status in DELIVERED and delivered and row.status == "pending":
        row.finalized_at = delivered + timedelta(days=max(0, int(cfg.return_window_days or 0)))
    return True


def _record_paid_reversal(db: Session, commission: AffiliateCommission) -> None:
    """Keep paid/requested commissions immutable and put a negative adjustment in admin review."""
    existing = db.query(AffiliateCommissionAdjustment).filter_by(commission_id=commission.id).first()
    if existing:
        return
    adjustment = AffiliateCommissionAdjustment(
        commission_id=commission.id,
        amount_toman=-abs(int(commission.amount_toman or 0)),
        reason="return_after_payout",
        status="needs_review",
    )
    db.add(adjustment)
    db.flush()

    payout_item = db.query(AffiliatePayoutItem).filter_by(commission_id=commission.id).first()
    payout = db.get(AffiliatePayout, payout_item.payout_id) if payout_item else None
    if payout and commission.status == "payout_requested" and payout.status in {"requested", "approved"}:
        payout.status = "review_required"

    # Points payouts use the same wallet ledger/batch invariant as all other credits.
    # Older/manual cash payouts stay in the review queue; no bank transfer is reversed here.
    if payout and payout.mode == "points" and payout.status == "approved":
        source = db.query(ClubLedger).filter_by(
            kind="affiliate", ref_type="affiliate_payout", ref_id=payout.id).first()
        batch = db.get(ClubBatch, source.batch_id) if source and source.batch_id else None
        if batch:
            from app.points import core
            cfg = db.get(ClubSettings, 1)
            points_per_toman = int(cfg.affiliate_points_per_toman or 0) if cfg else 0
            core.reverse_batch(
                db,
                batch.user_id,
                batch,
                abs(int(commission.amount_toman or 0)) * points_per_toman,
                kind="affiliate_reversal",
                ref_type="affiliate_reversal",
                ref_id=commission.id,
                note="Affiliate commission reversed after return",
            )


def finalize_due(db: Session, cfg: ClubSettings) -> int:
    now = datetime.now(timezone.utc)
    return db.query(AffiliateCommission).filter_by(status="pending").filter(
        AffiliateCommission.finalized_at.is_not(None), AffiliateCommission.finalized_at <= now).update(
            {"status": "approved"}, synchronize_session=False)
