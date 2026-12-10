from datetime import datetime, timedelta, timezone
from app.points import core, engine
from app.points.models import ClubAccount, ClubBatch, ClubLedger, ClubOrderSync, ClubSettings, ClubTier


def test_points_for_uses_integer_math_and_caps():
    assert core.points_for(25_999, 10_000, 2) == 4
    assert core.points_for(25_999, 10_000, 2, cap=3) == 3
    assert core.points_for(25_999, 0, 2) == 0


def test_fifo_uses_earliest_expiring_batch_and_never_goes_negative(db):
    now = datetime.now(timezone.utc)
    db.add_all([ClubAccount(user_id=8, balance_cache=30),
                ClubBatch(user_id=8, points_total=20, points_left=20, status="available", channel="retail",
                          vendor_order_id=101, earned_at=now, finalize_at=now, expires_at=now + timedelta(days=2)),
                ClubBatch(user_id=8, points_total=10, points_left=10, status="available", channel="wholesale",
                          vendor_order_id=102, earned_at=now, finalize_at=now, expires_at=now + timedelta(days=5))])
    db.flush()
    rows = core.fifo_take(db, 8, 24, reference="purchase:1", now=now)
    assert [amount for _, amount in rows] == [20, 4]
    assert core.balance(db, 8, now) == 6
    try:
        core.fifo_take(db, 8, 7, reference="purchase:2", now=now)
    except ValueError:
        pass
    else:
        raise AssertionError("overspending should fail")
    assert core.balance(db, 8, now) == 6
    assert db.query(ClubLedger).filter_by(kind="spend").count() == 2
    assert core.fifo_take(db, 8, 24, reference="purchase:1", now=now) == []


def order(touched="2026-12-10T00:00:00+00:00", *, channel="retail", returns=None):
    return {"order_id": 55, "user_id": 9, "channel": channel, "status": "delivered", "discount_toman": 0,
            "touched_at": touched, "returns": returns or [], "vendor_orders": []}


def vendor_order(channel="retail", *, self_dealing=False):
    return {"id": 71, "channel": channel, "status": "delivered", "self_dealing": self_dealing,
            "delivered_at": "2026-12-01T00:00:00+00:00", "items": [
                {"id": 1, "unit_price_toman": 40_000, "qty": 1},
                {"id": 2, "unit_price_toman": 60_000, "qty": 1}]}


def test_order_award_is_pending_idempotent_and_uses_shared_wallet(db):
    cfg = ClubSettings(id=1, enabled=True, earn_every_toman=10_000, earn_points=1,
                       return_window_days=7, expiry_days=90, b2b_points_enabled=True,
                       b2b_toman_per_point=20_000)
    db.add(cfg)
    record = order()
    vo = vendor_order()
    assert engine.process_order(db, record, vo, cfg) is True
    assert engine.process_order(db, record, vo, cfg) is False
    batch = db.query(ClubBatch).one()
    assert batch.points_total == 10 and batch.status == "pending"
    assert db.query(ClubLedger).filter_by(kind="earn_pending").count() == 1
    assert engine.finalize_due(db, cfg, batch.finalize_at + timedelta(seconds=1)) == 1
    assert core.balance(db, 9) == 10
    record2 = order("2026-12-11T00:00:00+00:00", channel="wholesale")
    vo2 = vendor_order("wholesale")
    vo2["id"] = 72
    vo2["items"] = [{"id": 3, "unit_price_toman": 100_000, "qty": 1}]
    assert engine.process_order(db, record2, vo2, cfg) is True
    assert db.query(ClubBatch).filter_by(vendor_order_id=72).one().points_total == 5
    assert db.query(ClubAccount).filter_by(user_id=9).one().balance_cache == 10
    assert engine.finalize_due(db, cfg, datetime.now(timezone.utc) + timedelta(days=40)) == 1
    assert core.balance(db, 9) == 15


