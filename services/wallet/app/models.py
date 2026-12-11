from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class WalletAccount(Base):
    __tablename__ = "wallet_accounts"
    __table_args__ = (
        UniqueConstraint("holder_type", "holder_id", "bucket", name="uq_wallet_account_holder_bucket"),
        CheckConstraint("holder_type IN ('customer','vendor','creator','system')", name="ck_wallet_account_holder_type"),
        CheckConstraint("status IN ('active','frozen')", name="ck_wallet_account_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    holder_type: Mapped[str] = mapped_column(String(24), nullable=False)
    holder_id: Mapped[str] = mapped_column(String(128), nullable=False)
    bucket: Mapped[str] = mapped_column(String(32), nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="IRT")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    allow_negative: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class WalletBalance(Base):
    __tablename__ = "wallet_balances"
    __table_args__ = (
        CheckConstraint("version >= 0", name="ck_wallet_balance_version_nonnegative"),
    )

    account_id: Mapped[int] = mapped_column(ForeignKey("wallet_accounts.id", ondelete="RESTRICT"), primary_key=True)
    balance_toman: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class WalletTransaction(Base):
    __tablename__ = "wallet_transactions"
    __table_args__ = (
        CheckConstraint("status = 'posted'", name="ck_wallet_transaction_posted"),
        Index("ix_wallet_transactions_ref", "ref_type", "ref_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(48), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False, unique=True)
    ref_type: Mapped[str | None] = mapped_column(String(48))
    ref_id: Mapped[str | None] = mapped_column(String(128))
    holder_type: Mapped[str | None] = mapped_column(String(24))
    holder_id: Mapped[str | None] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="posted")
    reverses_txn_id: Mapped[int | None] = mapped_column(ForeignKey("wallet_transactions.id", ondelete="RESTRICT"))
    actor: Mapped[str] = mapped_column(String(160), nullable=False, default="system")
    note_fa: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class WalletGiftLot(Base):
    __tablename__ = "wallet_gift_lots"
    __table_args__ = (
        CheckConstraint("amount_toman > 0", name="ck_wallet_gift_lot_amount_positive"),
        CheckConstraint("remaining_toman >= 0 AND remaining_toman <= amount_toman", name="ck_wallet_gift_lot_remaining_range"),
        Index("ix_wallet_gift_lots_spend_order", "account_id", "expires_at", "id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("wallet_accounts.id", ondelete="RESTRICT"), nullable=False)
    campaign_id: Mapped[int | None] = mapped_column(ForeignKey("wallet_gift_campaigns.id", ondelete="RESTRICT"))
    amount_toman: Mapped[int] = mapped_column(BigInteger, nullable=False)
    remaining_toman: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class WalletGiftCampaign(Base):
    __tablename__ = "wallet_gift_campaigns"
    __table_args__ = (
        CheckConstraint("trigger IN ('topup_bonus','manual_grant','offer_bonus')", name="ck_wallet_gift_campaign_trigger"),
        CheckConstraint("spent_toman >= 0", name="ck_wallet_gift_campaign_spent_nonnegative"),
        CheckConstraint("bonus_bp IS NULL OR bonus_bp > 0", name="ck_wallet_gift_campaign_bonus_bp_positive"),
        CheckConstraint("fixed_amount IS NULL OR fixed_amount > 0", name="ck_wallet_gift_campaign_fixed_positive"),
        Index("ix_wallet_gift_campaign_active_window", "active", "starts_at", "ends_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name_fa: Mapped[str] = mapped_column(String(160), nullable=False)
    holder_types: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    trigger: Mapped[str] = mapped_column(String(24), nullable=False)
    bonus_bp: Mapped[int | None] = mapped_column(Integer)
    fixed_amount: Mapped[int | None] = mapped_column(BigInteger)
    min_topup_toman: Mapped[int | None] = mapped_column(BigInteger)
    max_bonus_per_txn: Mapped[int | None] = mapped_column(BigInteger)
    max_bonus_per_holder: Mapped[int | None] = mapped_column(BigInteger)
    total_budget_toman: Mapped[int | None] = mapped_column(BigInteger)
    spent_toman: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    gift_valid_days: Mapped[int | None] = mapped_column(Integer)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by: Mapped[str] = mapped_column(String(128), nullable=False)
    approved_by: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class WalletGiftGrant(Base):
    __tablename__ = "wallet_gift_grants"
    __table_args__ = (
        CheckConstraint("holder_type IN ('customer','vendor','creator')", name="ck_wallet_gift_grant_holder_type"),
        CheckConstraint("status IN ('proposed','credited','rejected')", name="ck_wallet_gift_grant_status"),
        CheckConstraint("amount_toman > 0", name="ck_wallet_gift_grant_amount_positive"),
        UniqueConstraint("campaign_id", "source_type", "source_ref", name="uq_wallet_gift_grant_source"),
        Index("ix_wallet_gift_grants_status_created", "status", "created_at"),
        Index("ix_wallet_gift_grants_holder", "holder_type", "holder_id", "campaign_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("wallet_gift_campaigns.id", ondelete="RESTRICT"), nullable=False)
    holder_type: Mapped[str] = mapped_column(String(24), nullable=False)
    holder_id: Mapped[str] = mapped_column(String(128), nullable=False)
    source_type: Mapped[str] = mapped_column(String(24), nullable=False)
    source_ref: Mapped[str] = mapped_column(String(128), nullable=False)
    amount_toman: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="proposed")
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False, unique=True)
    transaction_id: Mapped[int | None] = mapped_column(ForeignKey("wallet_transactions.id", ondelete="RESTRICT"))
    lot_id: Mapped[int | None] = mapped_column(ForeignKey("wallet_gift_lots.id", ondelete="RESTRICT"))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    requested_by: Mapped[str] = mapped_column(String(128), nullable=False)
    approved_by: Mapped[str | None] = mapped_column(String(128))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class WalletGiftEvent(Base):
    __tablename__ = "wallet_gift_events"

    event_key: Mapped[str] = mapped_column(String(200), primary_key=True)
    holder_type: Mapped[str] = mapped_column(String(24), nullable=False)
    holder_id: Mapped[str] = mapped_column(String(128), nullable=False)
    amount_toman: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    transaction_id: Mapped[int | None] = mapped_column(ForeignKey("wallet_transactions.id", ondelete="RESTRICT"))
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class WalletPosting(Base):
    __tablename__ = "wallet_postings"
    __table_args__ = (
        CheckConstraint("amount_toman <> 0", name="ck_wallet_posting_nonzero"),
        Index("ix_wallet_postings_account", "account_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    txn_id: Mapped[int] = mapped_column(ForeignKey("wallet_transactions.id", ondelete="RESTRICT"), nullable=False)
    account_id: Mapped[int] = mapped_column(ForeignKey("wallet_accounts.id", ondelete="RESTRICT"), nullable=False)
    amount_toman: Mapped[int] = mapped_column(BigInteger, nullable=False)
    lot_id: Mapped[int | None] = mapped_column(ForeignKey("wallet_gift_lots.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class WalletHold(Base):
    __tablename__ = "wallet_holds"
    __table_args__ = (
        CheckConstraint("purpose IN ('order','offer','withdrawal','mixed_order')", name="ck_wallet_hold_purpose"),
        CheckConstraint("amount_toman > 0", name="ck_wallet_hold_amount_positive"),
        CheckConstraint("status IN ('active','captured','released','expired')", name="ck_wallet_hold_status"),
        Index("ix_wallet_holds_expiry", "status", "expires_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    holder_type: Mapped[str] = mapped_column(String(24), nullable=False)
    holder_id: Mapped[str] = mapped_column(String(128), nullable=False)
    purpose: Mapped[str] = mapped_column(String(24), nullable=False)
    ref_id: Mapped[str | None] = mapped_column(String(128))
    amount_toman: Mapped[int] = mapped_column(BigInteger, nullable=False)
    allocation_json: Mapped[list[dict]] = mapped_column(JSON, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False, unique=True)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class WalletOrderRefund(Base):
    __tablename__ = "wallet_order_refunds"
    __table_args__ = (
        UniqueConstraint("refund_ref", name="uq_wallet_order_refund_ref"),
        Index("ix_wallet_order_refunds_payment", "payment_id", "id"),
        CheckConstraint("amount_toman > 0", name="ck_wallet_order_refund_amount_positive"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    payment_id: Mapped[str] = mapped_column(String(128), nullable=False)
    holder_id: Mapped[str] = mapped_column(String(128), nullable=False)
    refund_ref: Mapped[str] = mapped_column(String(128), nullable=False)
    amount_toman: Mapped[int] = mapped_column(BigInteger, nullable=False)
    transaction_id: Mapped[int] = mapped_column(ForeignKey("wallet_transactions.id", ondelete="RESTRICT"), nullable=False)
    allocations_json: Mapped[list[dict]] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class PlatformOffer(Base):
    __tablename__ = "platform_offers"
    __table_args__ = (
        CheckConstraint("price_toman > 0", name="ck_platform_offer_price_positive"),
        CheckConstraint("capacity IS NULL OR capacity > 0", name="ck_platform_offer_capacity_positive"),
        CheckConstraint("per_holder_limit IS NULL OR per_holder_limit > 0", name="ck_platform_offer_holder_limit_positive"),
        CheckConstraint("ends_at > starts_at", name="ck_platform_offer_window_valid"),
        CheckConstraint("fulfillment_type IN ('manual','club_vendor_plan','club_subscription','featured_placement','event_ticket','ad_package')",
                        name="ck_platform_offer_fulfillment_type"),
        Index("ix_platform_offers_active_window", "active", "starts_at", "ends_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    title_fa: Mapped[str] = mapped_column(String(180), nullable=False)
    description_fa: Mapped[str] = mapped_column(Text, nullable=False, default="")
    holder_types: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    price_toman: Mapped[int] = mapped_column(BigInteger, nullable=False)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    capacity: Mapped[int | None] = mapped_column(Integer)
    per_holder_limit: Mapped[int | None] = mapped_column(Integer)
    fulfillment_type: Mapped[str] = mapped_column(String(32), nullable=False, default="manual")
    fulfillment_config_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    requires_approval: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class OfferPurchase(Base):
    __tablename__ = "offer_purchases"
    __table_args__ = (
        CheckConstraint("holder_type IN ('customer','vendor','creator')", name="ck_offer_purchase_holder_type"),
        CheckConstraint("price_toman_snapshot > 0", name="ck_offer_purchase_price_positive"),
        CheckConstraint("status IN ('held','paid','fulfilling','fulfilled','rejected','refunded')",
                        name="ck_offer_purchase_status"),
        UniqueConstraint("holder_type", "holder_id", "idempotency_key", name="uq_offer_purchase_idempotency"),
        Index("ix_offer_purchases_offer_status", "offer_id", "status"),
        Index("ix_offer_purchases_holder_created", "holder_type", "holder_id", "created_at"),
        Index("ix_offer_purchases_status_created", "status", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    offer_id: Mapped[int] = mapped_column(ForeignKey("platform_offers.id", ondelete="RESTRICT"), nullable=False)
    holder_type: Mapped[str] = mapped_column(String(24), nullable=False)
    holder_id: Mapped[str] = mapped_column(String(128), nullable=False)
    price_toman_snapshot: Mapped[int] = mapped_column(BigInteger, nullable=False)
    hold_id: Mapped[int] = mapped_column(ForeignKey("wallet_holds.id", ondelete="RESTRICT"), nullable=False, unique=True)
    txn_id: Mapped[int] = mapped_column(ForeignKey("wallet_transactions.id", ondelete="RESTRICT"), nullable=False)
    refund_txn_id: Mapped[int | None] = mapped_column(ForeignKey("wallet_transactions.id", ondelete="RESTRICT"))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="held")
    fulfillment_ref: Mapped[str | None] = mapped_column(String(160))
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    decision_note_fa: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OfferPurchaseDecision(Base):
    __tablename__ = "offer_purchase_decisions"
    __table_args__ = (
        CheckConstraint("action IN ('start','fulfill','reject')", name="ck_offer_purchase_decision_action"),
        UniqueConstraint("purchase_id", "idempotency_key", name="uq_offer_purchase_decision_idempotency"),
        Index("ix_offer_purchase_decisions_purchase_created", "purchase_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    purchase_id: Mapped[int] = mapped_column(ForeignKey("offer_purchases.id", ondelete="RESTRICT"), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class WalletAuditLog(Base):
    __tablename__ = "wallet_audit_log"
    __table_args__ = (Index("ix_wallet_audit_entity", "entity", "entity_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    actor_type: Mapped[str] = mapped_column(String(24), nullable=False)
    actor_id: Mapped[str | None] = mapped_column(String(128))
    action: Mapped[str] = mapped_column(String(48), nullable=False)
    entity: Mapped[str] = mapped_column(String(48), nullable=False)
    entity_id: Mapped[str | None] = mapped_column(String(128))
    before_json: Mapped[dict | None] = mapped_column(JSON)
    after_json: Mapped[dict | None] = mapped_column(JSON)
    ip_hash: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class ManualAdjustment(Base):
    __tablename__ = "manual_adjustments"
    __table_args__ = (
        CheckConstraint("amount_toman <> 0", name="ck_wallet_manual_adjustment_nonzero"),
        CheckConstraint("status IN ('proposed','approved','rejected')", name="ck_wallet_manual_adjustment_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    holder_type: Mapped[str] = mapped_column(String(24), nullable=False)
    holder_id: Mapped[str] = mapped_column(String(128), nullable=False)
    bucket: Mapped[str] = mapped_column(String(32), nullable=False)
    amount_toman: Mapped[int] = mapped_column(BigInteger, nullable=False)
    reason_fa: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="proposed")
    proposed_by: Mapped[str] = mapped_column(String(128), nullable=False)
    approved_by: Mapped[str | None] = mapped_column(String(128))
    txn_id: Mapped[int | None] = mapped_column(ForeignKey("wallet_transactions.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class IdempotencyKey(Base):
    __tablename__ = "idempotency_keys"

    key: Mapped[str] = mapped_column(String(200), primary_key=True)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    response_json: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class WalletSettings(Base):
    __tablename__ = "wallet_settings"
    __table_args__ = (CheckConstraint("id = 1", name="ck_wallet_settings_singleton"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    settings_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_by: Mapped[str | None] = mapped_column(String(128))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class LedgerSyncState(Base):
    __tablename__ = "ledger_sync_state"
    __table_args__ = (Index("ix_ledger_sync_source_updated", "source", "updated_at"),)

    ref_key: Mapped[str] = mapped_column(String(200), primary_key=True)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    synced_holder_type: Mapped[str | None] = mapped_column(String(24))
    synced_holder_id: Mapped[str | None] = mapped_column(String(128))
    synced_bucket: Mapped[str | None] = mapped_column(String(32))
    synced_amount: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    synced_status: Mapped[str] = mapped_column(String(24), nullable=False, default="")
    sync_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class LedgerSyncCursor(Base):
    __tablename__ = "ledger_sync_cursors"

    source: Mapped[str] = mapped_column(String(32), primary_key=True)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    row_id: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class LedgerSyncFailure(Base):
    __tablename__ = "ledger_sync_failures"
    __table_args__ = (Index("ix_ledger_sync_failures_retry", "source", "resolved_at", "last_attempt_at"),)

    ref_key: Mapped[str] = mapped_column(String(200), primary_key=True)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    payload_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    last_error: Mapped[str] = mapped_column(Text, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    last_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class WithdrawalRequest(Base):
    __tablename__ = "withdrawal_requests"
    __table_args__ = (
        CheckConstraint("holder_type IN ('vendor','creator')", name="ck_wallet_withdrawal_holder_type"),
        CheckConstraint("amount_toman > 0", name="ck_wallet_withdrawal_amount_positive"),
        CheckConstraint("status IN ('requested','approved','rejected','batched','paid','failed','cancelled','expired')",
                        name="ck_wallet_withdrawal_status"),
        UniqueConstraint("idempotency_key", name="uq_wallet_withdrawal_idempotency"),
        Index("ix_wallet_withdrawal_status_created", "status", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    holder_type: Mapped[str] = mapped_column(String(24), nullable=False)
    holder_id: Mapped[str] = mapped_column(String(128), nullable=False)
    amount_toman: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="requested")
    hold_id: Mapped[int] = mapped_column(ForeignKey("wallet_holds.id", ondelete="RESTRICT"), nullable=False, unique=True)
    iban_snapshot_masked: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    requested_by: Mapped[str] = mapped_column(String(128), nullable=False, default="system")
    review_note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    reviewed_by: Mapped[str | None] = mapped_column(String(128))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)


class PayoutBatch(Base):
    __tablename__ = "payout_batches"
    __table_args__ = (
        CheckConstraint("adapter IN ('csv_manual','bank_api')", name="ck_wallet_payout_batch_adapter"),
        CheckConstraint("status IN ('draft','exported','partially_paid','paid','cancelled')",
                        name="ck_wallet_payout_batch_status"),
        UniqueConstraint("source_ref", name="uq_wallet_payout_batch_source_ref"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_ref: Mapped[str | None] = mapped_column(String(200))
    adapter: Mapped[str] = mapped_column(String(24), nullable=False, default="csv_manual")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft")
    created_by: Mapped[str] = mapped_column(String(128), nullable=False)
    approved_by: Mapped[str | None] = mapped_column(String(128))
    exported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    total_toman: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    items_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class PayoutBatchItem(Base):
    __tablename__ = "payout_batch_items"
    __table_args__ = (
        UniqueConstraint("withdrawal_id", name="uq_wallet_payout_item_withdrawal"),
        CheckConstraint("status IN ('pending','paid','failed','cancelled')", name="ck_wallet_payout_item_status"),
        Index("ix_wallet_payout_items_batch", "batch_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("payout_batches.id", ondelete="RESTRICT"), nullable=False)
    withdrawal_id: Mapped[int] = mapped_column(ForeignKey("withdrawal_requests.id", ondelete="RESTRICT"), nullable=False)
    amount_toman: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    bank_reference: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    failure_reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
