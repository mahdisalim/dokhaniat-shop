from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from fastapi import HTTPException

from app import finance_api
from app.db import Base
from app.ledger import (
    IdempotencyConflict,
    InsufficientBalance,
    InvalidTransaction,
    PostingSpec,
    capture_hold,
    create_hold,
    expire_holds,
    offset_vendor_debt_from_existing_deposits,
    post_txn,
    reconcile_balances,
    release_hold,
)
from app.models import (
    LedgerSyncState,
    WalletAccount,
    WalletBalance,
    WalletGiftLot,
    WalletHold,
    IdempotencyKey,
    WalletPosting,
    WalletTransaction,
)
from app.config import settings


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


def test_vendor_deposit_is_idempotent_offsets_debt_and_is_not_withdrawable(session, monkeypatch):
    holder_id = "vendor-deposit-w4"
    monkeypatch.setattr(settings, "auto_offset_debt_from_deposit", True)
    with session.begin():
        post_txn(session, "vendor_refund_debit", [
            PostingSpec("vendor", holder_id, "available", -400),
            PostingSpec("system", "refund-clearing", "clearing", 400),
        ], "w4-vendor-debt", actor="system:return-reversal")
        first = finance_api.book_vendor_deposit(session, vendor_id=holder_id, payment_id=8501, amount_toman=1000)
        replay = finance_api.book_vendor_deposit(session, vendor_id=holder_id, payment_id=8501, amount_toman=1000)

        assert first["debt_offset_toman"] == 400
        assert first["transaction_id"] == replay["transaction_id"]
        assert balance(session, "vendor", holder_id, "available") == 0
        assert balance(session, "vendor", holder_id, "deposit") == 600
        assert session.query(WalletTransaction).filter_by(idempotency_key="payment:8501").count() == 1
        assert session.query(WalletTransaction).filter_by(idempotency_key="payment:8501:debt_offset").count() == 1
        with pytest.raises(InsufficientBalance):
            create_hold(
                session, holder_type="vendor", holder_id=holder_id, purpose="withdrawal",
                amount_toman=1, idempotency_key="w4-deposit-cannot-withdraw",
                expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
            )


def test_vendor_deposit_idempotency_rejects_changed_amount(session, monkeypatch):
    monkeypatch.setattr(settings, "auto_offset_debt_from_deposit", False)
    with session.begin():
        finance_api.book_vendor_deposit(session, vendor_id="vendor-deposit-conflict", payment_id=8502, amount_toman=1000)
        with pytest.raises(IdempotencyConflict):
            finance_api.book_vendor_deposit(session, vendor_id="vendor-deposit-conflict", payment_id=8502, amount_toman=1200)


def test_vendor_debt_threshold_blocks_holds_only_when_configured(session, monkeypatch):
    holder_id = "vendor-debt-spend-threshold"
    monkeypatch.setattr(settings, "debt_block_spend_above_toman", 50)
    with session.begin():
        fund(session, "vendor", holder_id, "deposit", 500, "debt-threshold-deposit")
        post_txn(session, "vendor_refund_debit", [
            PostingSpec("vendor", holder_id, "available", -100),
            PostingSpec("system", "refund-clearing", "clearing", 100),
        ], "debt-threshold-reversal", actor="system:return-reversal")
        with pytest.raises(InsufficientBalance) as blocked:
            create_hold(
                session, holder_type="vendor", holder_id=holder_id, purpose="order",
                amount_toman=100, idempotency_key="debt-threshold-hold",
                expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
            )
        assert blocked.value.code == "vendor_debt_spend_blocked"
        assert balance(session, "vendor", holder_id, "deposit") == 500
        assert balance(session, "vendor", holder_id, "available") == -100


def test_vendor_debt_status_exposes_each_configured_gate(session, monkeypatch):
    holder_id = "vendor-debt-policy-status"
    monkeypatch.setattr(settings, "feature_wallet", True)
    monkeypatch.setattr(settings, "feature_wallet_vendor", True)
    monkeypatch.setattr(settings, "debt_block_new_listings_above_toman", 100)
    monkeypatch.setattr(settings, "debt_hide_products_above_toman", 50)
    monkeypatch.setattr(settings, "debt_reminder_days", 7)
    with session.begin():
        post_txn(session, "commission_reversal", [
            PostingSpec("vendor", holder_id, "available", -200),
            PostingSpec("system", "commission-reversal-clearing", "clearing", 200),
        ], "debt-policy-status-reversal", actor="system:commission-reconciliation")
        state = finance_api.internal_vendor_debt_status(holder_id, session)
        assert state == {
            "vendor_id": holder_id,
            "debt_toman": 200,
            "can_create_listing": False,
            "hide_products": True,
            "reminder_days": 7,
        }


