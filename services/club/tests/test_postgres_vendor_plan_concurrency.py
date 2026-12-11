"""PostgreSQL locking regressions for vendor plan checkout and payment finalization."""
from __future__ import annotations

import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier

from fastapi import HTTPException
import pytest

from app.db import SessionLocal
from app.points.models import (
    ClubSettings,
    VendorPlanLevel,
    VendorPlanPrice,
    VendorPlanPurchase,
    VendorPlanSubscription,
)
from app.vendor_program import (
    VendorCheckoutIn,
    VendorMarkPaidIn,
    checkout_plan,
    vendor_purchase_mark_paid,
)

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_POSTGRES_PERK_TESTS") != "1",
    reason="requires the dedicated migrated PostgreSQL CI database",
)


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def test_postgres_serializes_vendor_checkout_and_duplicate_paid_callbacks():
    suffix = uuid.uuid4().hex
    vendor_id = 1_800_000_000 + int(suffix[:6], 16)
    payer_id = 1_700_000_000 + int(suffix[6:12], 16)
    now = datetime.now(timezone.utc)
    level_id = price_id = purchase_id = None
    settings_created = False
    original_vendor_program_enabled = False

    with SessionLocal() as db:
        cfg = db.get(ClubSettings, 1)
        if cfg is None:
            cfg = ClubSettings(id=1, enabled=True, vendor_program_enabled=True)
            db.add(cfg)
            settings_created = True
        else:
            original_vendor_program_enabled = bool(cfg.vendor_program_enabled)
            cfg.vendor_program_enabled = True
        level = VendorPlanLevel(code=f"race-{suffix}", title_fa="آزمون هم‌زمانی", is_active=True)
        db.add(level)
        db.flush()
        level_id = level.id
        price = VendorPlanPrice(level_id=level.id, duration_months=1, price_toman=10_000,
                                discount_type="none", discount_value=0, active=True)
        db.add(price)
        db.flush()
        price_id = price.id
        current_end = now + timedelta(days=4)
        existing_subscription = VendorPlanSubscription(
            vendor_id=vendor_id, level_id=level.id, duration_months=1, anchor_day=now.day,
            starts_at=now - timedelta(days=20), ends_at=current_end,
            source="manual", status="active",
        )
        db.add(existing_subscription)
        db.commit()
        existing_subscription_id = existing_subscription.id

    checkout_barrier = Barrier(2)

    def attempt_checkout(key: str):
        with SessionLocal() as db:
            body = VendorCheckoutIn(vendor_id=vendor_id, payer_user_id=payer_id,
                                    vendor_plan_price_id=int(price_id), idempotency_key=key)
            checkout_barrier.wait(timeout=15)
            try:
                result = checkout_plan(vendor_id, body, db)
                return "created", result
            except HTTPException as exc:
                detail = exc.detail if isinstance(exc.detail, dict) else {}
                return "rejected", exc.status_code, detail.get("code")

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            checkout_results = [
                future.result(timeout=30)
                for future in [
                    pool.submit(attempt_checkout, f"race-{suffix}-checkout-a"),
                    pool.submit(attempt_checkout, f"race-{suffix}-checkout-b"),
                ]
            ]
        assert sum(result[0] == "created" for result in checkout_results) == 1
        rejected = [result for result in checkout_results if result[0] == "rejected"]
        assert rejected == [("rejected", 409, "vendor_plan_purchase_in_progress")]

        with SessionLocal() as db:
            purchase = db.query(VendorPlanPurchase).filter_by(vendor_id=vendor_id).one()
            purchase_id = purchase.id
            assert purchase.status == "created"

        paid_barrier = Barrier(2)

        def mark_paid():
            with SessionLocal() as db:
                paid_barrier.wait(timeout=15)
                try:
                    return vendor_purchase_mark_paid(
                        int(purchase_id), VendorMarkPaidIn(verified_at=datetime.now(timezone.utc)), db,
                    )
                except HTTPException as exc:
                    detail = exc.detail if isinstance(exc.detail, dict) else {}
                    return {"error": exc.status_code, "code": detail.get("code")}

        with ThreadPoolExecutor(max_workers=2) as pool:
            paid_results = [future.result(timeout=30) for future in [pool.submit(mark_paid), pool.submit(mark_paid)]]
        assert all(result.get("paid") is True for result in paid_results)
        assert sorted(bool(result.get("already_paid")) for result in paid_results) == [False, True]
        assert len({result["subscription_id"] for result in paid_results}) == 1

        with SessionLocal() as db:
            purchase = db.get(VendorPlanPurchase, purchase_id)
            subscriptions = db.query(VendorPlanSubscription).filter_by(vendor_id=vendor_id).order_by(
                VendorPlanSubscription.starts_at, VendorPlanSubscription.id).all()
            assert purchase.status == "paid"
            assert purchase.subscription_id is not None
            assert len(subscriptions) == 2
            previous = next(row for row in subscriptions if row.id == existing_subscription_id)
            created = next(row for row in subscriptions if row.id == purchase.subscription_id)
            assert _utc(created.starts_at) >= _utc(previous.ends_at)
            assert sum(row.id == purchase.subscription_id for row in subscriptions) == 1
    finally:
        with SessionLocal() as db:
            if purchase_id is not None:
                db.query(VendorPlanPurchase).filter_by(id=purchase_id).delete(synchronize_session=False)
            db.query(VendorPlanSubscription).filter_by(vendor_id=vendor_id).delete(synchronize_session=False)
            if price_id is not None:
                db.query(VendorPlanPrice).filter_by(id=price_id).delete(synchronize_session=False)
            if level_id is not None:
                db.query(VendorPlanLevel).filter_by(id=level_id).delete(synchronize_session=False)
            cfg = db.get(ClubSettings, 1)
            if cfg is not None:
                if settings_created:
                    db.delete(cfg)
                else:
                    cfg.vendor_program_enabled = original_vendor_program_enabled
            db.commit()
