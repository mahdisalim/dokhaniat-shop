from datetime import datetime, time, timedelta, timezone

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.gifts import (
    GiftError,
    TEHRAN,
    active_campaigns_for_holder,
    create_campaign,
    decide_manual_grant,
    evaluate_topup_gifts,
    expire_gift_lots,
    request_manual_grant,
)
from app.db import Base
from app.ledger import PostingSpec, ensure_account, post_txn
from app.models import (
    WalletAccount,
    WalletBalance,
    WalletGiftCampaign,
    WalletGiftEvent,
    WalletGiftGrant,
    WalletGiftLot,
    WalletPosting,
    WalletTransaction,
)

NOW = datetime(2026, 12, 11, 12, tzinfo=timezone.utc)


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db
        db.rollback()
    engine.dispose()


def campaign(session, *, trigger="topup_bonus", holder_types=None, **values):
    row = WalletGiftCampaign(
        name_fa="کمپین آزمایشی",
        holder_types=holder_types or ["customer"],
        trigger=trigger,
        fixed_amount=values.pop("fixed_amount", 100),
        starts_at=values.pop("starts_at", NOW - timedelta(days=1)),
        ends_at=values.pop("ends_at", NOW + timedelta(days=1)),
        active=values.pop("active", True),
        created_by="admin-1",
        spent_toman=0,
        **values,
    )
    session.add(row)
    session.flush()
    return row


def gift_balance(session, holder_type, holder_id):
    return int(session.scalar(
        select(WalletBalance.balance_toman)
        .join(WalletAccount, WalletAccount.id == WalletBalance.account_id)
        .where(WalletAccount.holder_type == holder_type,
               WalletAccount.holder_id == str(holder_id),
               WalletAccount.bucket == "gift")
    ) or 0)


def test_topup_gift_is_idempotent_and_posts_one_balanced_transaction(session, monkeypatch):
    monkeypatch.setattr(settings, "feature_wallet", True)
    monkeypatch.setattr(settings, "feature_wallet_gifts", True)
    row = campaign(session, total_budget_toman=200, gift_valid_days=5)
    now = datetime(2026, 12, 11, 12, tzinfo=timezone.utc)

    first = evaluate_topup_gifts(session, holder_type="customer", holder_id=73,
                                 payment_id=901, amount_toman=1000, now=now)
    replay = evaluate_topup_gifts(session, holder_type="customer", holder_id=73,
                                  payment_id=901, amount_toman=1000, now=now)

    assert first == {"gifted_toman": 100, "campaign_count": 1, "transaction_id": first["transaction_id"]}
    assert replay == first
    assert gift_balance(session, "customer", 73) == 100
    assert row.spent_toman == 100
    assert session.scalar(select(func.count()).select_from(WalletTransaction)
                          .where(WalletTransaction.idempotency_key == "gift:901")) == 1
    assert session.scalar(select(func.sum(WalletPosting.amount_toman))) == 0
    grant = session.scalar(select(WalletGiftGrant).where(WalletGiftGrant.source_ref == "901"))
    assert grant and grant.transaction_id == first["transaction_id"]
    actual_expiry = grant.expires_at
    if actual_expiry.tzinfo is None:  # SQLite drops timezone metadata for DateTime(timezone=True).
        actual_expiry = actual_expiry.replace(tzinfo=timezone.utc)
    assert actual_expiry == now + timedelta(days=5)


