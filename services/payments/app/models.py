from datetime import date, datetime
from sqlalchemy import String, Integer, BigInteger, Text, DateTime, Date, Boolean, Index, func, text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.db import Base

class Gateway(Base):
    __tablename__ = "gateways"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(64), unique=True)
    name_fa: Mapped[str] = mapped_column(String(255))
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    config_json: Mapped[str] = mapped_column(Text, default="{}")

class Payment(Base):
    __tablename__ = "payments"
    __table_args__ = (
        Index(
            "uq_payments_wallet_order_active",
            "order_id",
            unique=True,
            postgresql_where=text("purpose = 'order' AND gateway_code = 'wallet' AND status <> 'failed'"),
            sqlite_where=text("purpose = 'order' AND gateway_code = 'wallet' AND status <> 'failed'"),
        ),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_id: Mapped[int] = mapped_column(Integer, index=True)
    purpose: Mapped[str] = mapped_column(String(24), default="order", server_default="order", index=True)
    subject_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    user_id: Mapped[int] = mapped_column(Integer)
    user_realm: Mapped[str] = mapped_column(String(16), default="customer", server_default="customer", index=True)
    amount_toman: Mapped[int] = mapped_column(BigInteger)
    gateway_code: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(32), default="initiated")
    authority: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    ref_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    raw_callback: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Phase 3a: idempotent start, verified amount, final state notes
    idempotency_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    redirect_url: Mapped[str] = mapped_column(Text, default="", server_default="")
    verified_amount_toman: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    note: Mapped[str] = mapped_column(String(255), default="", server_default="")
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class ReconciliationRun(Base):
    """Phase 3a: daily match of verified gateway payments against orders marked paid."""
    __tablename__ = "reconciliation_runs"
    __table_args__ = (UniqueConstraint("day", name="uq_recon_day"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    day: Mapped[date] = mapped_column(Date)
    ok: Mapped[bool] = mapped_column(Boolean, default=True)
    summary_json: Mapped[str] = mapped_column(Text, default="{}")
    run_by: Mapped[str] = mapped_column(String(64), default="system")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class LedgerEntry(Base):
    """Phase 3b: allocation of the money paid for one order. For every paid order:
    Σ vendor + Σ platform + Σ customer refunds = amount paid (tests/test_phase3b_ledger.py).
    Vendor rows carry the seller's balance: pending → payable → in_payout → paid (void = cancelled before payout)."""
    __tablename__ = "ledger_entries"
    channel: Mapped[str] = mapped_column(String(16), default="retail", server_default="retail", index=True)
    __table_args__ = (UniqueConstraint("ref_key", name="uq_ledger_ref"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ref_key: Mapped[str] = mapped_column(String(96))
    order_id: Mapped[int] = mapped_column(Integer, index=True)
    vendor_order_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    return_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    party: Mapped[str] = mapped_column(String(16))  # vendor | platform | customer
    vendor_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(32))
    amount_toman: Mapped[int] = mapped_column(BigInteger, default=0)
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    payable_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    payout_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    reference: Mapped[str] = mapped_column(String(128), default="", server_default="")
    note_fa: Mapped[str] = mapped_column(String(255), default="", server_default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class Payout(Base):
    """Phase 3b: manual payout batch → CSV for the bank → bank reference per seller."""
    __tablename__ = "payouts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    status: Mapped[str] = mapped_column(String(16), default="draft")  # draft | paid | cancelled (paid = every item paid)
    total_toman: Mapped[int] = mapped_column(BigInteger, default=0)
    items_count: Mapped[int] = mapped_column(Integer, default=0)
    created_by: Mapped[str] = mapped_column(String(128), default="")
    note: Mapped[str] = mapped_column(String(255), default="", server_default="")
    exported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class PayoutItem(Base):
    __tablename__ = "payout_items"
    __table_args__ = (UniqueConstraint("payout_id", "vendor_id", name="uq_payout_vendor"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    payout_id: Mapped[int] = mapped_column(Integer, index=True)
    vendor_id: Mapped[int] = mapped_column(Integer, index=True)
    vendor_name_fa: Mapped[str] = mapped_column(String(255), default="")
    amount_toman: Mapped[int] = mapped_column(BigInteger, default=0)
    breakdown_json: Mapped[str] = mapped_column(Text, default="{}")
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending | paid | cancelled
    bank_reference: Mapped[str] = mapped_column(String(128), default="", server_default="")
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class KeyValue(Base):
    """Small service state (e.g. the settlement feed cursor)."""
    __tablename__ = "service_state"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
