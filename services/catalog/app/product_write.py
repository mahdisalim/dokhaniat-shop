"""Shared create/patch guards for products."""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models import Product

PRODUCT_COLUMNS = {
    "subcategory_id", "sku", "name_fa", "description_fa", "guide_fa", "specs_json",
    "price_toman", "price_on_request", "stock", "is_active", "image_path", "gallery_json", "is_demo",
    "slug", "meta_title_fa", "meta_description_fa", "low_stock_threshold", "weight_grams",
    "builder_enabled", "builder_needs_json", "builder_rooms_json", "builder_qty_rule",
    "builder_prereq_skus_json", "builder_supports_wired", "builder_supports_wireless",
    "builder_tier", "builder_alt_skus_json", "builder_why_template_fa",
    "builder_priority_tags_json", "product_type", "content_json", "needs_model_code",
    "builder_mode",
}


def clean_product_payload(data: dict) -> dict:
    out = {k: v for k, v in data.items() if k in PRODUCT_COLUMNS}
    if "sku" in out and out["sku"] is not None:
        out["sku"] = str(out["sku"]).strip()
        if not out["sku"]:
            raise HTTPException(422, "کد کالا (SKU) الزامی است")
    if "slug" in out:
        slug = (out["slug"] or "").strip() or None
        out["slug"] = slug
    if "name_fa" in out and out["name_fa"] is not None:
        out["name_fa"] = str(out["name_fa"]).strip()
        if "name_fa" in data and not out["name_fa"]:
            raise HTTPException(422, "نام محصول الزامی است")
    if "price_on_request" in out and out["price_on_request"] is not None:
        out["price_on_request"] = bool(out["price_on_request"])
        if out["price_on_request"] and "price_toman" in out and out["price_toman"] is None:
            out["price_toman"] = 0
    if "price_toman" in out and out["price_toman"] is not None:
        try:
            out["price_toman"] = int(out["price_toman"])
        except (TypeError, ValueError):
            raise HTTPException(422, "قیمت نامعتبر است")
        if out["price_toman"] < 0:
            raise HTTPException(422, "قیمت نمی‌تواند منفی باشد")
    if "content_json" in out and out["content_json"] is not None:
        from app.product_content import clean_content_json
        out["content_json"] = clean_content_json(out["content_json"])
    if "product_type" in out and out["product_type"] is not None:
        out["product_type"] = str(out["product_type"]).strip()[:32]
    if "builder_mode" in out and out["builder_mode"] is not None:
        if out["builder_mode"] not in ("auto", "include", "exclude"):
            raise HTTPException(422, "حالت سازنده نامعتبر است")
    return out


def assert_product_unique(db: Session, data: dict, exclude_id: int | None = None) -> None:
    if "sku" in data and data["sku"]:
        q = db.query(Product).filter(Product.sku == data["sku"])
        if exclude_id is not None:
            q = q.filter(Product.id != exclude_id)
        if q.first():
            raise HTTPException(400, "این کد کالا قبلاً استفاده شده است")
    if "slug" in data and data["slug"]:
        q = db.query(Product).filter(Product.slug == data["slug"])
        if exclude_id is not None:
            q = q.filter(Product.id != exclude_id)
        if q.first():
            raise HTTPException(400, "این اسلاگ قبلاً استفاده شده است")


def apply_typed_specs(db: Session, data: dict, existing: Product | None = None) -> dict:
    """Validate specs_json against the product type's schema (numbers, option lists, bools; empties dropped)."""
    if "specs_json" not in data or data["specs_json"] is None:
        return data
    import json
    from app.product_content import coerce_specs
    raw = data["specs_json"]
    try:
        specs = json.loads(raw) if isinstance(raw, str) else dict(raw or {})
    except (TypeError, ValueError):
        raise HTTPException(422, "مشخصات فنی نامعتبر است")
    if not isinstance(specs, dict):
        raise HTTPException(422, "مشخصات فنی نامعتبر است")
    ptype = data.get("product_type")
    if ptype is None:
        ptype = getattr(existing, "product_type", "") if existing is not None else ""
    data["specs_json"] = json.dumps(coerce_specs(db, ptype or "", specs), ensure_ascii=False)
    return data
