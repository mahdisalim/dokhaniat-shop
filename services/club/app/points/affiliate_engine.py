"""Idempotent affiliate commission projection from the existing private order feed."""
from __future__ import annotations
from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import Session
from app.points.engine import eligible_base
from app.points.models import AffiliateAttribution, AffiliateCategoryRate, AffiliateCommission, AffiliateLevel, AffiliateLink, AffiliatePartner, ClubSettings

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
    else:
        row.base_toman, row.amount_toman = base, base * int(row.rate_percent) // 100
    status = vendor_order.get("status") or order.get("status")
    if status in {"cancelled", "canceled", "refunded"} or any(r.get("status") in RETURNED and int(r.get("vendor_order_id") or 0) == vo_id for r in order.get("returns", [])):
        row.status = "reversed"
        return True
    delivered = _date(vendor_order.get("delivered_at"))
    if status in DELIVERED and delivered and delivered + timedelta(days=max(0, int(cfg.return_window_days or 0))) <= datetime.now(timezone.utc):
        row.status, row.finalized_at = "approved", row.finalized_at or datetime.now(timezone.utc)
    elif status in DELIVERED and delivered and row.status == "pending":
        row.finalized_at = delivered + timedelta(days=max(0, int(cfg.return_window_days or 0)))
    return True


def finalize_due(db: Session, cfg: ClubSettings) -> int:
    now = datetime.now(timezone.utc)
    return db.query(AffiliateCommission).filter_by(status="pending").filter(
        AffiliateCommission.finalized_at.is_not(None), AffiliateCommission.finalized_at <= now).update(
            {"status": "approved"}, synchronize_session=False)