def test_existing_vendor_deposit_offsets_debt_created_after_deposit(session, monkeypatch):
    holder_id = "vendor-debt-after-deposit"
    monkeypatch.setattr(settings, "auto_offset_debt_from_deposit", True)
    with session.begin():
        finance_api.book_vendor_deposit(session, vendor_id=holder_id, payment_id=8503, amount_toman=600)
        debt_txn = post_txn(session, "commission_reversal", [
            PostingSpec("vendor", holder_id, "available", -250),
            PostingSpec("system", "commission-reversal-clearing", "clearing", 250),
        ], "debt-after-deposit-reversal", actor="system:commission-reconciliation")

        offset = offset_vendor_debt_from_existing_deposits(session)
        assert offset == 250
        assert balance(session, "vendor", holder_id, "available") == 0
        assert balance(session, "vendor", holder_id, "deposit") == 350
        assert session.query(WalletTransaction).filter_by(
            idempotency_key=f"debt-offset:{debt_txn.id}"
        ).count() == 1
        assert offset_vendor_debt_from_existing_deposits(session) == 0
        assert session.scalar(select(func.sum(WalletPosting.amount_toman))) == 0


def test_vendor_withdrawal_is_blocked_while_available_is_debt(session, monkeypatch):
    _enable_withdrawals(monkeypatch)
    holder_id = "vendor-deposit-debt-withdrawal"
    with session.begin():
        post_txn(session, "vendor_refund_debit", [
            PostingSpec("vendor", holder_id, "available", -250),
            PostingSpec("system", "refund-clearing", "clearing", 250),
        ], "w4-vendor-withdrawal-debt", actor="system:return-reversal")

    with pytest.raises(HTTPException) as error:
        finance_api.request_withdrawal(
            session, holder_type="vendor", holder_id=holder_id, amount_toman=1,
            idempotency_key="w4-vendor-debt-withdrawal", requested_by="vendor-user",
        )
    assert error.value.status_code == 409
    assert balance(session, "vendor", holder_id, "available") == -250


def _enable_withdrawals(monkeypatch):
    monkeypatch.setattr(settings, "feature_wallet", True)
    monkeypatch.setattr(settings, "feature_wallet_vendor", True)
    monkeypatch.setattr(settings, "feature_wallet_creator", True)
    monkeypatch.setattr(settings, "maker_checker_enabled", False)
    monkeypatch.setattr(finance_api, "_account_for_payout", lambda *_: {"iban": "IR000000000000000000000000"})


def test_withdrawal_request_reserves_only_available_and_rejection_releases_it(session, monkeypatch):
    _enable_withdrawals(monkeypatch)
    holder_id = "vendor-withdraw-request"
    with session.begin():
        fund(session, "vendor", holder_id, "available", 500, "withdraw-request-available")
        fund(session, "vendor", holder_id, "deposit", 70, "withdraw-request-deposit")
        fund(session, "vendor", holder_id, "gift", 30, "withdraw-request-gift")

    row = finance_api.request_withdrawal(
        session, holder_type="vendor", holder_id=holder_id, amount_toman=300,
        idempotency_key="withdraw-request-key-1", requested_by="vendor-user",
    )
    assert row.status == "requested"
    assert balance(session, "vendor", holder_id, "available") == 200
    assert balance(session, "vendor", holder_id, "reserved") == 300
    assert balance(session, "vendor", holder_id, "deposit") == 70
    assert balance(session, "vendor", holder_id, "gift") == 30
    queued = finance_api.admin_withdrawals(None, 100, session, {"sub": "admin"})
    assert queued["withdrawals"][0]["available_toman"] == 200

    result = finance_api.decide_withdrawal(
        row.id, finance_api.WithdrawalDecisionIn(status="rejected", reason_fa="اطلاعات نیاز به اصلاح دارد"),
        session, {"sub": "reviewer-1"},
    )
    assert result["status"] == "rejected"
    assert balance(session, "vendor", holder_id, "available") == 500
    assert balance(session, "vendor", holder_id, "reserved") == 0
    assert reconcile_balances(session) == []


def test_withdrawal_idempotency_key_rejects_a_changed_amount(session, monkeypatch):
    _enable_withdrawals(monkeypatch)
    holder_id = "vendor-withdraw-idempotency"
    with session.begin():
        fund(session, "vendor", holder_id, "available", 500, "withdraw-idempotency-seed")
    first = finance_api.request_withdrawal(
        session, holder_type="vendor", holder_id=holder_id, amount_toman=200,
        idempotency_key="withdraw-key-reused", requested_by="vendor-user",
    )
    replay = finance_api.request_withdrawal(
        session, holder_type="vendor", holder_id=holder_id, amount_toman=200,
        idempotency_key="withdraw-key-reused", requested_by="vendor-user",
    )
    assert replay.id == first.id
    with pytest.raises(HTTPException) as error:
        finance_api.request_withdrawal(
            session, holder_type="vendor", holder_id=holder_id, amount_toman=250,
            idempotency_key="withdraw-key-reused", requested_by="vendor-user",
        )
    assert error.value.status_code == 409
    assert balance(session, "vendor", holder_id, "available") == 300


