"""Phase 3a: unpaid cart orders expire after UNPAID_ORDER_TTL_MINUTES (dev default 60).

Stock is only reserved when the payment is verified (mark-paid), so an unpaid order holds no stock:
expiring it cancels the order and its open sub-orders (the vendor projection is updated through the
outbox). A payment that arrives after expiry is refused by mark-paid and recorded by the payments
service for a refund.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.config import settings
from app.models import Order, OrderStatusHistory

log = logging.getLogger("orders.expiry")
NOTE = "لغو خودکار: مهلت پرداخت تمام شد"


def expire_unpaid(db: Session, now: datetime | None = None, limit: int = 100) -> int:
    if int(settings.unpaid_order_ttl_minutes) <= 0:
        return 0
    from app.vendor_orders import VendorStatusIn, change_status
    now = now or datetime.now(timezone.utc)
    rows = (db.query(Order).filter(Order.paid_at.is_(None), Order.status.in_(("pending", "pending_payment")),
                                   Order.payment_expires_at.isnot(None), Order.payment_expires_at < now)
            .order_by(Order.id).limit(limit).all())
    for o in rows:
        prev = o.status
        o.status = "cancelled"
        db.add(OrderStatusHistory(order_id=o.id, from_status=prev, to_status="cancelled", note=NOTE, actor_name="سیستم"))
        for vo in list(o.vendor_orders or []):
            if (vo.status or "new") in ("new", "pending"):
                try:
                    change_status(db, vo, VendorStatusIn(vendor_id=vo.vendor_id, status="cancelled", note=NOTE, actor="سیستم", cancel_fault="system"), actor_kind="ops")
                except Exception:  # a mode that refuses ops cancel keeps its state; the parent is cancelled anyway
                    log.warning("expiry: sub-order %s not cancelled", vo.id)
    if rows:
        db.commit()
    return len(rows)