def test_topup_gift_uses_inclusive_tehran_date_window_and_does_not_replay_outside_it(session, monkeypatch):
    monkeypatch.setattr(settings, "feature_wallet", True)
    monkeypatch.setattr(settings, "feature_wallet_gifts", True)
    tehran = timezone(timedelta(hours=3, minutes=30))
    starts = datetime(2026, 12, 11, 0, 0, tzinfo=tehran).astimezone(timezone.utc)
    ends = datetime(2026, 12, 12, 0, 0, tzinfo=tehran).astimezone(timezone.utc)
    campaign(session, starts_at=starts, ends_at=ends)

    before = evaluate_topup_gifts(session, holder_type="customer", holder_id=73,
                                  payment_id=902, amount_toman=1000, now=starts - timedelta(microseconds=1))
    replay = evaluate_topup_gifts(session, holder_type="customer", holder_id=73,
                                  payment_id=902, amount_toman=1000, now=ends - timedelta(microseconds=1))
    during = evaluate_topup_gifts(session, holder_type="customer", holder_id=73,
                                  payment_id=903, amount_toman=1000, now=ends - timedelta(microseconds=1))
    after = evaluate_topup_gifts(session, holder_type="customer", holder_id=73,
                                 payment_id=904, amount_toman=1000, now=ends)

    assert before["gifted_toman"] == 0
    assert replay["gifted_toman"] == 0
    assert during["gifted_toman"] == 100
    assert after["gifted_toman"] == 0
    assert gift_balance(session, "customer", 73) == 100
    assert session.get(WalletGiftEvent, "gift:902").amount_toman == 0


def test_topup_caps_per_holder_and_campaign_budget_are_enforced(session, monkeypatch):
    monkeypatch.setattr(settings, "feature_wallet", True)
    monkeypatch.setattr(settings, "feature_wallet_gifts", True)
    row = campaign(session, max_bonus_per_holder=130, total_budget_toman=150)
    now = datetime(2026, 12, 11, 12, tzinfo=timezone.utc)

    first = evaluate_topup_gifts(session, holder_type="customer", holder_id=73,
                                 payment_id=910, amount_toman=1000, now=now)
    second = evaluate_topup_gifts(session, holder_type="customer", holder_id=73,
                                  payment_id=911, amount_toman=1000, now=now)
    third = evaluate_topup_gifts(session, holder_type="customer", holder_id=74,
                                 payment_id=912, amount_toman=1000, now=now)

    assert [first["gifted_toman"], second["gifted_toman"], third["gifted_toman"]] == [100, 30, 20]
    assert row.spent_toman == 150
    assert gift_balance(session, "customer", 73) == 130
    assert gift_balance(session, "customer", 74) == 20


def test_campaign_target_type_is_honored_for_vendor_and_customer(session, monkeypatch):
    monkeypatch.setattr(settings, "feature_wallet", True)
    monkeypatch.setattr(settings, "feature_wallet_gifts", True)
    campaign(session, holder_types=["customer"])
    vendor_campaign = campaign(session, holder_types=["vendor"], fixed_amount=40)
    now = datetime(2026, 12, 11, 12, tzinfo=timezone.utc)

    customer_target = evaluate_topup_gifts(session, holder_type="customer", holder_id=73,
                                           payment_id=920, amount_toman=1000, now=now)
    vendor_target = evaluate_topup_gifts(session, holder_type="vendor", holder_id="v-8",
                                         payment_id=921, amount_toman=1000, now=now)

    assert customer_target["gifted_toman"] == 100
    assert vendor_target["gifted_toman"] == 40
    assert gift_balance(session, "customer", 73) == 100
    assert gift_balance(session, "vendor", "v-8") == 40
    assert vendor_campaign.spent_toman == 40
    assert active_campaigns_for_holder(session, "vendor", now=now)
    assert not active_campaigns_for_holder(session, "creator", now=now)