def test_expiring_a_withdrawal_marks_it_expired_and_releases_the_hold(session, monkeypatch):
    _enable_withdrawals(monkeypatch)
    holder_id = "vendor-withdraw-expiry"
    with session.begin():
        fund(session, "vendor", holder_id, "available", 400, "withdraw-expiry-seed")
    row = finance_api.request_withdrawal(
        session, holder_type="vendor", holder_id=holder_id, amount_toman=100,
        idempotency_key="withdraw-expiry-key", requested_by="vendor-user",
    )
    hold = session.get(WalletHold, row.hold_id)
    hold.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    session.commit()
    now = datetime.now(timezone.utc)
    with session.begin():
        assert expire_holds(session, now=now) == 1
    session.refresh(row)
    assert row.status == "expired"
    assert balance(session, "vendor", holder_id, "available") == 400
    assert balance(session, "vendor", holder_id, "reserved") == 0


def test_legacy_mirror_adjusts_a_mutable_source_row_with_new_transactions(session):
    from app.ledger_sync import sync_row

    with session.begin():
        assert sync_row(session, source="payments", ref_key="payments:mutable-1", status="pending",
                        target=("vendor", "vendor-mirror", "pending", 400))
        first_txn_count = session.scalar(select(func.count()).select_from(WalletTransaction))
        assert sync_row(session, source="payments", ref_key="payments:mutable-1", status="payable",
                        target=("vendor", "vendor-mirror", "available", 300))
        assert not sync_row(session, source="payments", ref_key="payments:mutable-1", status="payable",
                            target=("vendor", "vendor-mirror", "available", 300))
        assert session.scalar(select(func.count()).select_from(WalletTransaction)) == first_txn_count + 1
        assert balance(session, "vendor", "vendor-mirror", "pending") == 0
        assert balance(session, "vendor", "vendor-mirror", "available") == 300
        assert reconcile_balances(session) == []


def test_legacy_mirror_bounds_long_transaction_keys_and_references(session):
    from app.ledger_sync import sync_row

    ref_key = "payments:" + "x" * 190
    with session.begin():
        assert sync_row(session, source="payments", ref_key=ref_key, status="payable",
                        target=("vendor", "vendor-long-ref", "available", 10))
        row = session.scalar(select(WalletTransaction).where(WalletTransaction.kind == "mirror_adjust"))
        assert row is not None
        assert len(row.idempotency_key) <= 200
        assert len(row.ref_id) <= 128


def test_opening_migration_records_the_source_target_and_is_idempotent(session):
    from app.migrate_legacy import _opening_state

    item = {"source": "payments", "ref_key": "payments:legacy-opening-1", "status": "payable",
            "target": ("vendor", "vendor-opening", "available", 450)}
    with session.begin():
        assert _opening_state(session, item)
        assert not _opening_state(session, item)
        assert balance(session, "vendor", "vendor-opening", "available") == 450
        assert session.scalar(select(func.count()).select_from(WalletTransaction)) == 1
        assert reconcile_balances(session) == []


def test_legacy_dry_run_report_lists_each_opening_and_open_payout(monkeypatch):
    from app import migrate_legacy

    monkeypatch.setattr(migrate_legacy, "_payments_entries", lambda: [{
        "ref_key": "ledger-1", "party": "vendor", "vendor_id": "17", "amount_toman": 450,
        "status": "payable",
    }])

    def id_pages(url, key):
        if url.endswith("/internal/payouts/open-export"):
            return [{"id": 8, "status": "draft", "items": [
                {"id": 31, "vendor_id": "17", "amount_toman": 125},
            ]}]
        if url.endswith("/internal/affiliate/commissions/export"):
            return [{"row_type": "commission", "id": 12, "creator_user_id": 44, "payout_mode": "cash",
                     "amount_toman": 90, "status": "approved", "commission_status": "approved"}]
        return [{"id": 5, "cash_batch_id": 3, "creator_user_id": 44, "amount_toman": 90,
                 "status": "exported"}]

    monkeypatch.setattr(migrate_legacy, "_id_pages", id_pages)
    plan = migrate_legacy.load_plan()
    assert plan["report"]["opening_entries"] == [
        {"source": "payments", "ref_key": "payments:ledger-1", "status": "payable",
         "holder_type": "vendor", "holder_id": "17", "bucket": "available", "amount_toman": 450},
        {"source": "club", "ref_key": "club:commission:12", "status": "approved:approved",
         "holder_type": "creator", "holder_id": "44", "bucket": "available", "amount_toman": 90},
    ]
    assert plan["report"]["open_payout_batches"]["payments"][0]["items"] == [
        {"id": 31, "vendor_id": "17", "amount_toman": 125},
    ]
    assert plan["report"]["open_payout_batches"]["club"][0]["cash_batch_id"] == 3


