"""Phase 3b: settlement feed for the seller ledger (payments service).

Every change that can move money after payment (order paid, sub-order status / delivery, return
refund) stamps ``orders.settlement_touched_at`` (SQLAlchemy before_flush hook, so no call site can
forget it). The payments service polls ``GET /internal/settlement-feed?after=<iso>`` and rebuilds
the ledger of each touched order idempotently. Only paid orders are exposed.
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import and_, event, or_
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.models import Order, OrderItem, ReturnRequest, VendorOrder

router = APIRouter()
VENDOR_DELIVERS = ("vendor_direct", "vendor_shipping", "in_person_pickup")


def _now() -> datetime:
    return datetime.now(timezone.utc)


@event.listens_for(Session, "before_flush")
def _touch(session: Session, flush_context, instances) -> None:  # pragma: no cover - exercised via API tests
    order_ids: set[int] = set()
    orders: list[Order] = []
    for obj in list(session.new) + list(session.dirty):
        if isinstance(obj, Order):
            if obj.paid_at is not None:
                orders.append(obj)
        elif isinstance(obj, (VendorOrder, ReturnRequest)) and getattr(obj, "order_id", None):
            order_ids.add(int(obj.order_id))
    now = _now()
    for o in orders:
        if session.is_modified(o, include_collections=False) or o in session.new:
            o.settlement_touched_at = now
            if o.id:
                order_ids.discard(int(o.id))
    for oid in order_ids:
        o = session.get(Order, oid)
        if o is not None and o.paid_at is not None:
            o.settlement_touched_at = now


def _iso(d: datetime | None) -> str | None:
    if d is None:
        return None
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).isoformat()


def order_feed(db: Session, o: Order) -> dict:
    items = db.query(OrderItem).filter(OrderItem.order_id == o.id).all()
    by_vo: dict[int, list[OrderItem]] = {}
    for it in items:
        by_vo.setdefault(int(it.vendor_order_id or 0), []).append(it)
    vos = []
    for vo in db.query(VendorOrder).filter(VendorOrder.order_id == o.id).order_by(VendorOrder.id):
        lines = by_vo.get(vo.id, [])
        vos.append({
            "id": vo.id, "channel": vo.channel, "vendor_id": int(vo.vendor_id), "vendor_name_fa": vo.vendor_name_fa or "", "status": vo.status,
            "fulfillment_mode": vo.fulfillment_mode, "own": int(vo.vendor_id) == int(settings.platform_vendor_id),
            "vendor_delivers": vo.fulfillment_mode in VENDOR_DELIVERS,
            "items_toman": sum(int(i.unit_price_toman or 0) * int(i.qty or 0) for i in lines),
            "commission_toman": int(vo.commission_toman or 0), "service_fee_toman": int(vo.service_fee_toman or 0),
            "shipping_toman": int(vo.shipping_toman or 0), "delivered_at": _iso(vo.delivered_at),
        })
    rate = {it.id: (int(it.commission_rate_bp or 0), int(it.vendor_order_id or 0)) for it in items}
    rets = []
    for r in db.query(ReturnRequest).filter(ReturnRequest.order_id == o.id).order_by(ReturnRequest.id):
        rets.append({
            "id": r.id, "vendor_order_id": r.vendor_order_id, "vendor_id": r.vendor_id, "status": r.status,
            "resolution": r.resolution, "at_fault": r.at_fault, "cost_bearer": r.cost_bearer,
            "refund_toman": int(r.refund_toman or 0), "refund_status": r.refund_status, "refund_reference": r.refund_reference or "",
            "items": [{"order_item_id": ri.order_item_id, "qty": int(ri.qty or 0), "unit_price_toman": int(ri.unit_price_toman or 0),
                       "commission_rate_bp": rate.get(ri.order_item_id, (0, 0))[0]} for ri in r.items],
        })
    return {
        "order_id": o.id, "channel": o.channel, "user_id": o.user_id, "status": o.status, "paid_at": _iso(o.paid_at),
        "total_toman": int(o.total_toman or 0), "discount_toman": int(o.discount_toman or 0),
        "shipping_toman": int(o.shipping_toman or 0), "vat_toman": int(o.vat_toman or 0),
        "touched_at": _iso(o.settlement_touched_at), "vendor_orders": vos, "returns": rets,
    }


def _parse_cursor(after: str | None) -> tuple[datetime | None, int]:
    """Cursor = "<iso>|<order id>" (ties on the same timestamp are never skipped); a bare ISO also works."""
    if not after:
        return None, 0
    ts, _, oid = after.partition("|")
    try:
        a = datetime.fromisoformat(ts.strip().replace("Z", "+00:00").replace(" ", "+"))
    except ValueError:
        return None, 0
    try:
        return a, int(oid or 0)
    except ValueError:
        return a, 0


@router.get("/internal/settlement-feed")
def settlement_feed(after: str | None = None, limit: int = Query(100, ge=1, le=500), db: Session = Depends(get_db)):
    """Paid orders touched after the cursor, oldest first. ``next`` = cursor for the next call."""
    q = db.query(Order).filter(Order.paid_at.isnot(None), Order.settlement_touched_at.isnot(None))
    a, aid = _parse_cursor(after)
    if a is not None:
        if db.bind is not None and db.bind.dialect.name == "sqlite":
            a = a.astimezone(timezone.utc).replace(tzinfo=None)
        q = q.filter(or_(Order.settlement_touched_at > a, and_(Order.settlement_touched_at == a, Order.id > aid)))
    rows = q.order_by(Order.settlement_touched_at, Order.id).limit(limit).all()
    out = [order_feed(db, o) for o in rows]
    nxt = f"{out[-1]['touched_at']}|{out[-1]['order_id']}" if out else after
    return {"orders": out, "next": nxt, "more": len(rows) == limit}


@router.get("/internal/settlement-feed/{order_id}")
def settlement_one(order_id: int, db: Session = Depends(get_db)):
    o = db.query(Order).filter(Order.id == order_id, Order.paid_at.isnot(None)).first()
    if not o:
        from fastapi import HTTPException
        raise HTTPException(404)
    return order_feed(db, o)
