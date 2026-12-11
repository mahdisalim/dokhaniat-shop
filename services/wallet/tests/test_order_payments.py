from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app import order_payments
from app.db import Base
from app.ledger import PostingSpec, create_hold, expire_holds, post_txn, reconcile_balances
from app.models import LedgerSyncState, WalletAccount, WalletBalance, WalletGiftLot, WalletTransaction


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db
        db.rollback()
    engine.dispose()


def _fund(session, holder_id: str, bucket: str, amount: int, key: str, *, lot_id=None):
    return post_txn(session, "opening_balance", [
        PostingSpec("system", "opening", "adjustments", -amount),
        PostingSpec("customer", holder_id, bucket, amount, lot_id),
    ], key, actor="system:test")


def _balance(session, holder_id: str, bucket: str, holder_type: str = "customer") -> int:
    value = session.execute(
        select(WalletBalance.balance_toman)
        .join(WalletAccount, WalletAccount.id == WalletBalance.account_id)
        .where(WalletAccount.holder_type == holder_type, WalletAccount.holder_id == str(holder_id),
               WalletAccount.bucket == bucket)
    ).scalar_one_or_none()
    return int(value or 0)


def _gift(session, holder_id: str, amount: int, expires_at: datetime, key: str):
    from app.ledger import ensure_account
    account = ensure_account(session, "customer", holder_id, "gift")
    lot = WalletGiftLot(account_id=account.id, amount_toman=amount, remaining_toman=0, expires_at=expires_at)
    session.add(lot)
    session.flush()
    _fund(session, holder_id, "gift", amount, key, lot_id=lot.id)
    return lot


def _wallet_on(monkeypatch, *, grace_days=None):
    monkeypatch.setattr(order_payments.settings, "feature_wallet", True)
    monkeypatch.setattr(order_payments.settings, "feature_wallet_pay_orders", True)
    monkeypatch.setattr(order_payments.settings, "gift_refund_grace_days", grace_days)
    monkeypatch.setattr(order_payments.settings, "hold_ttl_minutes", 2)


def test_wallet_order_hold_capture_and_release_are_idempotent(session, monkeypatch):
    _wallet_on(monkeypatch)
    with session.begin():
        _fund(session, "71", "topup", 500, "wallet-order-seed")
    hold = order_payments.create_order_hold(session, "71", order_payments.OrderHoldIn(
        payment_id=801, amount_toman=200,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
        idempotency_key="payment:801:hold",
    ))
    assert hold["status"] == "active"
    captured = order_payments.capture_order_hold(session, holder_id="71", payment_id=801)
    assert captured["status"] == "captured"
    replay = order_payments.capture_order_hold(session, holder_id="71", payment_id=801)
    assert replay["status"] == "captured"
    assert _balance(session, "71", "topup") == 300
    assert _balance(session, "order_clearing", "clearing", "system") == 200


def test_wallet_order_refund_returns_partial_amount_to_original_buckets(session, monkeypatch):
    _wallet_on(monkeypatch)
    holder_id, payment_id = "72", 802
    gift_lot = _gift(session, holder_id, 100, datetime.now(timezone.utc) + timedelta(days=2), "wallet-order-gift")
    session.commit()
    with session.begin():
        _fund(session, holder_id, "topup", 100, "wallet-order-topup")
        hold = create_hold(session, holder_type="customer", holder_id=holder_id, purpose="order",
                           amount_toman=200, idempotency_key=f"payment:{payment_id}:hold",
                           expires_at=datetime.now(timezone.utc) + timedelta(minutes=10), ref_id=payment_id)
        order_payments.capture_hold(session, hold.id)

    with session.begin():
        refund = order_payments.refund_order(session, holder_id=holder_id, payment_id=payment_id,
                                             amount_toman=150, refund_ref="o802:r1:refund")
    assert [(item["returned_to"]["bucket"], item["amount_toman"]) for item in refund["allocations"]] == [
        ("topup", 100), ("gift", 50),
    ]
    assert _balance(session, holder_id, "topup") == 100
    assert _balance(session, holder_id, "gift") == 50
    assert _balance(session, holder_id, "refund") == 0
    assert session.get(WalletGiftLot, gift_lot.id).remaining_toman == 50
    assert reconcile_balances(session) == []
    session.commit()

    with session.begin():
        replay = order_payments.refund_order(session, holder_id=holder_id, payment_id=payment_id,
                                             amount_toman=150, refund_ref="o802:r1:refund")
    assert replay["transaction_id"] == refund["transaction_id"]
    with pytest.raises(order_payments.IdempotencyConflict):
        with session.begin():
            order_payments.refund_order(session, holder_id=holder_id, payment_id=payment_id,
                                         amount_toman=100, refund_ref="o802:r1:refund")


