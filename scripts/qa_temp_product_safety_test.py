#!/usr/bin/env python3
"""Exercise qa_temp_product ownership and collision rules in a disposable DB."""
from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys

from app.config import settings
from app.db import SessionLocal
from app.marketplace import ensure_platform_vendor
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

HELPER = os.environ.get("QA_HELPER_PATH", "/tmp/qa_temp_product.py")
PREFIX = os.environ.get("QA_TEST_PREFIX", "QA-HELPER-SAFETY")


def _vendor_values(db):
    vendor = db.get(Vendor, settings.platform_vendor_id)
    if vendor is None:
        raise AssertionError("platform vendor fixture is missing")
    return {col.key: getattr(vendor, col.key) for col in Vendor.__mapper__.column_attrs}


def _product_values(db, sku):
    product = db.query(Product).filter(Product.sku == sku).first()
    if product is None:
        return None
    keys = (
        "id", "sku", "name_fa", "slug", "description_fa", "specs_json",
        "price_toman", "price_on_request", "stock", "reserved", "is_active",
        "is_demo", "has_retail_offer", "has_wholesale_offer", "subcategory_id",
    )
    return {key: getattr(product, key) for key in keys}


def _assert_product_unchanged(db, sku, before, context):
    after = _product_values(db, sku)
    if after != before:
        changed = {
            key: [before.get(key), None if after is None else after.get(key)]
            for key in before
            if after is None or after.get(key) != before.get(key)
        }
        raise AssertionError(
            f"{context}: {json.dumps(changed, ensure_ascii=False, default=str)}"
        )


def _run(command, sku, token):
    env = os.environ.copy()
    env["QA_SKU"] = sku
    env["QA_CLEANUP_TOKEN"] = token
    result = subprocess.run(
        [sys.executable, HELPER, command],
        check=False,
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
    )
    lines = [line for line in result.stdout.splitlines() if line.strip()]
    if not lines:
        raise AssertionError(
            f"helper returned no JSON for {command}; exit={result.returncode}; "
            f"stderr={result.stderr[-500:]}"
        )
    return result, json.loads(lines[-1])