def test_partial_return_reduces_pending_award_and_self_dealing_never_awards(db):
    cfg = ClubSettings(id=1, enabled=True, earn_every_toman=10_000, earn_points=1,
                       return_window_days=7, expiry_days=90, b2b_points_enabled=False)
    db.add(cfg)
    record = order()
    vo = vendor_order()
    engine.process_order(db, record, vo, cfg)
    updated = order("2026-12-12T00:00:00+00:00", returns=[{"vendor_order_id": 71, "status": "approved",
        "items": [{"order_item_id": 1, "qty": 1, "unit_price_toman": 40_000}]}])
    engine.process_order(db, updated, vo, cfg)
    batch = db.query(ClubBatch).filter_by(vendor_order_id=71).one()
    assert batch.points_total == 6
    assert engine.finalize_due(db, cfg, batch.finalize_at + timedelta(seconds=1)) == 1
    assert core.balance(db, 9) == 6
    bad = order("2026-12-13T00:00:00+00:00")
    other = vendor_order(self_dealing=True)
    other["id"] = 99
    assert engine.process_order(db, bad, other, cfg) is True
    assert db.query(ClubBatch).filter_by(vendor_order_id=99).count() == 0


def test_expiry_writes_one_negative_ledger_row_and_keeps_wallet_zero(db):
    now = datetime.now(timezone.utc)
    db.add(ClubAccount(user_id=12, balance_cache=4))
    db.add(ClubBatch(user_id=12, points_total=4, points_left=4, status="available", channel="retail",
                     vendor_order_id=120, earned_at=now - timedelta(days=40), finalize_at=now - timedelta(days=40),
                     expires_at=now - timedelta(seconds=1)))
    db.flush()
    assert core.expire_due(db, now) == 1
    assert core.balance(db, 12, now) == 0
    row = db.query(ClubLedger).filter_by(kind="expire", ref_id=db.query(ClubBatch).filter_by(vendor_order_id=120).one().id).one()
    assert row.points == -4
    assert db.query(ClubAccount).filter_by(user_id=12).one().balance_cache == 0


def test_retail_tier_recalculation_uses_finalized_spend_and_multiplier(db):
    now = datetime(2026, 12, 10, tzinfo=timezone.utc)
    cfg = ClubSettings(id=1, enabled=True, tiers_enabled=True, tier_window_days=30,
                       return_window_days=7, earn_every_toman=10_000, earn_points=1)
    account = ClubAccount(user_id=21, balance_cache=0)
    tier = ClubTier(id=3, name_fa="مشتری ویژه", min_spend_toman=100_000,
                    earn_multiplier_percent=150, active=True)
    db.add_all([cfg, account, tier,
        ClubOrderSync(vendor_order_id=210, order_id=20, user_id=21, eligible_base_toman=120_000),
        ClubBatch(user_id=21, points_total=1, points_left=1, status="available", channel="retail",
                  vendor_order_id=210, earned_at=now - timedelta(days=8),
                  finalize_at=now - timedelta(days=1), expires_at=None)])
    db.flush()

    assert engine.recalculate_retail_tiers(db, cfg, now) == 1
    assert db.get(ClubAccount, 21).tier_id == 3

    record = order("2026-12-10T00:00:00+00:00")
    record["user_id"] = 21
    vo = vendor_order()
    vo["id"] = 211
    vo["delivered_at"] = now.isoformat()
    vo["items"] = [{"id": 8, "unit_price_toman": 20_000, "qty": 1}]
    engine.process_order(db, record, vo, cfg)
    assert db.query(ClubBatch).filter_by(vendor_order_id=211).one().points_total == 3


def test_disabled_tiers_never_apply_saved_multiplier(db):
    cfg = ClubSettings(id=1, enabled=True, tiers_enabled=False, tier_window_days=0,
                       earn_every_toman=10_000, earn_points=1)
    db.add_all([cfg, ClubAccount(user_id=22, tier_id=4),
        ClubTier(id=4, name_fa="سطح غیرفعال", min_spend_toman=0,
                 earn_multiplier_percent=250, active=True)])
    db.flush()
    record = order()
    record["user_id"] = 22
    vo = vendor_order()
    vo["id"] = 220
    engine.process_order(db, record, vo, cfg)
    assert db.query(ClubBatch).filter_by(vendor_order_id=220).one().points_total == 10