def test_club_sync_resumes_bounded_pages_and_restarts_a_full_sweep(monkeypatch, session):
    from app import ledger_sync
    from app.models import LedgerSyncCursor

    monkeypatch.setattr(ledger_sync, "MAX_SYNC_PAGES", 1)
    calls = []
    pages = {
        0: {"rows": [{"row_type": "commission", "id": 1, "creator_user_id": 82, "payout_mode": "cash",
                       "amount_toman": 25, "status": "approved", "commission_status": "approved"}],
            "next_id": 1, "more": True},
        1: {"rows": [{"row_type": "commission", "id": 2, "creator_user_id": 82, "payout_mode": "cash",
                       "amount_toman": 35, "status": "approved", "commission_status": "approved"}],
            "next_id": 2, "more": False},
    }

    def request(_url, params):
        cursor = int(params["after_id"])
        calls.append(cursor)
        return pages[cursor]

    monkeypatch.setattr(ledger_sync, "_request", request)
    assert ledger_sync.sync_club(session) == 1
    assert session.get(LedgerSyncCursor, "club").row_id == 1
    assert ledger_sync.sync_club(session) == 1
    assert session.get(LedgerSyncCursor, "club").row_id == 0
    assert calls == [0, 1]
    assert balance(session, "creator", "82", "available") == 60
    assert reconcile_balances(session) == []


def test_club_sync_refreshes_quarantined_rows_and_adjustments_before_retry(monkeypatch, session):
    from app import ledger_sync
    from app.models import LedgerSyncFailure

    broken = {"enabled": True}
    original_sync_row = ledger_sync.sync_row
    bad_refs = {"club:commission:101", "club:adjustment:71"}

    def sync_row_with_temporary_failures(db, **kwargs):
        if broken["enabled"] and kwargs["ref_key"] in bad_refs:
            raise RuntimeError("temporary club row failure")
        return original_sync_row(db, **kwargs)

    old_row = {
        "row_type": "commission", "id": 101, "creator_user_id": 83, "payout_mode": "cash",
        "amount_toman": 40, "status": "approved", "commission_status": "approved",
        "adjustments": [{"id": 71, "amount_toman": 5, "payout_mode": "cash", "status": "accepted"}],
    }
    new_row = {
        **old_row, "amount_toman": 90,
        "adjustments": [{"id": 71, "amount_toman": 35, "payout_mode": "cash", "status": "accepted"}],
    }
    calls = {"count": 0}

    def request(_url, _params):
        calls["count"] += 1
        return {"rows": [old_row if calls["count"] == 1 else new_row], "next_id": 101, "more": False}

    monkeypatch.setattr(ledger_sync, "sync_row", sync_row_with_temporary_failures)
    monkeypatch.setattr(ledger_sync, "_request", request)

    assert ledger_sync.sync_club(session) == 0
    row_failure = session.get(LedgerSyncFailure, "club:commission:101")
    adjustment_failure = session.get(LedgerSyncFailure, "club:adjustment:71")
    assert row_failure and row_failure.payload_json["amount_toman"] == 40
    assert adjustment_failure and adjustment_failure.payload_json["adjustment"]["amount_toman"] == 5

    assert ledger_sync.sync_club(session) == 0
    session.refresh(row_failure)
    session.refresh(adjustment_failure)
    assert row_failure.payload_json["amount_toman"] == 90
    assert adjustment_failure.payload_json["row"]["amount_toman"] == 90
    assert adjustment_failure.payload_json["adjustment"]["amount_toman"] == 35
    assert row_failure.attempts == adjustment_failure.attempts == 2

    broken["enabled"] = False
    assert ledger_sync.sync_club(session) == 2
    session.refresh(row_failure)
    session.refresh(adjustment_failure)
    assert row_failure.resolved_at is not None and adjustment_failure.resolved_at is not None
    assert balance(session, "creator", "83", "available") == 125
    assert reconcile_balances(session) == []