def main():
    db = SessionLocal()
    original_status = None
    original_wallet_hidden = None
    run_prefix = f"{PREFIX}-{secrets.token_hex(8)}"
    collision_sku = f"{run_prefix}-EXISTING"
    hidden_sku = f"{run_prefix}-HIDDEN"
    owned_sku = f"{run_prefix}-OWNED"
    collision_product_id = None
    owned_token = None
    try:
        ensure_platform_vendor(db)
        db.commit()
        vendor = db.get(Vendor, settings.platform_vendor_id)
        if vendor is None:
            raise AssertionError("platform vendor setup failed")
        original_status = vendor.status
        original_wallet_hidden = vendor.wallet_hidden

        sub = db.query(Subcategory).filter(Subcategory.slug == "switches-panels").first()
        if not sub:
            sub = db.query(Subcategory).order_by(Subcategory.id).first()
        if not sub:
            raise AssertionError("subcategory fixture is missing")

        # Never adopt or overwrite a collision from another run. The random
        # prefix is backed by an explicit pre-insert guard below.
        if db.query(Product.id).filter(Product.sku == collision_sku).first() is not None:
            raise AssertionError("random collision fixture SKU already exists")

        sentinel = Product(
            sku=collision_sku,
            name_fa="Preserve existing QA product",
            slug=f"{PREFIX.lower()}-existing",
            description_fa="Unowned collision fixture",
            specs_json='{"keep":true}',
            price_toman=123456,
            price_on_request=True,
            stock=17,
            reserved=2,
            is_active=False,
            is_demo=True,
            has_retail_offer=False,
            has_wholesale_offer=True,
            subcategory_id=sub.id,
        )
        db.add(sentinel)
        db.flush()
        collision_product_id = sentinel.id
        db.commit()
        collision_values = _product_values(db, collision_sku)
        if collision_values is None:
            raise AssertionError("collision fixture was not inserted")

        vendor = db.get(Vendor, settings.platform_vendor_id)
        vendor.status = "suspended"
        vendor.wallet_hidden = True
        db.commit()
        hidden_snapshot = _vendor_values(db)

        result, payload = _run("create", hidden_sku, secrets.token_hex(32))
        if result.returncode == 0 or payload.get("error") != "platform_vendor_not_public":
            raise AssertionError("hidden platform vendor was not rejected")
        db.expire_all()
        if _vendor_values(db) != hidden_snapshot:
            raise AssertionError("failed create changed platform vendor settings")
        if _product_values(db, hidden_sku) is not None:
            raise AssertionError("failed create left a product behind")

        # The hidden-vendor fixture may itself recalculate offer flags. Snapshot immediately
        # before this invocation to isolate whether the SKU guard changes the existing row.
        collision_before_guard = _product_values(db, collision_sku)
        result, payload = _run("create", collision_sku, secrets.token_hex(32))
        if result.returncode == 0 or payload.get("error") != "sku_exists":
            raise AssertionError("existing SKU was not refused")
        db.expire_all()
        _assert_product_unchanged(
            db, collision_sku, collision_before_guard, "SKU collision modified an unowned product"
        )
        if _vendor_values(db) != hidden_snapshot:
            raise AssertionError("SKU collision changed platform vendor settings")

        collision_before_wrong_cleanup = _product_values(db, collision_sku)
        result, payload = _run("cleanup", collision_sku, secrets.token_hex(32))
        if result.returncode == 0 or payload.get("error") != "ownership_mismatch":
            raise AssertionError("cleanup accepted an unowned product")
        db.expire_all()
        _assert_product_unchanged(
            db, collision_sku, collision_before_wrong_cleanup, "cleanup deleted an unowned product"
        )

        vendor = db.get(Vendor, settings.platform_vendor_id)
        vendor.status = "active"
        vendor.wallet_hidden = False
        db.commit()
        public_snapshot = _vendor_values(db)
        baseline_products = db.query(Product).count()

        token = secrets.token_hex(32)
        # Preserve ownership before invoking the helper so an assertion failure
        # after creation can still remove only this run's product.
        owned_token = token
        result, payload = _run("create", owned_sku, token)
        if result.returncode != 0 or payload.get("sku") != owned_sku:
            raise AssertionError(f"owned fixture creation failed: {payload}")
        db.expire_all()
        created_values = _product_values(db, owned_sku)
        if created_values is None:
            raise AssertionError("created product is missing")
        product_id = created_values["id"]
        ledger_count = db.query(InventoryLedger).filter(
            InventoryLedger.product_id == product_id
        ).count()
        offer_count = db.query(Offer).filter(Offer.product_id == product_id).count()
        if ledger_count < 1 or offer_count != 1:
            raise AssertionError("fixture product or its ownership marker is incomplete")
        if _vendor_values(db) != public_snapshot:
            raise AssertionError("create changed platform vendor settings")

        result, payload = _run("create", owned_sku, secrets.token_hex(32))
        if result.returncode == 0 or payload.get("error") != "sku_exists":
            raise AssertionError("owned SKU collision was not refused")
        db.expire_all()
        if _product_values(db, owned_sku) != created_values:
            raise AssertionError("SKU collision modified the existing product")
        if _vendor_values(db) != public_snapshot:
            raise AssertionError("SKU collision changed platform vendor settings")

        result, payload = _run("cleanup", owned_sku, secrets.token_hex(32))
        if result.returncode == 0 or payload.get("error") != "ownership_mismatch":
            raise AssertionError("cleanup accepted a different run's token")
        db.expire_all()
        if _product_values(db, owned_sku) != created_values:
            raise AssertionError("wrong cleanup token deleted the test product")

        result, payload = _run("cleanup", owned_sku, token)
        if result.returncode != 0 or payload.get("deleted") != 1:
            raise AssertionError(f"owned cleanup failed: {payload}")
        owned_token = None
        db.expire_all()
        if _product_values(db, owned_sku) is not None:
            raise AssertionError("owned product remains after cleanup")
        if db.query(Product).count() != baseline_products:
            raise AssertionError("cleanup changed unrelated product rows")
        for model in (InventoryLedger, Offer, ProductImage, StockAlert, StockNotify):
            if db.query(model).filter(model.product_id == product_id).count():
                raise AssertionError(f"cleanup left {model.__name__} rows")
        if _vendor_values(db) != public_snapshot:
            raise AssertionError("cleanup changed platform vendor settings")
        _assert_product_unchanged(
            db, collision_sku, collision_values, "owned cleanup changed the unowned collision fixture"
        )

        print("qa_temp_product_safety_test: OK")
        return 0
    finally:
        db.rollback()
        # If the helper created its product but a later assertion failed, let
        # the helper remove only the row proven to belong to this exact token.
        if owned_token:
            try:
                _run("cleanup", owned_sku, owned_token)
            except Exception:
                pass
        db.rollback()
        if collision_product_id is not None:
            db.query(Product).filter(Product.id == collision_product_id).delete(
                synchronize_session=False
            )
        if original_status is not None:
            vendor = db.get(Vendor, settings.platform_vendor_id)
            if vendor is not None:
                vendor.status = original_status
                vendor.wallet_hidden = original_wallet_hidden
        db.commit()
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())

