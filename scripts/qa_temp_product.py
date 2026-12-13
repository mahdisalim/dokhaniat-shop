#!/usr/bin/env python3
"""Create or delete a temporary priced, in-stock product for smoke/QA.

Run inside the catalog container with a unique QA_SKU and a per-run
QA_CLEANUP_TOKEN (at least 32 characters). Existing SKUs are never reused.
The token is stored only as a SHA-256 marker in the product's initial ledger row.
No vendor status or visibility setting is changed.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys

from app.config import settings
from app.db import SessionLocal
from app.inventory import get_backend
from app.inventory.local import REASON_INITIAL
from app.media import unlink_media_pair
from app.models import (
    InventoryLedger,
    Offer,
    Product,
    ProductImage,
    StockAlert,
    StockNotify,
    Subcategory,
    Vendor,
)
from app.public_stock import to_public_products

SKU = os.environ.get("QA_SKU", "QA-SMOKE-BUY")
PRICE = int(os.environ.get("QA_PRICE", "250000"))
STOCK = int(os.environ.get("QA_STOCK", "5"))
OWNER_NOTE_PREFIX = "qa-smoke-owner:"


def _owner_note(token: str) -> str:
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    return OWNER_NOTE_PREFIX + digest


def _cleanup_token() -> str:
    token = (os.environ.get("QA_CLEANUP_TOKEN") or "").strip()
    return token if len(token) >= 32 else ""


def _emit_error(code: str, **details: object) -> int:
    print(json.dumps({"error": code, **details}, ensure_ascii=False))
    return 1


def main() -> int:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "create"
    if cmd not in {"create", "cleanup"}:
        print(json.dumps({"error": "unknown cmd"}))
        return 2

    token = _cleanup_token()
    if not token:
        return _emit_error("cleanup_token_required")

    db = SessionLocal()
    try:
        if cmd == "create":
            # Refuse before touching vendor, inventory, or product data.
            if db.query(Product).filter(Product.sku == SKU).first() is not None:
                return _emit_error("sku_exists", "sku": SKU)

            platform_vendor = db.get(Vendor, settings.platform_vendor_id)
            if platform_vendor is None:
                return _emit_error("platform_vendor_missing")
            if platform_vendor.status != "active" or bool(platform_vendor.wallet_hidden):
                return _emit_error("platform_vendor_not_public")

            sub = db.query(Subcategory).filter(Subcategory.slug == "switches-panels").first()
            if not sub:
                sub = db.query(Subcategory).order_by(Subcategory.id).first()
            if not sub:
                return _emit_error("no_subcategory")

            p = Product(
                sku=SKU,
                name_fa="کالای تست قابل خرید",
                slug="qa-smoke-buy",
                description_fa="محصول موقت برای تست سبد و پرداخت",
                specs_json="{}",
                price_toman=PRICE,
                price_on_request=False,
                stock=STOCK,
                reserved=0,
                is_active=True,
                is_demo=False,
                has_retail_offer=True,
                has_wholesale_offer=False,
                subcategory_id=sub.id,
            )
            db.add(p)
            db.flush()
            get_backend().record_initial(
                db, p.id, STOCK, note=_owner_note(token)
            )
            offer = Offer(
                product_id=p.id,
                vendor_id=platform_vendor.id,
                mirrors_product=True,
                sale_mode="retail",
                min_order_qty=1,
                is_active=True,
            )
            db.add(offer)
            db.flush()

            public = to_public_products([p], db)[0]
            if (
                public.get("stock_status") not in {"in_stock", "low"}
                or int(public.get("seller_count") or 0) < 1
                or int(public.get("price_toman") or 0) != PRICE
            ):
                db.rollback()
                return _emit_error(
                    "qa_product_not_public",
                    stock_status=public.get("stock_status"),
                    seller_count=public.get("seller_count"),
                    price_toman=public.get("price_toman"),
                )

            db.commit()
            db.refresh(p)
            print(json.dumps({
                "id": p.id,
                "sku": p.sku,
                "price_toman": p.price_toman,
                "price_on_request": bool(p.price_on_request),
                "stock": STOCK,
                "public_stock_status": public["stock_status"],
                "public_seller_count": public["seller_count"],
                "public_price_toman": public["price_toman"],
            }, ensure_ascii=False))
            return 0

        p = db.query(Product).filter(Product.sku == SKU).first()
        if p is None:
            print(json.dumps({"deleted": 0}))
            return 0

        owned = (
            db.query(InventoryLedger.id)
            .filter(
                InventoryLedger.product_id == p.id,
                InventoryLedger.reason == REASON_INITIAL,
                InventoryLedger.note == _owner_note(token),
            )
            .first()
        )
        if owned is None:
            return _emit_error("ownership_mismatch", deleted=0)

        db.query(StockAlert).filter(
            StockAlert.product_id == p.id
        ).delete(synchronize_session=False)
        db.query(StockNotify).filter(
            StockNotify.product_id == p.id
        ).delete(synchronize_session=False)
        for img in db.query(ProductImage).filter(ProductImage.product_id == p.id).all():
            unlink_media_pair(img.path, getattr(img, "original_path", None))
        db.delete(p)
        db.commit()
        print(json.dumps({"deleted": 1, "sku": SKU}))
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
