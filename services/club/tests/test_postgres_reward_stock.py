"""PostgreSQL stock reservation regression for redemptions by different users."""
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
from app.points import core, rewards_api
from app.points.models import (
    ClubAccount,
    ClubBatch,
    ClubLedger,
    ClubReward,
    ClubRewardPurchase,
    ClubSettings,
)
from app.points.rewards_api import RedeemBody, redeem_reward

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_POSTGRES_PERK_TESTS") != "1",
    reason="requires the dedicated migrated PostgreSQL CI database",
)


def test_postgres_reward_stock_is_reserved_once_across_distinct_accounts(monkeypatch):
    suffix = uuid.uuid4().hex
    users = [1_600_000_000 + int(suffix[:6], 16), 1_600_000_000 + int(suffix[6:12], 16)]
    now = datetime.now(timezone.utc)
    reward_id = None
    settings_created = False
    original_enabled = False

    with SessionLocal() as db:
        cfg = db.get(ClubSettings, 1)
        if cfg is None:
            cfg = ClubSettings(id=1, enabled=True)
            db.add(cfg)
            settings_created = True
        else:
            original_enabled = bool(cfg.enabled)
            cfg.enabled = True
        reward = ClubReward(title_fa="جایزهٔ آزمون", points_cost=10, discount_kind="fixed",
                            discount_value=1, code_valid_days=1, channel_scope="all",
                            active=True, stock_total=1)
        db.add(reward)
        db.flush()
        reward_id = reward.id
        for index, user_id in enumerate(users):
            db.add(ClubAccount(user_id=user_id, balance_cache=20))
            db.add(ClubBatch(user_id=user_id, points_total=20, points_left=20,
                             status="available", channel="retail", source_kind="test",
                             earned_at=now, finalize_at=now, expires_at=now + timedelta(days=30)))
        db.commit()

    def fake_issue_code(db, purchase, _reward, _cfg, _now):
        snapshot = json.loads(purchase.snapshot_json or "{}")
        snapshot["code"] = f"TEST{purchase.id}"
        purchase.snapshot_json = json.dumps(snapshot)
        purchase.discount_code_id = purchase.id
        purchase.status = "issued"
        db.commit()
        return rewards_api._purchase_result(purchase)

    monkeypatch.setattr(rewards_api, "_issue_code", fake_issue_code)
    barrier = Barrier(2)

    def redeem(index: int):
        user_id = users[index]
        with SessionLocal() as db:
            barrier.wait(timeout=15)
            try:
                result = redeem_reward(int(reward_id), RedeemBody(
                    idempotency_key=f"race-{suffix}-user-{index}", channel="retail",
                ), user_id, db)
                return "issued", user_id, result
            except HTTPException as exc:
                db.rollback()
                detail = exc.detail if isinstance(exc.detail, dict) else {}
                return "rejected", user_id, exc.status_code, detail.get("code")

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = [future.result(timeout=30) for future in [pool.submit(redeem, 0), pool.submit(redeem, 1)]]
        issued = [item for item in outcomes if item[0] == "issued"]
        rejected = [item for item in outcomes if item[0] == "rejected"]
        assert len(issued) == 1
        assert len(rejected) == 1
        assert rejected[0][0] == "rejected" and rejected[0][2:] == (409, "reward_out_of_stock")
        winner_id = issued[0][1]
        loser_id = rejected[0][1]
        assert winner_id != loser_id

        with SessionLocal() as db:
            purchases = db.query(ClubRewardPurchase).filter_by(reward_id=reward_id).all()
            assert len(purchases) == 1 and purchases[0].status == "issued"
            assert core.balance(db, winner_id) == 10
            assert core.balance(db, loser_id) == 20
            assert db.query(ClubLedger).filter_by(user_id=winner_id, kind="spend").count() == 1
            assert db.query(ClubLedger).filter_by(user_id=loser_id, kind="spend").count() == 0
    finally:
        with SessionLocal() as db:
            if reward_id is not None:
                db.query(ClubRewardPurchase).filter_by(reward_id=reward_id).delete(synchronize_session=False)
            db.query(ClubLedger).filter(ClubLedger.user_id.in_(users)).delete(synchronize_session=False)
            db.query(ClubBatch).filter(ClubBatch.user_id.in_(users)).delete(synchronize_session=False)
            db.query(ClubAccount).filter(ClubAccount.user_id.in_(users)).delete(synchronize_session=False)
            if reward_id is not None:
                db.query(ClubReward).filter_by(id=reward_id).delete(synchronize_session=False)
            cfg = db.get(ClubSettings, 1)
            if cfg is not None:
                if settings_created:
                    db.delete(cfg)
                else:
                    cfg.enabled = original_enabled
            db.commit()
