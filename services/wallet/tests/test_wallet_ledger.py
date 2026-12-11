from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.db import Base
from app.ledger import (
    IdempotencyConflict,
    InsufficientBalance,
    InvalidTransaction,
    PostingSpec,
    capture_hold,
    create_hold,
    expire_holds,
    post_txn,
    reconcile_balances,
    release_hold,
)
from app.models import (
    WalletAccount,
    WalletBalance,
    WalletGiftLot,
    WalletHold,
    IdempotencyKey,
    WalletPosting,
    WalletTransaction,
)


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db
        db.rollback()
    engine.dispose()


def fund(session, holder_type, holder_id, bucket, amount, key, *, lot_id=None):
    return post_txn(session, "opening_balance", [
        PostingSpec("system", "opening", "adjustments", -amount),
        PostingSpec(holder_type, holder_id, bucket, amount, lot_id),
    ], key, actor="system:fixture")


def balance(session, holder_type, holder_id, bucket):
    return session.execute(
        select(WalletBalance.balance_toman)
        .join(WalletAccount, WalletAccount.id == WalletBalance.account_id)
        .where(
            WalletAccount.holder_type == holder_type,
            WalletAccount.holder_id == str(holder_id),
            WalletAccount.bucket == bucket,
        )
    ).scalar_one()


def make_gift_lot(session, holder_type, holder_id, amount, expires_at, key):
    account = session.execute(select(WalletAccount).where(
        WalletAccount.holder_type == holder_type,
        WalletAccount.holder_id == str(holder_id),
        WalletAccount.bucket == "gift",
    )).scalar_one_or_none()
    if account is None:
        from app.ledger import ensure_account
        account = ensure_account(session, holder_type, holder_id, "gift")
    lot = WalletGiftLot(account_id=account.id, amount_toman=amount, remaining_toman=0, expires_at=expires_at)
    session.add(lot)
    session.flush()
    fund(session, holder_type, holder_id, "gift", amount, key, lot_id=lot.id)
    return lot


def test_post_txn_is_balanced_and_idempotent(session):
    with session.begin():
        first = fund(session, "customer", "cust-1", "topup", 500, "seed-1")
        replay = fund(session, "customer", "cust-1", "topup", 500, "seed-1")
        assert replay.id == first.id
        assert balance(session, "customer", "cust-1", "topup") == 500
        assert session.scalar(select(func.count()).select_from(WalletTransaction)) == 1
        assert session.scalar(select(func.sum(WalletPosting.amount_toman))) == 0


def test_same_idempotency_key_with_different_body_is_409(session):
    with session.begin():
        fund(session, "customer", "cust-2", "topup", 500, "seed-2")
        with pytest.raises(IdempotencyConflict):
            fund(session, "customer", "cust-2", "topup", 600, "seed-2")


def test_unbalanced_txn_is_rejected_before_it_is_written(session):
    with session.begin():
        with pytest.raises(InvalidTransaction):
            post_txn(session, "bad", [
                PostingSpec("system", "opening", "adjustments", -10),
                PostingSpec("customer", "cust-3", "topup", 9),
            ], "bad-sum")
        assert session.scalar(select(func.count()).select_from(WalletTransaction)) == 0


def test_non_withdrawable_customer_bucket_cannot_become_negative(session):
    with session.begin():
        fund(session, "customer", "cust-no-negative", "topup", 100, "no-negative-seed")
        with pytest.raises(InsufficientBalance):
            post_txn(session, "order_pay", [
                PostingSpec("customer", "cust-no-negative", "topup", -101),
                PostingSpec("system", "order_clearing", "clearing", 101),
            ], "no-negative-spend", actor="system:orders")
        assert balance(session, "customer", "cust-no-negative", "topup") == 100
        assert session.get(IdempotencyKey, "no-negative-spend") is None


def test_hold_spends_gifts_fifo_then_topup_and_refund_and_releases_exact_sources(session):
    holder_id = "cust-order"
    soon = datetime.now(timezone.utc) + timedelta(days=1)
    later = datetime.now(timezone.utc) + timedelta(days=3)
    with session.begin():
        first_lot = make_gift_lot(session, "customer", holder_id, 100, soon, "gift-1")
        second_lot = make_gift_lot(session, "customer", holder_id, 200, later, "gift-2")
        fund(session, "customer", holder_id, "topup", 400, "topup-1")
        fund(session, "customer", holder_id, "refund", 300, "refund-1")
        hold = create_hold(
            session, holder_type="customer", holder_id=holder_id, purpose="order",
            amount_toman=850, idempotency_key="order-hold-1",
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=10), ref_id="order-1",
        )
        assert [(part["bucket"], part["amount_toman"], part["lot_id"]) for part in hold.allocation_json] == [
            ("gift", 100, first_lot.id), ("gift", 200, second_lot.id),
            ("topup", 400, None), ("refund", 150, None),
        ]
        assert balance(session, "customer", holder_id, "gift") == 0
        assert balance(session, "customer", holder_id, "topup") == 0
        assert balance(session, "customer", holder_id, "refund") == 150
        assert session.get(WalletGiftLot, first_lot.id).remaining_toman == 0
        assert session.get(WalletGiftLot, second_lot.id).remaining_toman == 0
        released = release_hold(session, hold.id)
        release_replay = release_hold(session, hold.id)
        assert release_replay.id == released.id
        assert session.get(WalletHold, hold.id).status == "released"
        assert balance(session, "customer", holder_id, "gift") == 300
        assert balance(session, "customer", holder_id, "topup") == 400
        assert balance(session, "customer", holder_id, "refund") == 300
        assert session.get(WalletGiftLot, first_lot.id).remaining_toman == 100
        assert session.get(WalletGiftLot, second_lot.id).remaining_toman == 200
        assert reconcile_balances(session) == []