def test_wallet_order_refunds_cannot_exceed_payment_and_expired_gift_stays_nonwithdrawable(session, monkeypatch):
    _wallet_on(monkeypatch, grace_days=None)
    holder_id, payment_id = "73", 803
    expired_lot = _gift(session, holder_id, 120, datetime.now(timezone.utc) + timedelta(days=1), "wallet-order-expired-gift")
    session.commit()
    with session.begin():
        hold = create_hold(session, holder_type="customer", holder_id=holder_id, purpose="order",
                           amount_toman=120, idempotency_key=f"payment:{payment_id}:hold",
                           expires_at=datetime.now(timezone.utc) + timedelta(minutes=5), ref_id=payment_id)
        order_payments.capture_hold(session, hold.id)
        expired_lot.expires_at = datetime.now(timezone.utc) - timedelta(days=1)
    with session.begin():
        result = order_payments.refund_order(session, holder_id=holder_id, payment_id=payment_id,
                                             amount_toman=120, refund_ref="o803:r1:refund")
    assert result["allocations"][0]["returned_to"]["holder_type"] == "system"
    assert result["allocations"][0]["returned_to"]["bucket"] == "gift_expired"
    assert _balance(session, holder_id, "gift") == 0
    session.commit()
    with pytest.raises(order_payments.InsufficientBalance):
        with session.begin():
            order_payments.refund_order(session, holder_id=holder_id, payment_id=payment_id,
                                         amount_toman=1, refund_ref="o803:r2:refund")
    assert session.get(WalletGiftLot, expired_lot.id).remaining_toman == 0
    assert session.scalar(select(func.count()).select_from(WalletTransaction).where(
        WalletTransaction.kind == "wallet_order_refund")) == 1
    assert reconcile_balances(session) == []
    session.commit()


def test_customer_can_move_unspent_wallet_refund_to_card_once(session, monkeypatch):
    from app import ledger_sync

    _wallet_on(monkeypatch)
    marked = []
    monkeypatch.setattr(order_payments, "_mark_payment_refund_card",
                        lambda ref_key, txn_id: marked.append((ref_key, txn_id)))
    with session.begin():
        ledger_sync.sync_row(
            session, source="payments", ref_key="payments:order-811-refund", status="refunded",
            target=("customer", "81", "refund", 250),
        )
    state = session.get(LedgerSyncState, "payments:order-811-refund")
    source_txn_id = order_payments._mirror_refund_transaction_id(session, state)
    result = order_payments.select_card_refund(session, holder_id="81", txn_id=source_txn_id)
    assert result["status"] == "card_refund_due" and result["amount_toman"] == 250
    assert _balance(session, "81", "refund") == 0
    assert _balance(session, "customer_refund_clearing", "clearing", "system") == 250
    assert marked == [("order-811-refund", source_txn_id)]

    replay = order_payments.select_card_refund(session, holder_id="81", txn_id=source_txn_id)
    assert replay["transaction_id"] == result["transaction_id"]
    assert _balance(session, "customer_refund_clearing", "clearing", "system") == 250
    assert reconcile_balances(session) == []


