"""Phase 1: cart / order lines bound to a catalog offer (vendor price & stock).

A line with ``offer_id`` is priced and stocked from that offer (catalog ``/internal/offers``).
A line without one is sold by the platform vendor at the product price (Phase 0 behaviour).
"""
from __future__ import annotations

import httpx
from fastapi import HTTPException

from app.catalog_client import fetch_product, fetch_products
from app.config import settings
from app.internal_auth import internal_headers


def fetch_offers(ids) -> dict[int, dict]:
    ids = sorted({int(i) for i in ids if i})
    if not ids:
        return {}
    with httpx.Client(timeout=10.0, headers=internal_headers()) as client:
        r = client.get(f"{settings.catalog_service_url}/internal/offers", params={"ids": ",".join(map(str, ids))})
        if r.status_code != 200:
            raise HTTPException(502, "خطا در دریافت پیشنهاد فروشنده")
        rows = r.json() or []
    return {int(o["id"]): o for o in rows if isinstance(o, dict) and o.get("id")}


def overlay(product: dict | None, offer_id: int | None, offers: dict[int, dict]) -> dict | None:
    """Product payload as seen by this line: price/stock/vendor of the bound offer."""
    if product is None:
        return None
    p = dict(product)
    if not offer_id:
        if product.get("no_platform_retail_offer"):
            p.update(stock=0, offer_not_retail=True)
            return p
        p["vendor_id"] = settings.platform_vendor_id
        p["offer_id"] = product.get("platform_offer_id")
        p["vendor_name_fa"] = product.get("platform_vendor_name_fa") or ""
        return p
    o = offers.get(int(offer_id))
    if not o or int(o.get("product_id") or 0) != int(product.get("id") or 0):
        p["stock"] = 0
        p["offer_missing"] = True
        return p
    if o.get("sale_mode") == "wholesale":
        p.update(stock=0, offer_not_retail=True)
        return p
    if o.get("mirrors_product"):
        p["vendor_id"] = int(o["vendor_id"])
        p["offer_id"] = int(o["id"])
        p["vendor_name_fa"] = (o.get("vendor") or {}).get("name_fa", "")
        p["member_price_toman"] = o.get("member_price_toman")
        p["vendor_club_badge"] = (o.get("vendor") or {}).get("club_badge_fa") or ""
        return p
    sellable = bool(o.get("is_active")) and o.get("vendor_status") == "active"
    p["price_toman"] = int(o.get("price_toman") or 0)
    p["member_price_toman"] = o.get("member_price_toman")
    p["vendor_club_badge"] = (o.get("vendor") or {}).get("club_badge_fa") or ""
    p["stock"] = int(o.get("available") or 0) if sellable else 0
    p["vendor_id"] = int(o["vendor_id"])
    p["offer_id"] = int(o["id"])
    p["vendor_name_fa"] = (o.get("vendor") or {}).get("name_fa", "")
    p["fulfillment_modes"] = o.get("fulfillment_modes") or []
    return p


def line_product(product_id: int, offer_id: int | None) -> dict | None:
    product = fetch_product(product_id)
    offers = fetch_offers([offer_id]) if offer_id else {}
    return overlay(product, offer_id, offers)


def products_for_items(items) -> dict[int, dict]:
    """{product_id: overlaid product} for cart lines (one line per product)."""
    products = fetch_products([getattr(i, "product_id", 0) for i in items])
    offers = fetch_offers([getattr(i, "offer_id", None) for i in items])
    out = {}
    for i in items:
        pid = int(i.product_id)
        if pid in products:
            out[pid] = overlay(products[pid], getattr(i, "offer_id", None), offers)
    return out


def reject_non_retail(product: dict) -> None:
    if product.get("offer_not_retail"):
        raise HTTPException(422, {
            "code": "offer_not_retail",
            "message_fa": "این پیشنهاد فقط برای خرید عمده است.",
        })
