"""Keep product.image_path and gallery_json aligned with product_images rows."""
from __future__ import annotations

import json

from sqlalchemy.orm import Session

from app.models import Product, ProductImage


def sync_product_gallery(db: Session, p: Product) -> list[ProductImage]:
    rows = (
        db.query(ProductImage)
        .filter(ProductImage.product_id == p.id)
        .order_by(ProductImage.sort_order, ProductImage.id)
        .all()
    )
    for i, r in enumerate(rows):
        r.sort_order = i
    p.image_path = rows[0].path if rows else None
    p.gallery_json = json.dumps([r.path for r in rows], ensure_ascii=False)
    return rows