def test_manual_grant_maker_checker_reserves_limits_and_requires_another_admin(session, monkeypatch):
    monkeypatch.setattr(settings, "feature_wallet", True)
    monkeypatch.setattr(settings, "feature_wallet_gifts", True)
    monkeypatch.setattr(settings, "maker_checker_enabled", True)
    row = campaign(session, trigger="manual_grant", fixed_amount=50,
                   max_bonus_per_holder=50, total_budget_toman=70)
    now = datetime(2026, 12, 11, 12, tzinfo=timezone.utc)

    grant = request_manual_grant(session, campaign_id=row.id, holder_type="customer", holder_id="73",
                                 request_key="manual-unique-01", actor="maker-1", now=now)
    replay = request_manual_grant(session, campaign_id=row.id, holder_type="customer", holder_id="73",
                                  request_key="manual-unique-01", actor="maker-1", now=now)
    assert grant.id == replay.id
    assert grant.status == "proposed"
    assert gift_balance(session, "customer", 73) == 0
    with pytest.raises(GiftError, match="فرد دیگری"):
        decide_manual_grant(session, grant_id=grant.id, status="approved", reason_fa="", actor="maker-1")

    approved = decide_manual_grant(session, grant_id=grant.id, status="approved", reason_fa="", actor="checker-2")
    assert approved.status == "credited"
    assert approved.approved_by == "checker-2"
    assert gift_balance(session, "customer", 73) == 50
    assert row.spent_toman == 50
    with pytest.raises(GiftError, match="سقف هدیه"):
        request_manual_grant(session, campaign_id=row.id, holder_type="customer", holder_id="73",
                             request_key="manual-unique-02", actor="maker-1", now=now)


def test_manual_grant_is_credited_immediately_when_checker_is_disabled(session, monkeypatch):
    monkeypatch.setattr(settings, "feature_wallet", True)
    monkeypatch.setattr(settings, "feature_wallet_gifts", True)
    monkeypatch.setattr(settings, "maker_checker_enabled", False)
    row = campaign(session, trigger="manual_grant", holder_types=["creator"], fixed_amount=65)

    grant = request_manual_grant(session, campaign_id=row.id, holder_type="creator", holder_id="creator-12",
                                 request_key="manual-unique-03", actor="admin-1", now=NOW)

    assert grant.status == "credited"
    assert gift_balance(session, "creator", "creator-12") == 65
    assert row.spent_toman == 65


def test_gift_expiry_runs_after_tehran_eight_and_posts_once_without_negative_balance(session):
    local_now = datetime.now(TEHRAN)
    expiry_at = (local_now - timedelta(days=1)).astimezone(timezone.utc)
    account = ensure_account(session, "customer", "73", "gift")
    lot = WalletGiftLot(account_id=account.id, amount_toman=100, remaining_toman=0,
                       expires_at=expiry_at)
    session.add(lot)
    session.flush()
    post_txn(session, "gift_grant", [
        PostingSpec("customer", "73", "gift", 100, lot.id),
        PostingSpec("system", "promo_expense", "clearing", -100),
    ], "gift-seed-expiry", actor="system:test")
    before_eight = local_now.replace(hour=7, minute=59, second=0, microsecond=0).astimezone(timezone.utc)
    after_eight = local_now.replace(hour=8, minute=0, second=0, microsecond=0).astimezone(timezone.utc)

    assert expire_gift_lots(session, now=before_eight) == 0
    assert gift_balance(session, "customer", "73") == 100
    assert expire_gift_lots(session, now=after_eight) == 1
    assert expire_gift_lots(session, now=after_eight + timedelta(minutes=1)) == 0
    assert gift_balance(session, "customer", "73") == 0
    assert session.get(WalletGiftLot, lot.id).remaining_toman == 0
    assert session.scalar(select(func.count()).select_from(WalletTransaction)
                          .where(WalletTransaction.kind == "gift_expire")) == 1
    assert session.scalar(select(func.sum(WalletPosting.amount_toman))) == 0


def test_campaign_dates_are_stored_at_tehran_day_boundaries(session):
    created = create_campaign(session, actor="admin-9", values={
        "name_fa": "هدیهٔ زمستانی",
        "holder_types": ["customer", "vendor"],
        "trigger": "topup_bonus",
        "bonus_bp": 500,
        "min_topup_toman": 1000,
        "starts_on": "2026-12-11",
        "ends_on": "2026-12-12",
        "active": False,
    })
    tehran = timezone(timedelta(hours=3, minutes=30))
    assert created.starts_at == datetime(2026, 12, 10, 20, 30, tzinfo=timezone.utc)
    assert created.ends_at == datetime(2026, 12, 12, 20, 30, tzinfo=timezone.utc)
    assert created.holder_types == ["customer", "vendor"]
