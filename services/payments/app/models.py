from datetime import date, datetime
from sqlalchemy import String, Integer, BigInteger, Text, DateTime, Date, Boolean, func, UniqueConstraint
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
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_id: Mapped[int] = mapped_column(Integer, index=True)
    user_id: Mapped[int] = mapped_column(Integer)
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