def test_payments_sync_quarantines_one_bad_row_and_retries_it(monkeypatch, session):
    from app import ledger_sync
    from app.models import LedgerSyncCursor, LedgerSyncFailure

    monkeypatch.setattr(settings, "feature_wallet_vendor", True)
    broken = {"enabled": True}
    original_sync_row = ledger_sync.sync_row

    def sync_row_with_one_failure(db, **kwargs):
        if broken["enabled"] and kwargs["ref_key"] == "payments:bad-row":
            raise RuntimeError("temporary row failure")
        return original_sync_row(db, **kwargs)

    calls = {"count": 0}

    def request(_url, params):
        calls["count"] += 1
        if calls["count"] == 1:
            return {"entries": [
                {"id": 51, "ref_key": "bad-row", "party": "vendor", "vendor_id": 81,
                 "amount_toman": 40, "status": "payable"},
                {"id": 52, "ref_key": "good-row", "party": "vendor", "vendor_id": 81,
                 "amount_toman": 60, "status": "payable"},
            ], "next_updated": "2026-12-11T08:00:00+00:00", "next_id": 52, "more": False}
        return {"entries": [], "next_updated": params.get("after_updated"),
                "next_id": int(params.get("after_id") or 0), "more": False}

    monkeypatch.setattr(ledger_sync, "sync_row", sync_row_with_one_failure)
    monkeypatch.setattr(ledger_sync, "_request", request)
    assert ledger_sync.sync_payments(session) == 1
    failure = session.get(LedgerSyncFailure, "payments:bad-row")
    assert failure is not None and failure.resolved_at is None and failure.attempts == 1
    assert session.get(LedgerSyncCursor, "payments").row_id == 52
    assert balance(session, "vendor", "81", "available") == 60

    broken["enabled"] = False
    assert ledger_sync.sync_payments(session) == 1
    session.refresh(failure)
    assert failure.resolved_at is not None and failure.attempts == 1
    assert balance(session, "vendor", "81", "available") == 100
    assert reconcile_balances(session) == []


def test_payments_sync_retries_latest_payload_after_same_ref_changes(monkeypatch, session):
    from app import ledger_sync
    from app.models import LedgerSyncFailure

    monkeypatch.setattr(settings, "feature_wallet_vendor", True)
    broken = {"enabled": True}
    original_sync_row = ledger_sync.sync_row

    def sync_row_with_temporary_failure(db, **kwargs):
        if broken["enabled"] and kwargs["ref_key"] == "payments:versioned-row":
            raise RuntimeError("temporary row failure")
        return original_sync_row(db, **kwargs)

    rows = [
        {"id": 61, "ref_key": "versioned-row", "party": "vendor", "vendor_id": 82,
         "amount_toman": 40, "status": "payable", "source_version": "v1"},
        {"id": 62, "ref_key": "versioned-row", "party": "vendor", "vendor_id": 82,
         "amount_toman": 90, "status": "payable", "source_version": "v2"},
    ]
    calls = {"count": 0}

    def request(_url, params):
        calls["count"] += 1
        if calls["count"] <= len(rows):
            row = rows[calls["count"] - 1]
            return {"entries": [row], "next_updated": f"2026-12-11T0{calls['count']}:00:00+00:00",
                    "next_id": row["id"], "more": False}
        return {"entries": [], "next_updated": params.get("after_updated"),
                "next_id": int(params.get("after_id") or 0), "more": False}

    monkeypatch.setattr(ledger_sync, "sync_row", sync_row_with_temporary_failure)
    monkeypatch.setattr(ledger_sync, "_request", request)

    assert ledger_sync.sync_payments(session) == 0
    failure = session.get(LedgerSyncFailure, "payments:versioned-row")
    assert failure is not None and failure.payload_json["source_version"] == "v1"
    assert failure.attempts == 1

    assert ledger_sync.sync_payments(session) == 0
    session.refresh(failure)
    assert failure.payload_json["source_version"] == "v2"
    assert failure.payload_json["amount_toman"] == 90
    assert failure.attempts == 2
    assert session.execute(
        select(WalletBalance.balance_toman).join(WalletAccount, WalletAccount.id == WalletBalance.account_id).where(
            WalletAccount.holder_type == "vendor", WalletAccount.holder_id == "82",
            WalletAccount.bucket == "available",
        )
    ).scalar_one_or_none() is None

    broken["enabled"] = False
    assert ledger_sync.sync_payments(session) == 1
    session.refresh(failure)
    assert failure.resolved_at is not None and failure.attempts == 2
    assert balance(session, "vendor", "82", "available") == 90
    assert reconcile_balances(session) == []


