from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import operations_api
from app.config import settings
from app.db import Base
from app.ledger import PostingSpec, post_txn, reconcile_balances
from app.models import (
    LedgerSyncFailure,
    ManualAdjustment,
    WalletAccount,
    WalletBalance,
    WalletGiftCampaign,
    WalletGiftGrant,
    WalletTransaction,
)
from app.operations_api import (
    ManualAdjustmentCreateIn,
    ManualAdjustmentDecisionIn,
    _gregorian_to_jalali,
    _jalali_to_gregorian,
    admin_decide_manual_adjustment,
    admin_propose_manual_adjustment,
    admin_wallet_overview,
    internal_holder_statement,
    jalali_month_utc_range,
)


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db
        db.rollback()
    engine.dispose()


def _enable_wallet(monkeypatch):
    monkeypatch.setattr(settings, "feature_wallet", True)
    monkeypatch.setattr(settings, "feature_wallet_vendor", True)
    monkeypatch.setattr(settings, "feature_wallet_creator", True)


def test_manual_adjustment_rejects_zero_amount():
    with pytest.raises(ValidationError):
        ManualAdjustmentCreateIn(
            holder_type="customer", holder_id="804", bucket="topup", amount_toman=0,
            reason_fa="اصلاح پس از بررسی رسید بانکی",
        )


def test_admin_overview_sums_holder_buckets_debt_pending_gifts_and_reconciliation(session, monkeypatch):
    _enable_wallet(monkeypatch)
    monkeypatch.setattr(operations_api, "_fetch_payments_balances", lambda: ({}, None))
    post_txn(session, "opening_balance", [
        PostingSpec("customer", "801", "topup", 75),
        PostingSpec("system", "overview-seed", "adjustments", -75),
    ], "overview-customer-seed")
    post_txn(session, "opening_balance", [
        PostingSpec("vendor", "802", "available", 1000),
        PostingSpec("system", "overview-vendor-seed", "adjustments", -1000),
    ], "overview-vendor-seed")
    post_txn(session, "manual_adjustment", [
        PostingSpec("vendor", "802", "available", -1250),
        PostingSpec("system", "overview-debt", "adjustments", 1250),
    ], "overview-vendor-debt")
    campaign = WalletGiftCampaign(
        name_fa="کمپین آزمون", holder_types=["vendor"], trigger="manual_grant",
        starts_at=datetime.now(ZoneInfo("UTC")), ends_at=datetime.now(ZoneInfo("UTC")), created_by="admin",
    )
    session.add(campaign)
    session.flush()
    session.add(WalletGiftGrant(
        campaign_id=campaign.id, holder_type="vendor", holder_id="802", source_type="manual",
        source_ref="overview-gift", amount_toman=50, status="proposed",
        idempotency_key="overview-gift-idem", requested_by="admin",
    ))
    session.flush()

    result = admin_wallet_overview(session, _admin={"sub": "admin"})

    assert result["balances_by_holder_type"]["customer"]["topup"] == 75
    assert result["balances_by_holder_type"]["vendor"]["available"] == -250
    assert result["debt_by_holder_type_toman"]["vendor"] == 250
    assert result["total_debt_toman"] == 250
    assert result["pending_gifts"] == {"count": 1, "amount_toman": 50}
    assert result["reconciliation"]["status"] == "balanced"
    assert result["reconciliation"]["discrepancy_count"] == 0


def test_admin_overview_reports_sync_failures_and_read_only_vendor_differences(session, monkeypatch):
    _enable_wallet(monkeypatch)
    vendor_id = "901"
    post_txn(session, "opening_balance", [
        PostingSpec("vendor", vendor_id, "pending", 40),
        PostingSpec("vendor", vendor_id, "available", 300),
        PostingSpec("system", "vendor-reconciliation-seed", "adjustments", -340),
    ], "vendor-reconciliation-seed")
    session.add(LedgerSyncFailure(
        ref_key="payments:late-vendor-row",
        source="payments",
        payload_json={"ref_key": "late-vendor-row"},
        last_error="temporary sync failure",
        attempts=2,
        last_attempt_at=datetime.now(ZoneInfo("UTC")),
    ))
    session.flush()
    transaction_count = session.query(WalletTransaction).count()
    monkeypatch.setattr(operations_api, "_fetch_payments_balances", lambda: ({
        901: {"pending": 40, "payable": 250, "in_payout": 0, "paid": 0},
    }, None))

    result = admin_wallet_overview(session, _admin={"sub": "admin"})

    assert result["ledger_sync_failures"]["count"] == 1
    assert result["ledger_sync_failures"]["items"][0]["ref_key"] == "payments:late-vendor-row"
    assert result["vendor_reconciliation"]["status"] == "attention"
    assert result["vendor_reconciliation"]["discrepancies"] == [{
        "vendor_id": 901,
        "payments_bucket": "payable",
        "wallet_amount_toman": 300,
        "payments_amount_toman": 250,
        "difference_toman": 50,
    }]
    assert session.query(WalletTransaction).count() == transaction_count
    assert session.query(WalletBalance).join(WalletAccount).filter(
        WalletAccount.holder_type == "vendor", WalletAccount.holder_id == vendor_id,
        WalletAccount.bucket == "available",
    ).one().balance_toman == 300


