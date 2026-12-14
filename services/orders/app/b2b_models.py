"""Orders owns wholesale buyer identity, documents and access decisions."""
from datetime import date, datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class BusinessProfile(Base):
    __tablename__ = "b2b_profiles"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(unique=True)
    user_realm: Mapped[str] = mapped_column(String(16), default="customer", server_default="customer", nullable=False)
    business_name: Mapped[str] = mapped_column(String(160))
    business_type: Mapped[str] = mapped_column(String(64))
    city: Mapped[str] = mapped_column(String(100))
    address: Mapped[str] = mapped_column(String(500))
    entity_type: Mapped[str] = mapped_column(String(16))
    company_name: Mapped[str | None] = mapped_column(String(160))
    national_id_enc: Mapped[str | None] = mapped_column(Text)
    national_id_last4: Mapped[str | None] = mapped_column(String(4))
    registration_no: Mapped[str | None] = mapped_column(String(64))
    economic_code: Mapped[str | None] = mapped_column(String(64))
    license_type: Mapped[str | None] = mapped_column(String(64))
    license_no: Mapped[str | None] = mapped_column(String(64))
    license_issuer: Mapped[str | None] = mapped_column(String(160))
    license_expires_at: Mapped[date | None]
    province: Mapped[str | None] = mapped_column(String(100))
    postal_code: Mapped[str | None] = mapped_column(String(20))
    landline: Mapped[str | None] = mapped_column(String(32))
    consent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    blocked_by_admin: Mapped[bool] = mapped_column(default=False)
    blocked_reason: Mapped[str | None] = mapped_column(String(500))
    profile_version: Mapped[int] = mapped_column(default=1)
    reminder_sent_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class BusinessDocument(Base):
    __tablename__ = "b2b_documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("b2b_profiles.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(64))
    file_name_random: Mapped[str] = mapped_column(String(64))
    mime: Mapped[str] = mapped_column(String(32))
    size: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WholesaleAccess(Base):
    __tablename__ = "wholesale_access"
    __table_args__ = (
        UniqueConstraint("profile_id", "vendor_id", name="uq_wholesale_access_profile_vendor"),
        CheckConstraint("status IN ('requested','approved','rejected','suspended','withdrawn')",
                        name="ck_wholesale_access_status"),
        Index("ix_wholesale_access_vendor_status", "vendor_id", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("b2b_profiles.id", ondelete="CASCADE"))
    vendor_id: Mapped[int]
    status: Mapped[str] = mapped_column(String(16))
    buyer_note: Mapped[str | None] = mapped_column(String(200))
    reason: Mapped[str | None] = mapped_column(String(500))
    decided_by_user_id: Mapped[int | None]
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    suspended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    profile_version_at_decision: Mapped[int | None]
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class WholesaleAccessHistory(Base):
    __tablename__ = "wholesale_access_history"

    id: Mapped[int] = mapped_column(primary_key=True)
    access_id: Mapped[int] = mapped_column(ForeignKey("wholesale_access.id", ondelete="CASCADE"), index=True)
    from_status: Mapped[str | None] = mapped_column(String(16))
    to_status: Mapped[str] = mapped_column(String(16))
    actor_role: Mapped[str] = mapped_column(String(16))
    actor_id: Mapped[int]
    reason: Mapped[str | None] = mapped_column(String(500))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class BusinessAudit(Base):
    __tablename__ = "b2b_audit_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("b2b_profiles.id", ondelete="CASCADE"), index=True)
    actor_id: Mapped[int]
    actor_role: Mapped[str] = mapped_column(String(16))
    action: Mapped[str] = mapped_column(String(32))
    diff_json_redacted: Mapped[str] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