def test_capture_moves_held_money_to_clearing(session):
    holder_id = "cust-capture"
    with session.begin():
        fund(session, "customer", holder_id, "topup", 500, "capture-seed")
        hold = create_hold(
            session, holder_type="customer", holder_id=holder_id, purpose="order",
            amount_toman=200, idempotency_key="capture-hold",
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
        )
        txn = capture_hold(session, hold.id)
        assert capture_hold(session, hold.id).id == txn.id
        assert txn.kind == "hold_capture"
        assert session.get(WalletHold, hold.id).status == "captured"
        assert balance(session, "customer", holder_id, "topup") == 300
        assert balance(session, "system", f"hold:customer:{holder_id}", "hold") == 0
        assert balance(session, "system", "order_clearing", "clearing") == 200
        assert reconcile_balances(session) == []


def test_expiry_worker_releases_only_due_holds(session):
    holder_id = "cust-expiry"
    with session.begin():
        fund(session, "customer", holder_id, "topup", 250, "expiry-seed")
        hold = create_hold(
            session, holder_type="customer", holder_id=holder_id, purpose="offer",
            amount_toman=100, idempotency_key="expiry-hold",
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
        )
        expired = expire_holds(session, now=datetime.now(timezone.utc) + timedelta(minutes=6))
        assert expire_holds(session, now=datetime.now(timezone.utc) + timedelta(minutes=6)) == 0
        assert expired == 1
        assert session.get(WalletHold, hold.id).status == "expired"
        assert balance(session, "customer", holder_id, "topup") == 250
        assert reconcile_balances(session) == []


def test_reconciliation_reports_discrepancy_without_repairing_it(session):
    with session.begin():
        fund(session, "customer", "cust-reconcile", "topup", 100, "reconcile-seed")
        account = session.execute(select(WalletAccount).where(
            WalletAccount.holder_type == "customer",
            WalletAccount.holder_id == "cust-reconcile",
            WalletAccount.bucket == "topup",
        )).scalar_one()
        session.get(WalletBalance, account.id).balance_toman = 99
        findings = reconcile_balances(session)
        assert findings == [{"account_id": account.id, "balance_toman": 99,
                             "posted_total_toman": 100, "difference_toman": -1}]


def test_withdrawal_hold_uses_only_vendor_or_creator_available_bucket(session):
    holder_id = "vendor-withdraw"
    with session.begin():
        fund(session, "vendor", holder_id, "gift", 100, "withdraw-gift")
        fund(session, "vendor", holder_id, "deposit", 200, "withdraw-deposit")
        fund(session, "vendor", holder_id, "available", 300, "withdraw-available")
        hold = create_hold(
            session, holder_type="vendor", holder_id=holder_id, purpose="withdrawal",
            amount_toman=250, idempotency_key="withdraw-only-available",
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
        )
        assert [(part["bucket"], part["amount_toman"]) for part in hold.allocation_json] == [("available", 250)]
        assert balance(session, "vendor", holder_id, "available") == 50
        assert balance(session, "vendor", holder_id, "deposit") == 200
        assert balance(session, "vendor", holder_id, "gift") == 100


def test_hold_idempotency_replays_and_conflicts_on_changed_body(session):
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=5)
    with session.begin():
        fund(session, "customer", "cust-idem-hold", "topup", 500, "idem-hold-seed")
        first = create_hold(
            session, holder_type="customer", holder_id="cust-idem-hold", purpose="order",
            amount_toman=200, idempotency_key="idem-hold", expires_at=expires_at,
        )
        replay = create_hold(
            session, holder_type="customer", holder_id="cust-idem-hold", purpose="order",
            amount_toman=200, idempotency_key="idem-hold", expires_at=expires_at,
        )
        assert replay.id == first.id
        assert session.scalar(select(func.count()).select_from(WalletTransaction)) == 2
        with pytest.raises(IdempotencyConflict):
            create_hold(
                session, holder_type="customer", holder_id="cust-idem-hold", purpose="order",
                amount_toman=150, idempotency_key="idem-hold", expires_at=expires_at,
            )


def test_failed_hold_is_atomic_when_caller_handles_insufficient_balance(session):
    with session.begin():
        fund(session, "customer", "cust-failed-hold", "topup", 100, "failed-hold-seed")
    with session.begin():
        with pytest.raises(InsufficientBalance):
            create_hold(
                session, holder_type="customer", holder_id="cust-failed-hold", purpose="order",
                amount_toman=200, idempotency_key="failed-hold",
                expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
            )
        assert session.scalar(
            select(func.count()).select_from(IdempotencyKey).where(IdempotencyKey.key.like("hold:create:%"))
        ) == 0
        assert session.scalar(select(func.count()).select_from(WalletTransaction)) == 1
        assert balance(session, "customer", "cust-failed-hold", "topup") == 100
