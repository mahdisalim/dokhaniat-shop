"""Outbox, delivery log, editable templates and staff recipients."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class Message(Base):
    """One delivery to one recipient on one channel (the outbox row)."""
    __tablename__ = "messages"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # Unique per (key, channel, recipient) so a retried enqueue never sends twice.
    idempotency_key: Mapped[str | None] = mapped_column(String(200), nullable=True, unique=True)
    event: Mapped[str] = mapped_column(String(64), index=True)
    channel: Mapped[str] = mapped_column(String(16), index=True)  # email | sms
    audience: Mapped[str] = mapped_column(String(16), default="customer")  # customer | staff | test
    # Address as given, or "user:<id>" (resolved from auth at delivery time).
    recipient: Mapped[str] = mapped_column(String(255), index=True)
    resolved_to: Mapped[str] = mapped_column(String(255), default="")
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    user_realm: Mapped[str] = mapped_column(String(16), default="customer", server_default="customer", index=True)
    data_json: Mapped[str] = mapped_column(Text, default="{}")
    subject: Mapped[str] = mapped_column(String(255), default="")
    sensitive: Mapped[bool] = mapped_column(Boolean, default=False)  # OTP: redacted after delivery
    priority: Mapped[int] = mapped_column(Integer, default=0)  # 1 = send now (OTP)
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)
    # queued | sending | sent | failed (will retry) | dead (gave up) | skipped | expired
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=6)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    provider: Mapped[str] = mapped_column(String(32), default="")
    provider_ref: Mapped[str] = mapped_column(String(128), default="")
    last_error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    attempts_log: Mapped[list["DeliveryAttempt"]] = relationship(
        back_populates="message", cascade="all, delete-orphan", order_by="DeliveryAttempt.id"
    )


class DeliveryAttempt(Base):
    __tablename__ = "delivery_attempts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    message_id: Mapped[int] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"), index=True)
    attempt_no: Mapped[int] = mapped_column(Integer)
    provider: Mapped[str] = mapped_column(String(32), default="")
    ok: Mapped[bool] = mapped_column(Boolean, default=False)
    error: Mapped[str] = mapped_column(Text, default="")
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    message: Mapped[Message] = relationship(back_populates="attempts_log")


class Template(Base):
    """Admin override of a built-in template. No row = built-in default."""
    __tablename__ = "templates"
    __table_args__ = (UniqueConstraint("event", "channel", name="uq_template_event_channel"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event: Mapped[str] = mapped_column(String(64))
    channel: Mapped[str] = mapped_column(String(16))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    subject: Mapped[str] = mapped_column(String(255), default="")
    body_text: Mapped[str] = mapped_column(Text, default="")
    body_html: Mapped[str] = mapped_column(Text, default="")
    updated_by: Mapped[str] = mapped_column(String(255), default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class StaffRecipient(Base):
    __tablename__ = "staff_recipients"
    __table_args__ = (UniqueConstraint("channel", "address", name="uq_staff_channel_address"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    channel: Mapped[str] = mapped_column(String(16))  # email | sms
    address: Mapped[str] = mapped_column(String(255))
    label: Mapped[str] = mapped_column(String(128), default="")
    # Comma-separated staff events, or "*" for all.
    events: Mapped[str] = mapped_column(String(512), default="*")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
