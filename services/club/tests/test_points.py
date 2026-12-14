import json
from datetime import datetime, timedelta, timezone
from app.points import core, engine
from app.points.models import (ClubAccount, ClubBatch, ClubLedger, ClubOrderSync, ClubSettings, ClubTier,
                               SubscriptionPerkUsage)
from app.subscriptions import bind_reservations_from_feed
from app.worker import _cursor_max, _rewind_cursor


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


def test_credit_is_spendable_idempotent_and_reversal_tracks_shortfall(db):
    now = datetime.now(timezone.utc)
    batch = core.credit(db, 81, 5, "mission", "mission", 900, expires_days=30, now=now)
    assert batch is not None
    assert core.balance(db, 81, now) == 5
    assert db.query(ClubAccount).filter_by(user_id=81).one().balance_cache == 5
    assert core.credit(db, 81, 5, "mission", "mission", 900, expires_days=30, now=now).id == batch.id
    assert db.query(ClubBatch).filter_by(user_id=81).count() == 1
    assert core.fifo_take(db, 81, 3, reference="mission-reward", now=now) == [(batch.id, 3)]
    assert core.reverse_batch(db, 81, batch, 5, kind="reverse", ref_type="mission-reversal",
                              ref_id=900, now=now) == 2
    db.flush()
    assert core.balance(db, 81, now) == 0
    assert batch.points_left == 0 and batch.shortfall_points == 3 and batch.status == "reversed"
    assert db.query(ClubAccount).filter_by(user_id=81).one().balance_cache == 0
    assert db.query(ClubLedger).filter_by(kind="reverse", ref_id=900).one().points == -5


def test_admin_adjust_ledger_debits_preserve_wallet_invariant(db):
    now = datetime.now(timezone.utc)
    core.credit(db, 82, 25, "adjust", "admin_adjust:test", 0, now=now)
    core.fifo_take(db, 82, 6, reference="manual-adjust", now=now, ledger_kind="adjust",
                   actor="admin", note="اصلاح دستی")
    account = db.query(ClubAccount).filter_by(user_id=82).one()
    available = sum(int(row.points_left) for row in db.query(ClubBatch).filter_by(
        user_id=82, status="available").all())
    assert available == core.balance(db, 82, now) == account.balance_cache == 19
    assert db.query(ClubLedger).filter_by(kind="adjust", points=-6).one().actor == "admin"


def test_reversing_pending_batch_does_not_finalize_or_create_shortfall(db):
    now = datetime.now(timezone.utc)
    batch = ClubBatch(user_id=83, points_total=12, points_left=0, status="pending", channel="retail",
                      vendor_order_id=830, earned_at=now, finalize_at=now + timedelta(days=1))
    db.add(batch)
    db.flush()
    assert core.reverse_batch(db, 83, batch, 12, kind="reverse", ref_type="admin_reverse", ref_id=830,
                              now=now) == 0
    assert batch.status == "reversed" and batch.shortfall_points == 0


def test_wholesale_quote_uses_b2b_quote_switch_and_tier_multiplier(db):
    cfg = ClubSettings(id=1, enabled=True, earn_every_toman=10_000, earn_points=1,
                       b2b_points_enabled=True, b2b_toman_per_point=20_000,
                       b2b_quote_earn=False, tiers_enabled=True, tier_window_days=30)
    tier = ClubTier(name_fa="رده آزمایشی", earn_multiplier_percent=200, active=True)
    db.add_all([cfg, tier])
    db.flush()
    db.add(ClubAccount(user_id=19, balance_cache=0, tier_id=tier.id))
    db.flush()
    record = order(channel="wholesale")
    record["user_id"] = 19
    record["quote_id"] = 44
    vo = vendor_order("wholesale")
    vo["items"] = [{"id": 8, "unit_price_toman": 100_000, "qty": 1}]
    assert engine.process_order(db, record, vo, cfg)
    assert db.query(ClubBatch).filter_by(vendor_order_id=71).count() == 0
    db.query(ClubLedger).delete()
    db.query(ClubOrderSync).delete()
    cfg.b2b_quote_earn = True
    record["touched_at"] = "2026-12-11T00:00:00+00:00"
    vo["id"] = 72
    assert engine.process_order(db, record, vo, cfg)
    second = db.query(ClubBatch).filter_by(vendor_order_id=72).one()
    assert second.points_total == 10


def test_feed_cursor_rewind_is_bounded_and_high_water_never_moves_back():
    high_water = "2026-12-10T12:05:00+00:00|87"
    replay_from = _rewind_cursor(high_water, 300)
    assert replay_from == "2026-12-10T12:00:00+00:00|0"
    assert _cursor_max(high_water, replay_from) == high_water
    assert _cursor_max(replay_from, "2026-12-10T12:06:00+00:00|1") == "2026-12-10T12:06:00+00:00|1"


def test_feed_recovers_reserved_perks_after_checkout_bind_failure(db):
    now = datetime.now(timezone.utc)
    db.add(SubscriptionPerkUsage(subscription_id=1, user_id=25, perk_type="free_shipping_count",
        period_key="1405-09", vendor_id=4, checkout_token="recovery-token", amount_toman=80,
        status="reserved", reserved_until=now + timedelta(minutes=10)))
    db.flush()
    recovered = bind_reservations_from_feed(db, {
        "order_id": 90,
        "club_snapshot": json.dumps({"checkout_token": "recovery-token"}),
        "vendor_orders": [{"id": 901, "vendor_id": 4}],
    })
    usage = db.query(SubscriptionPerkUsage).one()
    assert recovered == 1
    assert usage.order_id == 90 and usage.vendor_order_id == 901 and usage.status == "consumed"


