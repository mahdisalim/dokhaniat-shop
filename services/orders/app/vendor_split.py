"""Marketplace Phase 0: split a customer Order into per-vendor sub-orders (VendorOrder).

Phase 0 creates the records only; every current product is sold by the platform vendor, so
each order gets exactly one VendorOrder. Phase 1 adds the vendor panel, per-sub-order status
transitions, and per-vendor shipping fees.
"""
from __future__ import annotations

import json
from collections import OrderedDict

from sqlalchemy.orm import Session

from app.config import settings
from app.models import Order, OrderItem, VendorOrder

# Delivery modes only (Phase 2b, app.fulfilment). Wholesale is NOT a delivery mode: it is a sales
# channel / pricing model on the vendor and offer (docs/architecture.md §6b).
from app.fulfilment import MODES as FULFILLMENT_MODES, MODE_FA, norm_mode  # noqa: E402

# Where responsibility for the goods passes to the customer, per mode (liability by leg: §13.3).
RESPONSIBILITY_TRANSFER = {
    "vendor_direct": "delivered_to_customer_by_vendor",
    "in_person_pickup": "handed_over_at_vendor_location",
    "platform_warehouse": "delivered_to_customer_by_platform",
    "platform_fulfilment": "delivered_to_customer_by_platform",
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
    db: Session, order: Order, default_mode: str = "platform_warehouse",
    *, modes: dict[int, str] | None = None, names: dict[int, str] | None = None,
    fees: dict[int, int] | None = None, delivery: dict[int, dict] | None = None,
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
    single = len(groups) == 1
    for vid, its in groups.items():
        vo = existing.get(vid)
        if vo is None:
            mode = norm_mode(default_mode, vid)
            if mode not in FULFILLMENT_MODES or (mode == "platform_warehouse" and vid != settings.platform_vendor_id):
                mode = "platform_warehouse" if vid == settings.platform_vendor_id else "vendor_direct"
            vmode = norm_mode((modes or {}).get(vid) or mode, vid)
            d = (delivery or {}).get(vid) or {}
            vo = VendorOrder(
                order_id=order.id, vendor_id=vid, status="new", channel=order.channel,
                fulfillment_mode=vmode if vmode in FULFILLMENT_MODES else mode,
                vendor_name_fa=(names or {}).get(vid, ""), version=0, status_note="",
                delivery_json=json.dumps(d, ensure_ascii=False), eta_days_min=d.get("eta_days_min"),
                eta_days_max=d.get("eta_days_max"),
                shipping_method_id=str(d.get("method_id") or "")[:32],
                shipping_method_name_fa=str(d.get("method_name_fa") or "")[:64],
            )
            vo.liability_leg = "platform" if vo.fulfillment_mode == "platform_warehouse" else "vendor"
            db.add(vo)
            db.flush()
        vo.subtotal_toman = sum(int(i.unit_price_toman or 0) * int(i.qty or 0) for i in its)
        if fees is not None:
            # Phase 2b: vendor_direct carries its own fee; platform modes share the parcel fee (shipment).
            vo.shipping_toman = int(fees.get(vid) or 0)
        else:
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
            "fulfillment_mode_fa": MODE_FA.get(vo.fulfillment_mode, vo.fulfillment_mode),
            "responsibility_transfer": RESPONSIBILITY_TRANSFER.get(vo.fulfillment_mode, ""),
            "subtotal_toman": int(vo.subtotal_toman or 0),
            "shipping_toman": int(vo.shipping_toman or 0),
            "tracking_code": vo.tracking_code,
        }
        for vo in (order.vendor_orders or [])
    ]