def test_wallet_refund_card_marker_retries_after_wallet_commit(session, monkeypatch):
    from fastapi import HTTPException
    from app import ledger_sync

    _wallet_on(monkeypatch)
    payment_refund = {"status": "refunded", "reference": ""}
    calls = []

    def mark_payment_refund(ref_key, txn_id):
        calls.append((ref_key, txn_id))
        assert not session.in_transaction()
        if len(calls) == 1:
            raise HTTPException(503, detail={"code": "payments_unavailable"})
        payment_refund.update(status="refund_due", reference=f"wallet-card:{txn_id}")

    monkeypatch.setattr(order_payments, "_mark_payment_refund_card", mark_payment_refund)
    with session.begin():
        ledger_sync.sync_row(
            session, source="payments", ref_key="payments:order-811-retry-refund", status="refunded",
            target=("customer", "81", "refund", 250),
        )
    state = session.get(LedgerSyncState, "payments:order-811-retry-refund")
    source_txn_id = order_payments._mirror_refund_transaction_id(session, state)

    with pytest.raises(HTTPException) as failed_request:
        order_payments.select_card_refund(session, holder_id="81", txn_id=source_txn_id)
    assert failed_request.value.status_code == 503
    state = session.get(LedgerSyncState, "payments:order-811-retry-refund")
    assert state.synced_status == "wallet-card"
    card_txn = session.query(WalletTransaction).filter_by(
        kind="customer_refund_card", holder_id="81",
    ).one()
    assert _balance(session, "81", "refund") == 0
    assert _balance(session, "customer_refund_clearing", "clearing", "system") == 250
    assert payment_refund == {"status": "refunded", "reference": ""}

    replay = order_payments.select_card_refund(session, holder_id="81", txn_id=source_txn_id)
    assert replay["transaction_id"] == card_txn.id
    assert replay["status"] == "card_refund_due"
    assert calls == [("order-811-retry-refund", source_txn_id)] * 2
    assert payment_refund == {"status": "refund_due", "reference": f"wallet-card:{card_txn.id}"}
    assert session.query(WalletTransaction).filter_by(
        kind="customer_refund_card", holder_id="81",
    ).count() == 1
    assert reconcile_balances(session) == []


def test_wallet_paid_order_refund_cannot_be_routed_to_card(session, monkeypatch):
    from fastapi import HTTPException

    _wallet_on(monkeypatch)
    with session.begin():
        _fund(session, "811", "topup", 500, "wallet-order-card-refund-seed")
        hold = create_hold(session, holder_type="customer", holder_id="811", purpose="order",
                           amount_toman=300, idempotency_key="payment:9811:hold",
                           expires_at=datetime.now(timezone.utc) + timedelta(minutes=5), ref_id=9811)
        order_payments.capture_hold(session, hold.id)
        refund = order_payments.refund_order(
            session, holder_id="811", payment_id=9811, amount_toman=300,
            refund_ref="wallet-order-9811-refund",
        )

    with pytest.raises(HTTPException) as exc:
        order_payments.select_card_refund(session, holder_id="811", txn_id=refund["transaction_id"])
    assert exc.value.status_code == 409
    assert exc.value.detail["code"] == "card_refund_unavailable"
    assert _balance(session, "811", "topup") == 500
    assert _balance(session, "customer_refund_clearing", "clearing", "system") == 0
    assert reconcile_balances(session) == []