def test_jalali_month_range_is_tehran_local_and_rejects_nonexistent_esfand_day():
    start, end = jalali_month_utc_range(1404, 1)
    assert start.isoformat() == "2025-03-20T20:30:00+00:00"
    assert end > start
    assert _gregorian_to_jalali(_jalali_to_gregorian(1404, 1, 1)) == (1404, 1, 1)
    with pytest.raises(HTTPException) as error:
        _jalali_to_gregorian(1404, 12, 30)
    assert error.value.status_code == 422


def test_vendor_statement_contains_only_holder_ledger_rows_and_month_balances(session, monkeypatch):
    _enable_wallet(monkeypatch)
    now = datetime.now(ZoneInfo("Asia/Tehran"))
    year, month, _ = _gregorian_to_jalali(now.date())
    post_txn(session, "opening_balance", [
        PostingSpec("vendor", "803", "available", 900),
        PostingSpec("system", "statement-seed", "adjustments", -900),
    ], "statement-vendor-seed", ref_type="test", ref_id="in-month")
    post_txn(session, "opening_balance", [
        PostingSpec("vendor", "804", "available", 600),
        PostingSpec("system", "statement-other", "adjustments", -600),
    ], "statement-other-vendor-seed", ref_type="test", ref_id="other-holder")

    result = internal_holder_statement("vendor", "803", year=year, month=month, db=session)

    assert result["holder_type"] == "vendor"
    assert result["holder_id"] == "803"
    assert result["opening_by_bucket_toman"]["available"] == 0
    assert result["movement_by_bucket_toman"]["available"] == 900
    assert result["closing_by_bucket_toman"]["available"] == 900
    assert len(result["entries"]) == 1
    assert result["entries"][0]["reference_id"] == "in-month"


def test_manual_adjustment_is_idempotent_audited_and_requires_a_second_admin(session, monkeypatch):
    _enable_wallet(monkeypatch)
    post_txn(session, "opening_balance", [
        PostingSpec("customer", "805", "topup", 900),
        PostingSpec("system", "manual-adjustment-test-seed", "adjustments", -900),
    ], "manual-adjustment-test-seed")
    body = ManualAdjustmentCreateIn(
        holder_type="customer", holder_id="805", bucket="topup", amount_toman=75,
        reason_fa="اصلاح پس از بررسی رسید بانکی",
    )

    proposed = admin_propose_manual_adjustment(
        body, idempotency_key="manual-adjustment-test-001", db=session, admin={"sub": "admin-a"},
    )
    replay = admin_propose_manual_adjustment(
        body, idempotency_key="manual-adjustment-test-001", db=session, admin={"sub": "admin-a"},
    )
    assert replay["id"] == proposed["id"]
    assert session.query(ManualAdjustment).count() == 1

    with pytest.raises(HTTPException) as same_admin:
        admin_decide_manual_adjustment(
            proposed["id"], ManualAdjustmentDecisionIn(status="approved"),
            db=session, admin={"sub": "admin-a"},
        )
    assert same_admin.value.status_code == 409

    approved = admin_decide_manual_adjustment(
        proposed["id"], ManualAdjustmentDecisionIn(status="approved"),
        db=session, admin={"sub": "admin-b"},
    )
    assert approved["status"] == "approved"
    assert approved["approved_by"] == "admin-b"
    account = session.query(WalletAccount).filter_by(
        holder_type="customer", holder_id="805", bucket="topup",
    ).one()
    balance = session.query(WalletBalance).filter_by(account_id=account.id).one()
    assert balance.balance_toman == 975
    replay_after_approval = admin_propose_manual_adjustment(
        body, idempotency_key="manual-adjustment-test-001", db=session, admin={"sub": "admin-a"},
    )
    assert replay_after_approval["id"] == proposed["id"]
    assert replay_after_approval["status"] == "approved"
    assert session.query(ManualAdjustment).count() == 1
    assert reconcile_balances(session) == []