def test_payments_sync_rewinds_recent_cursor_window(monkeypatch, session):
    from datetime import timedelta
    from app import ledger_sync
    from app.models import LedgerSyncCursor

    previous = datetime.now(timezone.utc) - timedelta(minutes=2)
    session.add(LedgerSyncCursor(source="payments", updated_at=previous, row_id=99))
    session.commit()
    observed = {}

    def request(_url, params):
        observed.update(params)
        return {"entries": [], "next_updated": params.get("after_updated"),
                "next_id": int(params.get("after_id") or 0), "more": False}

    monkeypatch.setattr(ledger_sync, "_request", request)
    monkeypatch.setattr(settings, "ledger_sync_overlap_sec", 900)
    assert ledger_sync.sync_payments(session) == 0
    rewound = datetime.fromisoformat(observed["after_updated"])
    assert abs((rewound - (previous - timedelta(seconds=900))).total_seconds()) < 1
    assert observed["after_id"] == 0
    stored = session.get(LedgerSyncCursor, "payments")
    assert abs((stored.updated_at.replace(tzinfo=timezone.utc) - previous).total_seconds()) < 1
    assert stored.row_id == 99


def test_payments_sync_picks_up_late_commit_older_than_cursor(monkeypatch, session):
    from datetime import timedelta
    from app import ledger_sync
    from app.models import LedgerSyncCursor

    cursor_time = datetime.now(timezone.utc) - timedelta(minutes=2)
    late_row_time = cursor_time - timedelta(minutes=5)
    session.add(LedgerSyncCursor(source="payments", updated_at=cursor_time, row_id=99))
    session.commit()
    row = {
        "id": 50,
        "ref_key": "late-committing-vendor-entry",
        "party": "vendor",
        "vendor_id": 902,
        "status": "payable",
        "amount_toman": 735,
        "changed_at": late_row_time.isoformat(),
    }
    calls = []

    def request(_url, params):
        calls.append(dict(params))
        if len(calls) == 1:
            return {"entries": [], "next_updated": cursor_time.isoformat(), "next_id": 99, "more": False}
        return {"entries": [row], "next_updated": late_row_time.isoformat(), "next_id": 50, "more": False}

    monkeypatch.setattr(settings, "feature_wallet_vendor", True)
    monkeypatch.setattr(settings, "ledger_sync_overlap_sec", 900)
    monkeypatch.setattr(ledger_sync, "_request", request)

    assert ledger_sync.sync_payments(session) == 0
    # No wallet balance row exists until the late payment entry is imported.
    assert session.execute(
        select(WalletBalance.balance_toman)
        .join(WalletAccount, WalletAccount.id == WalletBalance.account_id)
        .where(
            WalletAccount.holder_type == "vendor",
            WalletAccount.holder_id == "902",
            WalletAccount.bucket == "available",
        )
    ).scalar_one_or_none() is None
    assert ledger_sync.sync_payments(session) == 1

    rewound = datetime.fromisoformat(calls[1]["after_updated"])
    assert rewound <= late_row_time
    assert calls[1]["after_id"] == 0
    assert balance(session, "vendor", "902", "available") == 735
    stored = session.get(LedgerSyncCursor, "payments")
    assert stored.updated_at.replace(tzinfo=timezone.utc) == cursor_time
    assert stored.row_id == 99


def test_customer_refund_mirror_is_feature_gated_and_claims_payments_row(monkeypatch, session):
    from app import ledger_sync

    row = {"id": 702, "ref_key": "customer-refund-702", "party": "customer", "customer_id": 91,
           "amount_toman": 250, "status": "refund_due", "reference": ""}
    monkeypatch.setattr(settings, "feature_wallet", False)
    monkeypatch.setattr(settings, "feature_wallet_customer_topup", True)
    assert ledger_sync._payments_target(row) is None
    monkeypatch.setattr(settings, "feature_wallet", True)
    calls = []
    monkeypatch.setattr(ledger_sync, "_post_wallet_refund", lambda entry_id, txn_id: calls.append((entry_id, txn_id)))
    monkeypatch.setattr(ledger_sync, "_request", lambda _url, _params: {
        "entries": [row], "next_updated": "2026-12-11T08:00:00+00:00", "next_id": 702, "more": False,
    })

    assert ledger_sync.sync_payments(session) == 1
    assert calls and calls[0][0] == 702
    assert balance(session, "customer", "91", "refund") == 250
    txn_id = calls[0][1]
    assert row["reference"] == ""
    assert ledger_sync._payments_target({**row, "status": "refunded", "reference": f"wallet:{txn_id}"}) == (
        "customer", "91", "refund", 250,
    )