def order(touched="2026-12-10T00:00:00+00:00", *, channel="retail", returns=None):
    return {"order_id": 55, "user_id": 9, "channel": channel, "status": "delivered", "discount_toman": 0,
            "touched_at": touched, "returns": returns or [], "vendor_orders": []}


def vendor_order(channel="retail", *, self_dealing=False):
    return {"id": 71, "channel": channel, "status": "delivered", "self_dealing": self_dealing,
            "delivered_at": "2026-12-01T00:00:00+00:00", "items": [
                {"id": 1, "unit_price_toman": 40_000, "qty": 1},
                {"id": 2, "unit_price_toman": 60_000, "qty": 1}]}


def test_order_award_is_pending_idempotent_and_uses_shared_wallet(db):
    now = datetime.now(timezone.utc)
    cfg = ClubSettings(id=1, enabled=True, earn_every_toman=10_000, earn_points=1,
                       return_window_days=7, expiry_days=90, b2b_points_enabled=True,
                       b2b_toman_per_point=20_000)
    db.add(cfg)
    record = order(now.isoformat())
    vo = vendor_order()
    vo["delivered_at"] = now.isoformat()
    assert engine.process_order(db, record, vo, cfg) is True
    assert engine.process_order(db, record, vo, cfg) is False
    batch = db.query(ClubBatch).one()
    assert batch.points_total == 10 and batch.status == "pending"
    assert db.query(ClubLedger).filter_by(kind="earn_pending").count() == 1
    assert engine.finalize_due(db, cfg, batch.finalize_at + timedelta(seconds=1)) == 1
    assert core.balance(db, 9, now) == 10
    second_award_at = now + timedelta(days=1)
    record2 = order(second_award_at.isoformat(), channel="wholesale")
    vo2 = vendor_order("wholesale")
    vo2["delivered_at"] = second_award_at.isoformat()
    vo2["id"] = 72
    vo2["items"] = [{"id": 3, "unit_price_toman": 100_000, "qty": 1}]
    assert engine.process_order(db, record2, vo2, cfg) is True
    assert db.query(ClubBatch).filter_by(vendor_order_id=72).one().points_total == 5
    assert db.query(ClubAccount).filter_by(user_id=9).one().balance_cache == 10
    after_second_award = second_award_at + timedelta(days=40)
    assert engine.finalize_due(db, cfg, after_second_award) == 1
    assert core.balance(db, 9, after_second_award) == 15


def test_partial_return_reduces_pending_award_and_self_dealing_never_awards(db):
    now = datetime.now(timezone.utc)
    cfg = ClubSettings(id=1, enabled=True, earn_every_toman=10_000, earn_points=1,
                       return_window_days=7, expiry_days=90, b2b_points_enabled=False)
    db.add(cfg)
    record = order(now.isoformat())
    vo = vendor_order()
    vo["delivered_at"] = now.isoformat()
    engine.process_order(db, record, vo, cfg)
    updated = order((now + timedelta(days=1)).isoformat(), returns=[{"vendor_order_id": 71, "status": "approved",
        "items": [{"order_item_id": 1, "qty": 1, "unit_price_toman": 40_000}]}])
    engine.process_order(db, updated, vo, cfg)
    batch = db.query(ClubBatch).filter_by(vendor_order_id=71).one()
    assert batch.points_total == 6
    assert engine.finalize_due(db, cfg, batch.finalize_at + timedelta(seconds=1)) == 1
    assert core.balance(db, 9, now + timedelta(days=8)) == 6
    bad = order((now + timedelta(days=2)).isoformat())
    other = vendor_order(self_dealing=True)
    other["delivered_at"] = (now + timedelta(days=2)).isoformat()
    other["id"] = 99
    assert engine.process_order(db, bad, other, cfg) is True
    assert db.query(ClubBatch).filter_by(vendor_order_id=99).count() == 0


def test_wholesale_spend_projection_only_counts_delivered_net_orders(db):
    cfg = ClubSettings(id=1, enabled=True, b2b_points_enabled=False,
                       earn_on_quote_orders=False, b2b_quote_earn=False)
    db.add(cfg)
    record = order(channel="wholesale")
    record["quote_id"] = 1
    record["returns"] = [{"vendor_order_id": 71, "status": "approved",
                          "items": [{"order_item_id": 1, "qty": 1, "unit_price_toman": 40_000}]}]
    vo = vendor_order("wholesale")
    assert engine.process_order(db, record, vo, cfg)
    sync = db.query(ClubOrderSync).filter_by(vendor_order_id=71).one()
    assert sync.eligible_base_toman == 60_000
    assert sync.eligible_at == datetime(2026, 12, 1, tzinfo=timezone.utc)

    record2 = order("2026-12-11T00:00:00+00:00", channel="wholesale")
    vo2 = vendor_order("wholesale")
    vo2.update(id=72, status="cancelled", delivered_at=None)
    assert engine.process_order(db, record2, vo2, cfg)
    cancelled = db.query(ClubOrderSync).filter_by(vendor_order_id=72).one()
    assert cancelled.eligible_base_toman == 0 and cancelled.eligible_at is None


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
    account_ids = [row.user_id for row in db.query(ClubAccount).all()]
    for user_id in account_ids:
        rows = db.query(ClubBatch).filter_by(user_id=user_id, status="available").all()
        assert sum(int(row.points_left) for row in rows) == core.balance(db, user_id, now)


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
    assert db.get(ClubAccount, ("customer", 21)).tier_id == 3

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
