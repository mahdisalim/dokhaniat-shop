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
from app.marketplace import ensure_platform_vendor
from app.media import unlink_media_pair
from app.models import Offer, Product, ProductImage, StockAlert, StockNotify, Subcategory
from app.public_stock import to_public_products

SKU = os.environ.get("QA_SKU", "QA-SMOKE-BUY")
PRICE = int(os.environ.get("QA_PRICE", "250000"))
STOCK = int(os.environ.get("QA_STOCK", "5"))


def main() -> int:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "create"
    db = SessionLocal()
    try:
        if cmd == "create":
            platform_vendor = ensure_platform_vendor(db)
            platform_vendor.status = "active"
            platform_vendor.wallet_hidden = False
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
                    has_retail_offer=True,
                    has_wholesale_offer=False,
                    subcategory_id=sub.id,
                )
                db.add(p)
                db.flush()
                get_backend().record_initial(db, p.id, 0, note="qa smoke")
            else:
                p.name_fa = "کالای تست قابل خرید"
                p.slug = "qa-smoke-buy"
                p.price_on_request = False
                p.price_toman = PRICE
                p.is_active = True
                p.is_demo = False
                p.has_retail_offer = True
                p.has_wholesale_offer = False
            offer = db.query(Offer).filter_by(
                product_id=p.id, vendor_id=platform_vendor.id
            ).first()
            if offer is None:
                offer = Offer(
                    product_id=p.id,
                    vendor_id=platform_vendor.id,
                    mirrors_product=True,
                    sale_mode="retail",
                    min_order_qty=1,
                    is_active=True,
                )
                db.add(offer)
            offer.mirrors_product = True
            offer.sale_mode = "retail"
            offer.min_order_qty = 1
            offer.is_active = True
            get_backend().set_on_hand(db, p.id, STOCK, reason=REASON_MANUAL, note="qa smoke")
            db.commit()
            db.refresh(p)
            public = to_public_products([p], db)[0]
            if (
                public.get("stock_status") not in {"in_stock", "low"}
                or int(public.get("seller_count") or 0) < 1
                or int(public.get("price_toman") or 0) != PRICE
            ):
                raise RuntimeError(
                    "QA product is not publicly purchasable: "
                    + json.dumps({
                        "stock_status": public.get("stock_status"),
                        "seller_count": public.get("seller_count"),
                        "price_toman": public.get("price_toman"),
                    })
                )
            print(json.dumps({
                "id": p.id, "sku": p.sku, "price_toman": p.price_toman,
                "price_on_request": bool(p.price_on_request), "stock": STOCK,
                "public_stock_status": public["stock_status"],
                "public_seller_count": public["seller_count"],
                "public_price_toman": public["price_toman"],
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