def test_wallet_order_refund_has_one_owner_and_does_not_create_a_second_refund_credit(monkeypatch, session):
    from app import ledger_sync

    monkeypatch.setattr(settings, "feature_wallet", True)
    monkeypatch.setattr(settings, "feature_wallet_pay_orders", True)
    row = {"id": 703, "ref_key": "wallet-order-refund-703", "party": "customer", "customer_id": 92,
           "payment_id": 803, "payment_gateway_code": "wallet", "amount_toman": 350,
           "status": "refund_due", "reference": ""}
    refund_calls = []
    marked = []
    monkeypatch.setattr(ledger_sync, "refund_order", lambda session, **kwargs: (
        refund_calls.append(kwargs) or {"transaction_id": 9876}
    ))
    monkeypatch.setattr(ledger_sync, "_post_wallet_refund", lambda entry_id, txn_id: marked.append((entry_id, txn_id)))
    monkeypatch.setattr(ledger_sync, "_request", lambda _url, _params: {
        "entries": [row], "next_updated": "2026-12-11T08:00:00+00:00", "next_id": 703, "more": False,
    })

    assert ledger_sync._payments_target(row) is None
    assert ledger_sync.sync_payments(session) == 0
    assert len(refund_calls) == 1 and refund_calls[0]["payment_id"] == 803
    assert marked == [(703, 9876)]
    state = session.get(LedgerSyncState, "payments:wallet-order-refund-703")
    assert state is None
    assert session.scalar(select(func.count()).select_from(WalletTransaction)) == 0


def test_legacy_payments_payout_adopts_reserved_balance_and_can_release(session):
    from app.migrate_legacy import _new_legacy_hold

    holder_id = "vendor-legacy-batch"
    with session.begin():
        fund(session, "vendor", holder_id, "reserved", 225, "legacy-reserved-seed")
        request = _new_legacy_hold(
            session, source_ref="payments:payout:11:vendor:23", holder_type="vendor", holder_id=holder_id,
            amount=225, from_reserved=True, requested_by="legacy:payments:payout:11",
        )
        assert request.status == "requested"
        assert balance(session, "vendor", holder_id, "reserved") == 225
        assert balance(session, "vendor", holder_id, "available") == 0
        assert release_hold(session, request.hold_id).kind == "withdraw_release"
        assert balance(session, "vendor", holder_id, "reserved") == 0
        assert balance(session, "vendor", holder_id, "available") == 225
        assert reconcile_balances(session) == []


def test_payout_batch_maker_checker_csv_and_paid_result_are_audited(session, monkeypatch):
    _enable_withdrawals(monkeypatch)
    monkeypatch.setattr(settings, "maker_checker_enabled", True)
    notices = []
    monkeypatch.setattr(finance_api.notify_client, "withdrawal_status",
                        lambda row, status=None, reason_fa=None: notices.append(status or row.status))
    monkeypatch.setattr(finance_api, "_iban_accounts", lambda holder, ids: {
        str(value): {"iban": "IR000000000000000000000000", "holder_name": "Test Holder"}
        for value in ids
    })
    holder_id = "vendor-payout-batch"
    with session.begin():
        fund(session, "vendor", holder_id, "available", 600, "payout-batch-seed")
    withdrawal = finance_api.request_withdrawal(
        session, holder_type="vendor", holder_id=holder_id, amount_toman=250,
        idempotency_key="payout-batch-withdraw", requested_by="vendor-user",
    )
    finance_api.decide_withdrawal(
        withdrawal.id, finance_api.WithdrawalDecisionIn(status="approved"), session, {"sub": "reviewer"},
    )
    batch = finance_api.create_payout_batch(
        finance_api.PayoutBatchIn(withdrawal_ids=[withdrawal.id]), session, {"sub": "maker"},
    )
    assert batch["status"] == "draft"
    detail = finance_api.payout_batch_detail(batch["id"], session, {"sub": "admin"})
    assert detail["items"][0]["withdrawal_id"] == withdrawal.id
    assert detail["items"][0]["holder_type"] == "vendor"
    with pytest.raises(HTTPException) as same_maker:
        finance_api.approve_payout_batch(batch["id"], finance_api.PayoutBatchApprovalIn(), session, {"sub": "maker"})
    assert same_maker.value.status_code == 409
    finance_api.approve_payout_batch(
        batch["id"], finance_api.PayoutBatchApprovalIn(reason_fa="بررسی دومرحله‌ای"), session, {"sub": "checker"},
    )
    with pytest.raises(HTTPException) as creator_export:
        finance_api.payout_batch_csv(batch["id"], session, {"sub": "maker"})
    assert creator_export.value.status_code == 409
    csv_response = finance_api.payout_batch_csv(batch["id"], session, {"sub": "exporter"})
    assert csv_response.body.startswith("\ufeff".encode("utf-8"))
    assert "شناسهٔ برداشت".encode("utf-8") in csv_response.body
    item_id = session.scalar(select(finance_api.PayoutBatchItem.id).where(
        finance_api.PayoutBatchItem.batch_id == batch["id"]
    ))
    result = finance_api.resolve_payout_item(
        batch["id"], item_id, finance_api.PayoutItemResultIn(status="paid", bank_reference="bank-ref-123"),
        session, {"sub": "payout-operator"},
    )
    assert result["status"] == "paid"
    assert balance(session, "vendor", holder_id, "reserved") == 0
    assert balance(session, "system", f"payout_clearing:vendor:{holder_id}", "clearing") == 250
    finance = finance_api.internal_holder_finance("vendor", holder_id, session)
    paid_row = next(row for row in finance["payouts"] if row["id"] == withdrawal.id)
    assert paid_row["bank_reference"] == "bank-ref-123"
    assert paid_row["paid_at"]
    assert reconcile_balances(session) == []

    second = finance_api.request_withdrawal(
        session, holder_type="vendor", holder_id=holder_id, amount_toman=100,
        idempotency_key="payout-batch-withdraw-failed", requested_by="vendor-user",
    )
    finance_api.decide_withdrawal(
        second.id, finance_api.WithdrawalDecisionIn(status="approved"), session, {"sub": "reviewer-2"},
    )
    failed_batch = finance_api.create_payout_batch(
        finance_api.PayoutBatchIn(withdrawal_ids=[second.id]), session, {"sub": "maker-2"},
    )
    finance_api.approve_payout_batch(
        failed_batch["id"], finance_api.PayoutBatchApprovalIn(), session, {"sub": "checker-2"},
    )
    finance_api.payout_batch_csv(failed_batch["id"], session, {"sub": "exporter-2"})
    failed_item_id = session.scalar(select(finance_api.PayoutBatchItem.id).where(
        finance_api.PayoutBatchItem.batch_id == failed_batch["id"]
    ))
    failed = finance_api.resolve_payout_item(
        failed_batch["id"], failed_item_id,
        finance_api.PayoutItemResultIn(status="failed", reason_fa="شماره شبا نیاز به بررسی دارد"),
        session, {"sub": "payout-operator-2"},
    )
    assert failed["status"] == "failed"
    assert session.get(finance_api.PayoutBatchItem, failed_item_id).failure_reason == "شماره شبا نیاز به بررسی دارد"
    assert balance(session, "vendor", holder_id, "available") == 350
    assert balance(session, "vendor", holder_id, "reserved") == 0
    assert reconcile_balances(session) == []
    assert notices == ["approved", "batched", "paid", "approved", "batched", "failed"]


