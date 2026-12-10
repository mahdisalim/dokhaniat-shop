"""PostgreSQL locking regression for monthly subscription perk quotas.

Run only against a migrated, disposable PostgreSQL database.
"""
from __future__ import annotations

import json
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier

from fastapi import HTTPException
import pytest

from app.db import SessionLocal
from app.jalali import TEHRAN
from app.points.models import PlanLevel, PlanPerk, Subscription, SubscriptionPerkUsage
from app.subscriptions import ReservationIn, _period_key, reserve_perks

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_POSTGRES_PERK_TESTS") != "1",
    reason="requires the dedicated migrated PostgreSQL CI database",
)


def test_postgres_serializes_single_monthly_shipping_reservation(monkeypatch):
    fixed_now = datetime(2026, 12, 11, 8, 0, tzinfo=timezone.utc)
    monkeypatch.setattr("app.subscriptions._now", lambda: fixed_now)
    suffix = uuid.uuid4().hex
    plan_code = f"race-{suffix}"
    user_id = 1_000_000_000 + int(suffix[:6], 16)
    tokens = [f"race-{suffix}-a", f"race-{suffix}-b"]
    now_local = fixed_now.astimezone(TEHRAN)
    level_id = None

    with SessionLocal() as db:
        level = PlanLevel(code=plan_code, title_fa="آزمون هم‌زمانی", active=True)
        db.add(level)
        db.flush()
        level_id = level.id
        db.add_all([
            PlanPerk(level_id=level.id, type="free_shipping_count", params_json=json.dumps({
                "count_per_month": 1,
                "min_order_toman": 0,
                "modes": ["platform_warehouse"],
            })),
            Subscription(
                user_id=user_id,
                level_id=level.id,
                anchor_day=now_local.day,
                status="active",
                duration_months=1,
                starts_at=fixed_now - timedelta(days=1),
                ends_at=fixed_now + timedelta(days=30),
            ),
        ])
        db.commit()

    barrier = Barrier(2)

    def attempt(token: str, vendor_id: int) -> str:
        request = ReservationIn(checkout_token=token, user_id=user_id, reservations=[{
            "perk_type": "free_shipping_count",
            "period_key": _period_key(fixed_now),
            "vendor_id": vendor_id,
            "chosen_mode": "platform_warehouse",
            "group_subtotal_toman": 1_000,
            "cart_subtotal_toman": 1_000,
            "amount_toman": 0,
            "funded_by": "platform",
        }])
        with SessionLocal() as db:
            barrier.wait(timeout=15)
            try:
                result = reserve_perks(request, db)
                return "reserved" if result["reserved"] else "rejected"
            except HTTPException as exc:
                if exc.status_code == 409 and exc.detail == {"code": "perk_limit_reached"}:
                    return "quota_rejected"
                raise

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(attempt, tokens[0], 10), pool.submit(attempt, tokens[1], 11)]
            outcomes = sorted(future.result(timeout=30) for future in futures)
        assert outcomes == ["quota_rejected", "reserved"]
        with SessionLocal() as db:
            assert db.query(SubscriptionPerkUsage).filter(
                SubscriptionPerkUsage.checkout_token.in_(tokens),
                SubscriptionPerkUsage.status == "reserved",
            ).count() == 1
    finally:
        with SessionLocal() as db:
            db.query(SubscriptionPerkUsage).filter(
                SubscriptionPerkUsage.checkout_token.in_(tokens)
            ).delete(synchronize_session=False)
            db.query(Subscription).filter_by(user_id=user_id).delete(synchronize_session=False)
            if level_id is not None:
                db.query(PlanPerk).filter_by(level_id=level_id).delete(synchronize_session=False)
                db.query(PlanLevel).filter_by(id=level_id).delete(synchronize_session=False)
            db.commit()
