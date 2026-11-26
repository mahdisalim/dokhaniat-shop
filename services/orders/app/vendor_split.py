"""Marketplace Phase 0: split a customer Order into per-vendor sub-orders (VendorOrder).

Phase 0 creates the records only; every current product is sold by the platform vendor, so
each order gets exactly one VendorOrder. Phase 1 adds the vendor panel, per-sub-order status
transitions, and per-vendor shipping fees.
"""
from __future__ import annotations

from collections import OrderedDict

from sqlalchemy.orm import Session

from app.config import settings
from app.models import Order, OrderItem, VendorOrder

# Delivery modes only. Wholesale is NOT a delivery mode: it is a sales channel / pricing model on the
# vendor and offer (sale_mode, min_order_qty, quantity price tiers — see docs/architecture.md §6b).
FULFILLMENT_MODES = ("platform_shipping", "vendor_shipping", "in_person_pickup")

# Where responsibility for the goods passes from the seller side to the customer, per mode.
# Kept in code so the vendor panel / support tools can show it (see docs/architecture.md).
RESPONSIBILITY_TRANSFER = {
    "platform_shipping": "delivered_to_customer_by_platform",
    "vendor_shipping": "delivered_to_customer_by_vendor",
    "in_person_pickup": "handed_over_at_vendor_location",
}


def item_vendor(product: dict | None) -> tuple[int, int | None]:
    """(vendor_id, offer_id) for a cart line from the catalog's internal product payload."""
    if product:
        try:
            vid = int(product.get("vendor_id") or settings.platform_vendor_id)
        except (TypeError, ValueError):
            vid = settings.platform_vendor_id
        oid = product.get("offer_id")
        return vid, (int(oid) if oid else None)
    return settings.platform_vendor_id, None


def split_order(
    db: Session, order: Order, default_mode: str = "platform_shipping",
    *, modes: dict[int, str] | None = None, names: dict[int, str] | None = None,
) -> list[VendorOrder]:
    """Group the order's items by vendor_id and create one VendorOrder per vendor. Idempotent.

    Phase 1: ``modes`` = chosen delivery mode per vendor, ``names`` = vendor display name snapshot.
    New sub-orders start in the vendor lifecycle state ``new``."""
    db.flush()
    items = db.query(OrderItem).filter(OrderItem.order_id == order.id).order_by(OrderItem.id).all()
    groups: "OrderedDict[int, list[OrderItem]]" = OrderedDict()
    for it in items:
        if it.vendor_id is None:
            it.vendor_id = settings.platform_vendor_id
        groups.setdefault(int(it.vendor_id), []).append(it)
    existing = {vo.vendor_id: vo for vo in db.query(VendorOrder).filter(VendorOrder.order_id == order.id)}
    out = []
    mode = default_mode if default_mode in FULFILLMENT_MODES else "platform_shipping"
    single = len(groups) == 1
    for vid, its in groups.items():
        vo = existing.get(vid)
        if vo is None:
            vmode = (modes or {}).get(vid) or mode
            vo = VendorOrder(
                order_id=order.id, vendor_id=vid, status="new",
                fulfillment_mode=vmode if vmode in FULFILLMENT_MODES else mode,
                vendor_name_fa=(names or {}).get(vid, ""), version=0, status_note="",
            )
            db.add(vo)
            db.flush()
        vo.subtotal_toman = sum(int(i.unit_price_toman or 0) * int(i.qty or 0) for i in its)
        # Phase 0: the single shipping fee stays on the parent; with one vendor it is that vendor's.
        vo.shipping_toman = int(order.shipping_toman or 0) if single else 0
        for i in its:
            i.vendor_order_id = vo.id
        out.append(vo)
    return out


def vendor_orders_out(order: Order) -> list[dict]:
    return [
        {
            "id": vo.id,
            "vendor_id": vo.vendor_id,
            "vendor_name_fa": vo.vendor_name_fa or "",
            "status": vo.status,
            "status_fa": vo.status_fa,
            "fulfillment_mode": vo.fulfillment_mode,
            "responsibility_transfer": RESPONSIBILITY_TRANSFER.get(vo.fulfillment_mode, ""),
            "subtotal_toman": int(vo.subtotal_toman or 0),
            "shipping_toman": int(vo.shipping_toman or 0),
            "tracking_code": vo.tracking_code,
        }
        for vo in (order.vendor_orders or [])
    ]