def test_wallet_admin_withdrawal_queue_is_unavailable_when_all_wallet_flags_are_off(session, monkeypatch):
    monkeypatch.setattr(settings, "feature_wallet", False)
    monkeypatch.setattr(settings, "feature_wallet_vendor", False)
    monkeypatch.setattr(settings, "feature_wallet_creator", False)
    with pytest.raises(HTTPException) as error:
        finance_api.admin_withdrawals(None, 100, session, {"sub": "admin"})
    assert error.value.status_code == 503


def test_creator_payout_batch_actions_stop_when_creator_wallet_flag_is_turned_off(session, monkeypatch):
    _enable_withdrawals(monkeypatch)
    holder_id = "creator-payout-flag"
    with session.begin():
        fund(session, "creator", holder_id, "available", 250, "creator-payout-flag-seed")
    withdrawal = finance_api.request_withdrawal(
        session, holder_type="creator", holder_id=holder_id, amount_toman=100,
        idempotency_key="creator-payout-flag-key", requested_by="creator-user",
    )
    finance_api.decide_withdrawal(
        withdrawal.id, finance_api.WithdrawalDecisionIn(status="approved"), session, {"sub": "reviewer"},
    )
    batch = finance_api.create_payout_batch(
        finance_api.PayoutBatchIn(withdrawal_ids=[withdrawal.id]), session, {"sub": "maker"},
    )
    monkeypatch.setattr(settings, "feature_wallet_creator", False)
    with pytest.raises(HTTPException) as approval_error:
        finance_api.approve_payout_batch(
            batch["id"], finance_api.PayoutBatchApprovalIn(), session, {"sub": "checker"},
        )
    assert approval_error.value.status_code == 503
    with pytest.raises(HTTPException) as detail_error:
        finance_api.payout_batch_detail(batch["id"], session, {"sub": "admin"})
    assert detail_error.value.status_code == 503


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


def test_staff_withdrawal_request_includes_admin_wallet_url(monkeypatch):
    from app import notify_client

    recorded = []
    monkeypatch.setattr(notify_client.settings, "admin_base_url", "https://admin.example.test/root")
    monkeypatch.setattr(notify_client, "recorders", [recorded.append])
    row = type("Withdrawal", (), {"id": 71, "amount_toman": 12500, "holder_type": "vendor",
                                  "holder_id": "vendor-9"})()

    notify_client.staff_withdrawal_request(row)

    assert recorded[0]["kind"] == "staff"
    assert recorded[0]["payload"]["data"]["admin_url"] == "https://admin.example.test/root/wallet"