def test_customer_cannot_return_spent_refund_to_card(session, monkeypatch):
    from fastapi import HTTPException
    from app import ledger_sync

    _wallet_on(monkeypatch)
    marked = []
    monkeypatch.setattr(order_payments, "_mark_payment_refund_card",
                        lambda ref_key, txn_id: marked.append((ref_key, txn_id)))
    with session.begin():
        ledger_sync.sync_row(
            session, source="payments", ref_key="payments:order-812-refund", status="refunded",
            target=("customer", "82", "refund", 250),
        )
        post_txn(session, "wallet_order_capture", [
            PostingSpec("customer", "82", "refund", -200),
            PostingSpec("system", "order_clearing", "clearing", 200),
        ], "wallet-order-812-spend", actor="system:test")
    state = session.get(LedgerSyncState, "payments:order-812-refund")
    source_txn_id = order_payments._mirror_refund_transaction_id(session, state)
    with pytest.raises(HTTPException) as exc:
        order_payments.select_card_refund(session, holder_id="82", txn_id=source_txn_id)
    assert exc.value.status_code == 409
    assert _balance(session, "82", "refund") == 50
    assert _balance(session, "customer_refund_clearing", "clearing", "system") == 0
    assert marked == []
    assert state.synced_holder_type == "customer" and state.synced_bucket == "refund"


def test_paid_payment_refund_credits_refund_bucket_idempotently(monkeypatch, session):
    _wallet_on(monkeypatch)
    monkeypatch.setattr(order_payments.settings, "feature_wallet_customer_topup", True)
    with session.begin():
        first = order_payments.book_customer_payment_refund(
            session, holder_id="83", payment_id=913, amount_toman=400,
        )
        replay = order_payments.book_customer_payment_refund(
            session, holder_id="83", payment_id=913, amount_toman=400,
        )
    assert first.id == replay.id
    assert _balance(session, "83", "refund") == 400
    assert reconcile_balances(session) == []


def test_paid_payment_card_refund_clears_both_wallet_clearing_buckets(monkeypatch, session):
    _wallet_on(monkeypatch)
    monkeypatch.setattr(order_payments.settings, "feature_wallet_customer_topup", True)
    marked = []
    monkeypatch.setattr(order_payments, "_mark_payment_refund_payment_card",
                        lambda payment_id, txn_id: marked.append((payment_id, txn_id)))
    with session.begin():
        source = order_payments.book_customer_payment_refund(
            session, holder_id="84", payment_id=914, amount_toman=400,
        )
    card_refund = order_payments.select_card_refund(session, holder_id="84", txn_id=source.id)
    assert card_refund["status"] == "card_refund_due"
    assert marked == [(914, source.id)]
    assert _balance(session, "84", "refund") == 0
    assert _balance(session, "customer_refund_clearing", "clearing", "system") == 400
    assert _balance(session, "payment-clearing", "clearing", "system") == -400

    paid = order_payments.finalize_customer_payment_card_refund(session, holder_id="84", payment_id=914)
    replay = order_payments.finalize_customer_payment_card_refund(session, holder_id="84", payment_id=914)
    assert replay.id == paid.id
    assert _balance(session, "customer_refund_clearing", "clearing", "system") == 0
    assert _balance(session, "payment-clearing", "clearing", "system") == 0
    assert reconcile_balances(session) == []


def test_paid_payment_card_refund_marker_retries_after_wallet_commit(monkeypatch, session):
    from fastapi import HTTPException

    _wallet_on(monkeypatch)
    monkeypatch.setattr(order_payments.settings, "feature_wallet_customer_topup", True)
    payment_refund = {"status": "refunded", "reference": ""}
    calls = []

    def mark_payment_card_refund(payment_id, txn_id):
        calls.append((payment_id, txn_id))
        assert not session.in_transaction()
        if len(calls) == 1:
            raise HTTPException(503, detail={"code": "payments_unavailable"})
        payment_refund.update(status="refund_due", reference=f"wallet-card:{txn_id}")

    monkeypatch.setattr(order_payments, "_mark_payment_refund_payment_card", mark_payment_card_refund)
    with session.begin():
        source = order_payments.book_customer_payment_refund(
            session, holder_id="86", payment_id=916, amount_toman=400,
        )

    with pytest.raises(HTTPException) as failed_request:
        order_payments.select_card_refund(session, holder_id="86", txn_id=source.id)
    assert failed_request.value.status_code == 503
    card_txn = session.query(WalletTransaction).filter_by(
        idempotency_key="customer-refund-card:payment:916",
    ).one()
    assert _balance(session, "86", "refund") == 0
    assert _balance(session, "customer_refund_clearing", "clearing", "system") == 400
    assert payment_refund == {"status": "refunded", "reference": ""}

    replay = order_payments.select_card_refund(session, holder_id="86", txn_id=source.id)
    assert replay["transaction_id"] == card_txn.id
    assert replay["status"] == "card_refund_due"
    assert calls == [(916, source.id)] * 2
    assert payment_refund == {"status": "refund_due", "reference": f"wallet-card:{card_txn.id}"}
    assert session.query(WalletTransaction).filter_by(
        idempotency_key="customer-refund-card:payment:916",
    ).count() == 1
    assert reconcile_balances(session) == []


