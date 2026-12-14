"""Phase 3a: commission snapshot at checkout + restricted-sale caps (docs/architecture.md §14).

Commission is charged on the item price only (never shipping). Rates live in the catalog on the
category tree (subcategory → category → global default, channel ``retail``); this module asks the catalog once per checkout and stores the
effective rate on every line and the total + rules on each sub-order, so later rule edits never
change past orders. The platform's own sub-orders carry no commission.
"""
from __future__ import annotations

import json
import httpx
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.config import settings
from app.internal_auth import internal_headers
from app.models import Order, OrderItem, VendorOrder


def line_commission(unit_price: int, qty: int, rate_bp: int) -> int:
    """Round half up to whole toman, per line."""
    return (int(unit_price) * int(qty) * int(rate_bp) + 5000) // 10000


def fetch_rules(lines: list[dict], channel: str = "retail") -> dict:
    """Catalog /internal/checkout-rules. Fails closed: no snapshot, no order."""
    try:
        with httpx.Client(timeout=10.0, headers=internal_headers()) as client:
            r = client.post(f"{settings.catalog_service_url}/internal/checkout-rules",
                            json={"channel": channel, "lines": lines})
    except httpx.HTTPError:
        r = None
    if r is None or r.status_code != 200:
        raise HTTPException(503, detail={"code": "rules_unavailable", "message_fa": "ثبت سفارش موقتاً ممکن نیست؛ چند لحظهٔ دیگر دوباره تلاش کنید."})
    data = r.json() if hasattr(r, "json") else {}
    return data if isinstance(data, dict) else {}


def check(db: Session, lines: list[tuple[int, int, int]], *, channel: str = "retail") -> dict:
    """lines = [(product_id, vendor_id, qty)] → catalog rules; raises the first cap violation."""
    request = [{"product_id": int(p), "vendor_id": int(v), "qty": int(q)} for p, v, q in lines]
    data = fetch_rules(request, channel=channel)
    viol = data.get("violations") or []
    if viol:
        raise HTTPException(422, detail={"code": "qty_cap", "message_fa": viol[0].get("message_fa") or "تعداد این کالا از سقف مجاز بیشتر است",
                                         "violations": viol})
    return data


def apply(db: Session, order: Order, rules: dict, fees=None) -> None:
    """Write the effective rate on each line and the totals + snapshot on each sub-order.

    ``fees`` (commerce.PlatformFeeSettings) adds the fixed per-sub-order platform service fee for the
    platform delivery modes; the platform's own sub-orders never pay it."""
    by_line = {(int(x.get("product_id") or 0), int(x.get("vendor_id") or 0)): x for x in (rules.get("lines") or [])}
    db.flush()
    items = db.query(OrderItem).filter(OrderItem.order_id == order.id).all()
    per_vo: dict[int, list] = {}
    for it in items:
        vid = int(it.vendor_id or settings.platform_vendor_id)
        x = by_line.get((int(it.product_id), vid)) or {}
        rate = 0 if vid == int(settings.platform_vendor_id) else max(0, min(10000, int(x.get("rate_bp") or 0)))
        it.commission_rate_bp = rate
        it.commission_rule_id = x.get("rule_id") if rate or x.get("rule_id") else None
        it.commission_toman = line_commission(it.unit_price_toman or 0, it.qty or 0, rate)
        if it.vendor_order_id:
            per_vo.setdefault(int(it.vendor_order_id), []).append((it, x))
    for vo in db.query(VendorOrder).filter(VendorOrder.order_id == order.id):
        lines = per_vo.get(vo.id, [])
        vo.commission_toman = sum(int(it.commission_toman or 0) for it, _ in lines)
        own = int(vo.vendor_id or settings.platform_vendor_id) == int(settings.platform_vendor_id)
        vo.rating_owner_user_id = next((x["owner_user_id"] for _, x in lines if x.get("owner_user_id")), None)
        vo.rating_owner_user_realm = "seller"
        members = {uid for _, x in lines for uid in x.get("rating_members", [])}
        # Customer and seller IDs are issued by different Auth databases. Numeric equality is
        # meaningless across those realms; seller-review identity checks compare verified contact
        # evidence later in seller_reviews.identity_match().
        vo.self_dealing = False
        platform_store = own or any(x.get("is_platform_store") is True for _, x in lines)
        vo.service_fee_toman = 0 if platform_store or fees is None else fees.for_mode(vo.fulfillment_mode, order.channel)
        vo.commission_json = json.dumps({
            "basis": "items", "rounding": "per_line_half_up", "channel": order.channel,
            "lines": [{"product_id": it.product_id, "rate_bp": int(it.commission_rate_bp or 0), "rule_id": it.commission_rule_id,
                       "scope": x.get("scope") or "none",
                       "commission_toman": int(it.commission_toman or 0)} for it, x in lines],
            "service_fee": {"basis": "fixed_per_suborder", "mode": vo.fulfillment_mode,
                            "fee_toman": int(vo.service_fee_toman or 0)},
        }, ensure_ascii=False)
