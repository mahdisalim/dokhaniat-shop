"""Public storefront stock fields. available = on_hand - reserved.

Exact counts are returned only when 1..threshold (low stock). Above the
threshold the API reports status only. Admin/internal callers keep numeric stock.
"""
from __future__ import annotations

import json

from app.wholesale import Channel, enabled as wholesale_enabled, has_wholesale_only_offer
from sqlalchemy.orm import Session

from app.inventory import available as calc_available
from app.models import Product, ProductImage, SiteContent
from app.schemas import ProductOut

DEFAULT_PUBLIC_LOW_STOCK_THRESHOLD = 5
MIN_THRESHOLD = 1
MAX_THRESHOLD = 99

PUBLIC_OMIT = ("stock", "on_hand", "reserved", "low_stock_threshold", "content_json", "needs_model_code")


def clamp_threshold(raw) -> int:
    try:
        n = int(raw)
    except (TypeError, ValueError):
        n = DEFAULT_PUBLIC_LOW_STOCK_THRESHOLD
    return max(MIN_THRESHOLD, min(MAX_THRESHOLD, n))


def _payload(db: Session) -> dict:
    row = db.query(SiteContent).order_by(SiteContent.id).first()
    if not row or not row.payload_json:
        return {}
    try:
        data = json.loads(row.payload_json)
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        return {}


def get_public_low_stock_threshold(db: Session) -> int:
    shop = (_payload(db).get("shop") or {})
    if not isinstance(shop, dict):
        return DEFAULT_PUBLIC_LOW_STOCK_THRESHOLD
    if "public_low_stock_threshold" not in shop:
        return DEFAULT_PUBLIC_LOW_STOCK_THRESHOLD
    return clamp_threshold(shop.get("public_low_stock_threshold"))


def set_public_low_stock_threshold(db: Session, value: int) -> int:
    n = clamp_threshold(value)
    row = db.query(SiteContent).order_by(SiteContent.id).first()
    data = _payload(db)
    shop = data.get("shop") if isinstance(data.get("shop"), dict) else {}
    shop["public_low_stock_threshold"] = n
    data["shop"] = shop
    blob = json.dumps(data, ensure_ascii=False)
    if not row:
        db.add(SiteContent(payload_json=blob))
    else:
        row.payload_json = blob
    db.commit()
    return n


def public_stock_fields(avail: int, threshold: int) -> dict:
    avail = max(0, int(avail or 0))
    if avail <= 0:
        return {"stock_status": "out", "remaining": 0}
    if avail <= threshold:
        return {"stock_status": "low", "remaining": avail}
    return {"stock_status": "in_stock", "remaining": None}


def _image_entry(path: str | None, original_path: str | None = None) -> dict | None:
    if not path:
        return None
    return {"path": path, "original_path": original_path or path}


def product_image_map(db: Session, product_ids: list[int]) -> dict[int, list[dict]]:
    """Batch-load gallery paths + originals for public product payloads."""
    ids = [int(i) for i in product_ids if i is not None]
    out: dict[int, list[dict]] = {i: [] for i in ids}
    if not ids:
        return out
    rows = (
        db.query(ProductImage)
        .filter(ProductImage.product_id.in_(ids))
        .order_by(ProductImage.sort_order, ProductImage.id)
        .all()
    )
    for r in rows:
        entry = _image_entry(r.path, getattr(r, "original_path", None))
        if entry:
            out.setdefault(r.product_id, []).append(entry)
    return out


def _apply_images(data: dict, p, images: list[dict] | None) -> dict:
    if images is None:
        fallback = _image_entry(getattr(p, "image_path", None) or data.get("image_path"))
        images = [fallback] if fallback else []
    data["images"] = images
    if images:
        data["image_path"] = images[0]["path"]
        data["image_original_path"] = images[0].get("original_path") or images[0]["path"]
    else:
        data["image_original_path"] = data.get("image_path")
    return data


def to_public_product(p, threshold: int, images: list[dict] | None = None) -> dict:
    data = ProductOut.model_validate(p).model_dump()
    avail = int(data.get("stock") or 0)
    for key in PUBLIC_OMIT:
        data.pop(key, None)
    data.update(public_stock_fields(avail, threshold))
    if images is not None:
        _apply_images(data, p, images)
    return data


def to_public_products(rows, db: Session, channel: Channel = "retail") -> list[dict]:
    from app.marketplace import offer_summary
    threshold = get_public_low_stock_threshold(db)
    by_id = product_image_map(db, [p.id for p in rows])
    ids = [p.id for p in rows]
    offers = offer_summary(db, ids, channel)
    protected = set()
    if channel == "retail":
        protected = {pid for (pid,) in db.query(Product.id).filter(Product.id.in_(ids), has_wholesale_only_offer())}
    strict = wholesale_enabled()
    out = []
    for p in rows:
        images = by_id.get(p.id)
        if not images:
            fallback = _image_entry(getattr(p, "image_path", None))
            images = [fallback] if fallback else []
        d = to_public_product(p, threshold, images)
        s = offers.get(p.id)
        d["has_wholesale"] = wholesale_enabled() and bool(p.has_wholesale_offer)
        if d["has_wholesale"]:
            d["wholesale_conditions_fa"] = "حداقل تعداد و شرایط خرید به فروشنده بستگی دارد."
        if channel == "wholesale" or (not s and (strict or p.id in protected)):
            d["price_toman"] = None
            if not s:
                d.update(public_stock_fields(0, threshold))
        if s:
            # Phase 1: cards and listings show what the buy box sells (any seller), not only Vendor #1
            if s["price_toman"] > 0 and not d.get("price_on_request"):
                d["price_toman"] = s["price_toman"]
            d.update(public_stock_fields(s["available"], threshold))
            d["seller_count"] = s["seller_count"]
        out.append(d)
    return out