def test_paid_payment_refund_rejects_card_if_customer_spent_some_of_it(monkeypatch, session):
    from fastapi import HTTPException

    _wallet_on(monkeypatch)
    monkeypatch.setattr(order_payments.settings, "feature_wallet_customer_topup", True)
    marked = []
    monkeypatch.setattr(order_payments, "_mark_payment_refund_payment_card",
                        lambda payment_id, txn_id: marked.append((payment_id, txn_id)))
    with session.begin():
        source = order_payments.book_customer_payment_refund(
            session, holder_id="85", payment_id=915, amount_toman=400,
        )
        post_txn(session, "wallet_order_capture", [
            PostingSpec("customer", "85", "refund", -150),
            PostingSpec("system", "order_clearing", "clearing", 150),
        ], "wallet-order-915-spend", actor="system:test")
    with pytest.raises(HTTPException) as exc:
        order_payments.select_card_refund(session, holder_id="85", txn_id=source.id)
    assert exc.value.status_code == 409
    assert _balance(session, "85", "refund") == 250
    assert _balance(session, "customer_refund_clearing", "clearing", "system") == 0
    assert marked == []


def test_paid_order_with_expired_hold_is_reheld_and_captured_or_records_shortfall(session, monkeypatch):
    _wallet_on(monkeypatch)
    monkeypatch.setattr(order_payments.settings, "hold_ttl_minutes", 2)
    with session.begin():
        _fund(session, "74", "topup", 100, "wallet-recover-seed")
        expired = create_hold(session, holder_type="customer", holder_id="74", purpose="order",
                              amount_toman=100, idempotency_key="payment:804:hold",
                              expires_at=datetime.now(timezone.utc) + timedelta(minutes=1), ref_id=804)
        expire_holds(session, now=datetime.now(timezone.utc) + timedelta(minutes=2))
    captured = order_payments.capture_order_hold(session, holder_id="74", payment_id=804,
                                                 amount_toman=100, recover=True)
    assert captured["status"] == "captured" and captured["recovered"] is True
    assert _balance(session, "74", "topup") == 0
    assert reconcile_balances(session) == []
    session.commit()

    with session.begin():
        _fund(session, "75", "topup", 50, "wallet-shortfall-seed")
        old = create_hold(session, holder_type="customer", holder_id="75", purpose="order",
                          amount_toman=50, idempotency_key="payment:805:hold",
                          expires_at=datetime.now(timezone.utc) + timedelta(minutes=1), ref_id=805)
        expire_holds(session, now=datetime.now(timezone.utc) + timedelta(minutes=2))
        spent = create_hold(session, holder_type="customer", holder_id="75", purpose="order",
                            amount_toman=50, idempotency_key="payment:806:hold",
                            expires_at=datetime.now(timezone.utc) + timedelta(minutes=5), ref_id=806)
        order_payments.capture_hold(session, spent.id)
    debt = order_payments.capture_order_hold(session, holder_id="75", payment_id=805,
                                             amount_toman=50, recover=True)
    assert debt["status"] == "recovery_debt" and debt["recovery_debt_toman"] == 50
    assert reconcile_balances(session) == []
