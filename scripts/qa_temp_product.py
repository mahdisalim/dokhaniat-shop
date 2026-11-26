#!/usr/bin/env python3
"""Create or delete a temporary priced, in-stock product for smoke/QA.

Run inside the catalog container:
  PYTHONPATH=/app python /tmp/qa_temp_product.py create|cleanup

Prints one JSON line and no secrets. SKU defaults to QA-SMOKE-BUY.
"""
from __future__ import annotations

import json
import os
import sys

from app.db import SessionLocal
from app.inventory import get_backend
from app.inventory.local import REASON_MANUAL
from app.media import unlink_media_pair
from app.models import Product, ProductImage, StockAlert, StockNotify, Subcategory

SKU = os.environ.get("QA_SKU", "QA-SMOKE-BUY")
PRICE = int(os.environ.get("QA_PRICE", "250000"))
STOCK = int(os.environ.get("QA_STOCK", "5"))


def main() -> int:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "create"
    db = SessionLocal()
    try:
        if cmd == "create":
            sub = db.query(Subcategory).filter(Subcategory.slug == "switches-panels").first()
            if not sub:
                sub = db.query(Subcategory).order_by(Subcategory.id).first()
            if not sub:
                print(json.dumps({"error": "no subcategory"}))
                return 1
            p = db.query(Product).filter(Product.sku == SKU).first()
            if not p:
                p = Product(
                    sku=SKU,
                    name_fa="کالای تست قابل خرید",
                    slug="qa-smoke-buy",
                    description_fa="محصول موقت برای تست سبد و پرداخت",
                    specs_json="{}",
                    price_toman=PRICE,
                    price_on_request=False,
                    stock=0,
                    reserved=0,
                    is_active=True,
                    is_demo=False,
                    subcategory_id=sub.id,
                )
                db.add(p)
                db.flush()
                get_backend().record_initial(db, p.id, 0, note="qa smoke")
            else:
                p.price_on_request = False
                p.price_toman = PRICE
                p.is_active = True
                p.is_demo = False
            get_backend().set_on_hand(db, p.id, STOCK, reason=REASON_MANUAL, note="qa smoke")
            db.commit()
            print(json.dumps({
                "id": p.id, "sku": p.sku, "price_toman": p.price_toman,
                "price_on_request": bool(p.price_on_request), "stock": STOCK,
            }))
            return 0
        if cmd == "cleanup":
            p = db.query(Product).filter(Product.sku == SKU).first()
            if not p:
                print(json.dumps({"deleted": 0}))
                return 0
            db.query(StockAlert).filter(StockAlert.product_id == p.id).delete(synchronize_session=False)
            db.query(StockNotify).filter(StockNotify.product_id == p.id).delete(synchronize_session=False)
            for img in db.query(ProductImage).filter(ProductImage.product_id == p.id).all():
                unlink_media_pair(img.path, getattr(img, "original_path", None))
            db.delete(p)
            db.commit()
            print(json.dumps({"deleted": 1, "sku": SKU}))
            return 0
        print(json.dumps({"error": "unknown cmd"}))
        return 2
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
