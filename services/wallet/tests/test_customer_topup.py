from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app import finance_api
from app.config import settings
from app.db import Base
from app.ledger import IdempotencyConflict, PostingSpec, ensure_account, post_txn
from app.models import WalletAccount, WalletBalance, WalletGiftLot, WalletPosting, WalletTransaction


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db
        db.rollback()
    engine.dispose()


def _fund(session, holder_id: str, bucket: str, amount: int, key: str) -> None:
    post_txn(session, "opening_balance", [
        PostingSpec("system", "opening", "adjustments", -amount),
        PostingSpec("customer", holder_id, bucket, amount),
    ], key, actor="system:test")


def _set_topup_config(monkeypatch, *, minimum=100, maximum=500, ceiling=1000, unlimited=False):
    monkeypatch.setattr(settings, "feature_wallet", True)
    monkeypatch.setattr(settings, "feature_wallet_customer_topup", True)
    monkeypatch.setattr(settings, "topup_unlimited", unlimited)
    monkeypatch.setattr(settings, "topup_min_toman", minimum)
    monkeypatch.setattr(settings, "topup_max_toman", maximum)
    monkeypatch.setattr(settings, "wallet_max_balance_toman", ceiling)


def test_customer_finance_hides_topup_when_business_limits_are_blank(session, monkeypatch):
    _set_topup_config(monkeypatch, minimum=None, maximum=None, ceiling=None)
    data = finance_api.customer_finance(session, {"sub": "73"})
    assert data["wallet_enabled"] is True
    assert data["balance_toman"] == 0
    assert data["topup"]["enabled"] is False
    with pytest.raises(HTTPException) as unavailable:
        finance_api.internal_customer_topup_policy("73", finance_api.CustomerTopupIn(amount_toman=100), session)
    assert unavailable.value.status_code == 503


def test_customer_topup_policy_applies_minimum_maximum_and_balance_ceiling(session, monkeypatch):
    _set_topup_config(monkeypatch, minimum=100, maximum=700, ceiling=1000)
    with session.begin():
        _fund(session, "73", "refund", 700, "refund-credit")
    policy = finance_api.customer_finance(session, {"sub": "73"})
    assert policy["topup"]["enabled"] is True
    assert policy["topup"]["max_toman"] == 300
    assert finance_api.internal_customer_topup_policy("73", finance_api.CustomerTopupIn(amount_toman=300), session)["allowed"]
    with pytest.raises(HTTPException) as below:
        finance_api.internal_customer_topup_policy("73", finance_api.CustomerTopupIn(amount_toman=99), session)
    assert below.value.status_code == 422
    with pytest.raises(HTTPException) as above:
        finance_api.internal_customer_topup_policy("73", finance_api.CustomerTopupIn(amount_toman=301), session)
    assert above.value.status_code == 422


def test_unlimited_customer_topup_uses_minimum_one_and_ignores_both_caps(session, monkeypatch):
    _set_topup_config(monkeypatch, minimum=None, maximum=500, ceiling=1000, unlimited=True)
    state = finance_api.customer_finance(session, {"sub": "73"})["topup"]
    assert state == {"enabled": True, "min_toman": 1, "max_toman": None, "max_balance_toman": None}
    assert finance_api.internal_customer_topup_policy(
        "73", finance_api.CustomerTopupIn(amount_toman=1), session,
    )["allowed"] is True
    assert finance_api.internal_customer_topup_policy(
        "73", finance_api.CustomerTopupIn(amount_toman=50_000_000_000), session,
    )["allowed"] is True
    booked = finance_api.book_customer_topup(
        session, customer_id=73, payment_id=903, amount_toman=50_000_000_000,
    )
    assert booked["max_balance_exceeded"] is False


def test_unlimited_customer_topup_keeps_configured_minimum(session, monkeypatch):
    _set_topup_config(monkeypatch, minimum=10_000, maximum=500, ceiling=1, unlimited=True)
    state = finance_api.customer_finance(session, {"sub": "73"})["topup"]
    assert state["enabled"] is True
    assert state["min_toman"] == 10_000
    assert state["max_toman"] is None
    assert state["max_balance_toman"] is None
    with pytest.raises(HTTPException) as below:
        finance_api.internal_customer_topup_policy("73", finance_api.CustomerTopupIn(amount_toman=9_999), session)
    assert below.value.status_code == 422
    assert below.value.detail["code"] == "topup_below_minimum"


def test_customer_finance_excludes_expired_gift_lots_before_sweep(session, monkeypatch):
    _set_topup_config(monkeypatch, minimum=100, maximum=700, ceiling=1000)
    now = datetime.now(timezone.utc)
    with session.begin():
        account = ensure_account(session, "customer", "73", "gift")
        expired = WalletGiftLot(account_id=account.id, amount_toman=400, remaining_toman=0,
                                expires_at=now - timedelta(days=1))
        active = WalletGiftLot(account_id=account.id, amount_toman=300, remaining_toman=0,
                               expires_at=now + timedelta(days=1))
        session.add_all([expired, active])
        session.flush()
        post_txn(session, "opening_balance", [
            PostingSpec("system", "opening", "adjustments", -400),
            PostingSpec("customer", "73", "gift", 400, expired.id),
        ], "expired-gift-finance", actor="system:test")
        post_txn(session, "opening_balance", [
            PostingSpec("system", "opening", "adjustments", -300),
            PostingSpec("customer", "73", "gift", 300, active.id),
        ], "active-gift-finance", actor="system:test")
    data = finance_api.customer_finance(session, {"sub": "73"})
    assert data["balances"]["gift"] == 300
    assert data["balance_toman"] == 300


def test_verified_customer_topup_is_balanced_idempotent_and_non_withdrawable(session):
    with session.begin():
        first = finance_api.book_customer_topup(session, customer_id=73, payment_id=901, amount_toman=250)
        replay = finance_api.book_customer_topup(session, customer_id=73, payment_id=901, amount_toman=250)
        assert replay["transaction_id"] == first["transaction_id"]
        assert session.scalar(select(func.count()).select_from(WalletTransaction)) == 1
        transaction = session.get(WalletTransaction, first["transaction_id"])
        postings = session.query(WalletPosting).filter_by(txn_id=transaction.id).all()
        assert sum(int(posting.amount_toman) for posting in postings) == 0
        customer = session.execute(
            select(WalletAccount.bucket, WalletBalance.balance_toman)
            .join(WalletBalance, WalletBalance.account_id == WalletAccount.id)
            .where(WalletAccount.holder_type == "customer", WalletAccount.holder_id == "73")
        ).all()
        assert customer == [("topup", 250)]
        with pytest.raises(IdempotencyConflict):
            finance_api.book_customer_topup(session, customer_id=73, payment_id=901, amount_toman=300)


def test_customer_cannot_open_a_withdrawal_request_from_topup(session):
    body = finance_api.WithdrawalCreateIn(amount_toman=50, requested_by="73", idempotency_key="customer-topup-wd")
    with pytest.raises(HTTPException) as rejected:
        finance_api.internal_request_withdrawal("customer", "73", body, session)
    assert rejected.value.status_code == 422
