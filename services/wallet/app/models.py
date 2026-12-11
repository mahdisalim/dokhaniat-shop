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
    campaign_id: Mapped[int | None] = mapped_column(Integer)
    amount_toman: Mapped[int] = mapped_column(BigInteger, nullable=False)
    remaining_toman: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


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
