"""Sanity-check imported old-site products (flags, images, section links)."""
from __future__ import annotations

import json
import sys

from app.db import SessionLocal
from app.models import Product, ProductImage, ProductSubcategoryLink, Subcategory

REQUIRED_SECONDARY = ("smart-home", "hotel-grms")


def main() -> int:
    db = SessionLocal()
    try:
        subs = {s.id: s.slug for s in db.query(Subcategory).all()}
        demos = db.query(Product).filter(Product.is_demo.is_(True)).all()
        imported = db.query(Product).filter(Product.is_demo.is_(False), Product.price_on_request.is_(True)).all()
        report = []
        missing = []
        for p in imported:
            nimg = db.query(ProductImage).filter(ProductImage.product_id == p.id).count()
            links = {subs.get(p.subcategory_id)}
            for l in db.query(ProductSubcategoryLink).filter(ProductSubcategoryLink.product_id == p.id):
                links.add(subs.get(l.subcategory_id))
            links.discard(None)
            primary = subs.get(p.subcategory_id)
            lack = [s for s in REQUIRED_SECONDARY if s != primary and s not in links]
            item = {
                "id": p.id, "sku": p.sku, "name_fa": p.name_fa, "primary": primary,
                "links": sorted(links), "stock": p.stock, "price_on_request": bool(p.price_on_request),
                "image_path": p.image_path, "gallery": nimg, "missing": lack,
            }
            report.append(item)
            if lack or nimg < 1 or not p.image_path:
                missing.append(item)
            print(f"  {p.sku}: primary={primary} links={sorted(links)} stock={p.stock} images={nimg}")
        out = {
            "imported": len(imported),
            "demo_remaining": [{"id": p.id, "sku": p.sku} for p in demos],
            "missing": missing,
        }
        print(json.dumps({k: out[k] for k in ("imported", "demo_remaining")}, ensure_ascii=False))
        if missing:
            print("VERIFY FAILED", json.dumps(missing, ensure_ascii=False), file=sys.stderr)
            return 1
        if len(imported) < 28:
            print(f"VERIFY FAILED: expected 28 imported, got {len(imported)}", file=sys.stderr)
            return 1
        print("verify ok")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