def test_manual_adjustment_rejects_reused_key_with_different_payload(session, monkeypatch):
    _enable_wallet(monkeypatch)
    post_txn(session, "opening_balance", [
        PostingSpec("customer", "806", "topup", 100),
        PostingSpec("system", "manual-adjustment-conflict-seed", "adjustments", -100),
    ], "manual-adjustment-conflict-seed")
    first = ManualAdjustmentCreateIn(
        holder_type="customer", holder_id="806", bucket="topup", amount_toman=25,
        reason_fa="اصلاح نخست پس از بررسی رسید",
    )
    second = ManualAdjustmentCreateIn(
        holder_type="customer", holder_id="806", bucket="topup", amount_toman=30,
        reason_fa="اصلاح نخست پس از بررسی رسید",
    )
    admin_propose_manual_adjustment(
        first, idempotency_key="manual-adjustment-test-002", db=session, admin={"sub": "admin-a"},
    )
    with pytest.raises(HTTPException) as conflict:
        admin_propose_manual_adjustment(
            second, idempotency_key="manual-adjustment-test-002", db=session, admin={"sub": "admin-a"},
        )
    assert conflict.value.status_code == 409
    assert session.query(ManualAdjustment).count() == 1


def test_approved_vendor_correction_can_record_debt_and_remain_balanced(session, monkeypatch):
    _enable_wallet(monkeypatch)
    post_txn(session, "opening_balance", [
        PostingSpec("vendor", "807", "available", 25),
        PostingSpec("system", "manual-adjustment-debt-seed", "adjustments", -25),
    ], "manual-adjustment-debt-seed")
    proposed = admin_propose_manual_adjustment(
        ManualAdjustmentCreateIn(
            holder_type="vendor", holder_id="807", bucket="available", amount_toman=-50,
            reason_fa="اصلاح بدهی با استناد به برگشت وجه",
        ),
        idempotency_key="manual-adjustment-test-003", db=session, admin={"sub": "admin-a"},
    )

    approved = admin_decide_manual_adjustment(
        proposed["id"], ManualAdjustmentDecisionIn(status="approved"),
        db=session, admin={"sub": "admin-b"},
    )

    account = session.query(WalletAccount).filter_by(
        holder_type="vendor", holder_id="807", bucket="available",
    ).one()
    balance = session.query(WalletBalance).filter_by(account_id=account.id).one()
    assert approved["status"] == "approved"
    assert balance.balance_toman == -25
    assert reconcile_balances(session) == []


def test_rejected_manual_adjustment_keeps_balance_unchanged(session, monkeypatch):
    _enable_wallet(monkeypatch)
    post_txn(session, "opening_balance", [
        PostingSpec("customer", "808", "topup", 60),
        PostingSpec("system", "manual-adjustment-reject-seed", "adjustments", -60),
    ], "manual-adjustment-reject-seed")
    proposed = admin_propose_manual_adjustment(
        ManualAdjustmentCreateIn(
            holder_type="customer", holder_id="808", bucket="topup", amount_toman=40,
            reason_fa="اصلاح آزمایشی برای بررسی سازنده",
        ),
        idempotency_key="manual-adjustment-test-004", db=session, admin={"sub": "admin-a"},
    )
    with pytest.raises(HTTPException) as no_reason:
        admin_decide_manual_adjustment(
            proposed["id"], ManualAdjustmentDecisionIn(status="rejected"),
            db=session, admin={"sub": "admin-b"},
        )
    assert no_reason.value.status_code == 422

    rejected = admin_decide_manual_adjustment(
        proposed["id"], ManualAdjustmentDecisionIn(status="rejected", reason_fa="رسید با دفتر تطبیق ندارد"),
        db=session, admin={"sub": "admin-b"},
    )
    account = session.query(WalletAccount).filter_by(
        holder_type="customer", holder_id="808", bucket="topup",
    ).one()
    balance = session.query(WalletBalance).filter_by(account_id=account.id).one()
    assert rejected["status"] == "rejected"
    assert balance.balance_toman == 60
    assert reconcile_balances(session) == []
