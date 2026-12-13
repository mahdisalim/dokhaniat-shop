"""Vendor ecosystem data (own database; no foreign keys into core services)."""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import BigInteger, Boolean, Date, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

# Phase 2a (docs/architecture.md §13.2): draft -> submitted -> needs_changes | approved | rejected;
# approved <-> suspended. Only "approved" without a selling block may sell.
PROFILE_STATUSES = ("draft", "submitted", "needs_changes", "approved", "rejected", "suspended")
SECTIONS = ("identity", "store", "licenses", "finance", "operations")
ENTITY_TYPES = ("person", "company")
REVIEW_STATUSES = ("pending", "approved", "rejected")
SALES_MODES = ("retail_only", "wholesale_only", "both")
# Phase 2b: modes a vendor may enable (platform_warehouse is the platform's own stock only;
# platform_fulfilment only when the platform allowed it for this vendor — catalog flag).
DELIVERY_MODES = ("vendor_direct", "in_person_pickup", "platform_fulfilment")
LEGACY_MODES = {"vendor_shipping": "vendor_direct", "platform_shipping": "platform_fulfilment"}


class VendorProfile(Base):
    __tablename__ = "vendor_profiles"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, unique=True, index=True)  # auth user (JWT sub)
    shop_name_fa: Mapped[str] = mapped_column(String(255))
    slug: Mapped[str] = mapped_column(String(64), unique=True)
    contact_name: Mapped[str] = mapped_column(String(255), default="")
    phone: Mapped[str] = mapped_column(String(32), default="")
    email: Mapped[str] = mapped_column(String(255), default="")
    city: Mapped[str] = mapped_column(String(128), default="")
    address: Mapped[str] = mapped_column(Text, default="")
    postal_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    description_fa: Mapped[str] = mapped_column(Text, default="")
    wholesale_min_order_toman: Mapped[int | None] = mapped_column(BigInteger)
    wholesale_price_visibility: Mapped[str] = mapped_column(String(16), default="approved_only", server_default="approved_only")
    wholesale_required_docs_json: Mapped[str] = mapped_column(Text, default="[]", server_default="[]")
    default_pack_unit: Mapped[str] = mapped_column(String(16), default="piece", server_default="piece")
    default_units_per_pack: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    sales_mode: Mapped[str] = mapped_column(String(16), default="retail_only")
    delivery_modes_json: Mapped[str] = mapped_column(Text, default='["vendor_direct"]')
    # Phase 2b: vendor-written delivery terms per mode (description, terms, rate, ETA, pickup hours…)
    delivery_terms_json: Mapped[str] = mapped_column(Text, default="{}", server_default="{}")
    pickup_address: Mapped[str] = mapped_column(Text, default="")
    pickup_postal_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="draft", index=True)
    catalog_vendor_id: Mapped[int | None] = mapped_column(Integer, nullable=True, unique=True)
    admin_note: Mapped[str] = mapped_column(Text, default="")
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    # ---- Phase 2a: identity (KYC). national_id is stored encrypted (app.kyc), never in clear.
    entity_type: Mapped[str] = mapped_column(String(16), default="person")
    first_name: Mapped[str] = mapped_column(String(128), default="")
    last_name: Mapped[str] = mapped_column(String(128), default="")
    national_id_enc: Mapped[str] = mapped_column(Text, default="")
    national_id_last4: Mapped[str] = mapped_column(String(4), default="")
    company_name: Mapped[str] = mapped_column(String(255), default="")
    company_national_id: Mapped[str] = mapped_column(String(16), default="")
    company_reg_no: Mapped[str] = mapped_column(String(32), default="")
    # ---- store / operations
    landline: Mapped[str] = mapped_column(String(32), default="")
    logo_path: Mapped[str] = mapped_column(String(255), default="")
    logo_synced: Mapped[bool] = mapped_column(Boolean, default=False)
    coverage_cities_json: Mapped[str] = mapped_column(Text, default="[]")
    shipping_note_fa: Mapped[str] = mapped_column(Text, default="")
    # ---- review / selling gate
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_round: Mapped[int] = mapped_column(Integer, default=0)
    selling_blocked_reason: Mapped[str] = mapped_column(String(32), default="")  # "" | license_expired
    catalog_status: Mapped[str] = mapped_column(String(16), default="")  # last status pushed to catalog
    wallet_debt_reminder_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # ---- notification contact (Step 2a.1). Sellers sign up by phone; an email is optional, added later in the
    # panel and verified by a code. Email notifications go out only when VENDOR_EMAIL_ENABLED is on.
    notify_email: Mapped[str] = mapped_column(String(255), default="")
    notify_email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notify_email_code_hash: Mapped[str] = mapped_column(String(128), default="")
    notify_email_code_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notify_email_code_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notify_email_attempts: Mapped[int] = mapped_column(Integer, default=0)
    notify_prefs_json: Mapped[str] = mapped_column(Text, default="{}")  # {"group": {"email": bool}}


class VendorLocation(Base):
    """Ship-from warehouse / pickup point of a vendor."""
    __tablename__ = "vendor_locations"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("vendor_profiles.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16), default="warehouse")  # warehouse | pickup
    title: Mapped[str] = mapped_column(String(255), default="")
    province: Mapped[str] = mapped_column(String(128), default="")
    city: Mapped[str] = mapped_column(String(128), default="")
    address: Mapped[str] = mapped_column(Text, default="")
    postal_code: Mapped[str] = mapped_column(String(16), default="")
    phone: Mapped[str] = mapped_column(String(32), default="")
    is_default: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class VendorLicense(Base):
    """A licence / permit (type from LICENSE_TYPES_JSON). Documents attach via VendorDocument.license_id."""
    __tablename__ = "vendor_licenses"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("vendor_profiles.id", ondelete="CASCADE"), index=True)
    type: Mapped[str] = mapped_column(String(32))
    number: Mapped[str] = mapped_column(String(64), default="")
    issuer: Mapped[str] = mapped_column(String(255), default="")
    issued_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    expires_at: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(16), default="submitted")  # submitted | approved | rejected
    reject_reason: Mapped[str] = mapped_column(Text, default="")
    reviewed_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reminders_sent: Mapped[str] = mapped_column(String(64), default="")  # e.g. "30,7,expired"
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class VendorPayoutAccount(Base):
    """Settlement account (Phase 3 payouts read it through an internal API). IBAN encrypted."""
    __tablename__ = "vendor_payout_accounts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("vendor_profiles.id", ondelete="CASCADE"), unique=True)
    iban_enc: Mapped[str] = mapped_column(Text, default="")
    iban_last4: Mapped[str] = mapped_column(String(4), default="")
    holder_name: Mapped[str] = mapped_column(String(255), default="")
    bank_name: Mapped[str] = mapped_column(String(128), default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class VendorReviewItem(Base):
    """Admin decision per onboarding section."""
    __tablename__ = "vendor_review_items"
    __table_args__ = (UniqueConstraint("profile_id", "section", name="uq_review_section"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("vendor_profiles.id", ondelete="CASCADE"), index=True)
    section: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), default="pending")
    reason: Mapped[str] = mapped_column(Text, default="")
    decided_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class VendorAuditLog(Base):
    """Who did what to a vendor application (sensitive values never stored here)."""
    __tablename__ = "vendor_audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile_id: Mapped[int] = mapped_column(Integer, index=True)
    actor_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    actor_role: Mapped[str] = mapped_column(String(32), default="")
    action: Mapped[str] = mapped_column(String(64))
    entity: Mapped[str] = mapped_column(String(32), default="")
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    diff_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


class VendorDocument(Base):
    """An uploaded document (private file under VENDOR_MEDIA_DIR) with a per-document review."""
    __tablename__ = "vendor_documents"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("vendor_profiles.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(32), default="other")
    title: Mapped[str] = mapped_column(String(255), default="")
    note: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16), default="submitted")  # submitted | approved | rejected
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    license_id: Mapped[int | None] = mapped_column(ForeignKey("vendor_licenses.id", ondelete="SET NULL"), nullable=True, index=True)
    file_path: Mapped[str] = mapped_column(String(255), default="")
    mime: Mapped[str] = mapped_column(String(64), default="")
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    sha256: Mapped[str] = mapped_column(String(64), default="")
    original_name: Mapped[str] = mapped_column(String(255), default="")
    reject_reason: Mapped[str] = mapped_column(Text, default="")
    reviewed_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ProductRequest(Base):
    __tablename__ = "product_requests"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("vendor_profiles.id", ondelete="CASCADE"), index=True)
    name_fa: Mapped[str] = mapped_column(String(255))
    brand: Mapped[str] = mapped_column(String(128), default="")
    category_hint: Mapped[str] = mapped_column(String(128), default="")
    description_fa: Mapped[str] = mapped_column(Text, default="")
    reference_url: Mapped[str] = mapped_column(String(500), default="")
    suggested_price_toman: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)  # pending|approved|rejected
    catalog_product_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    admin_note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SubOrder(Base):
    """Read model of the orders service's vendor sub-orders (fed by suborder.upsert events)."""
    __tablename__ = "suborders"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)  # orders vendor_order id
    catalog_vendor_id: Mapped[int] = mapped_column(Integer, index=True)
    order_id: Mapped[int] = mapped_column(Integer, index=True)
    status: Mapped[str] = mapped_column(String(32), index=True)
    payment_status: Mapped[str] = mapped_column(String(16), default="unpaid")
    fulfillment_mode: Mapped[str] = mapped_column(String(32), default="vendor_direct")
    subtotal_toman: Mapped[int] = mapped_column(BigInteger, default=0)
    tracking_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    payload_json: Mapped[str] = mapped_column(Text, default="{}")
    version: Mapped[int] = mapped_column(Integer, default=0)
    notified_paid: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class ProcessedEvent(Base):
    __tablename__ = "processed_events"
    event_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    event_type: Mapped[str] = mapped_column(String(64), default="")
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class VendorNotification(Base):
    """In-app notification inbox of a vendor (always written, whatever the SMS / email state)."""
    __tablename__ = "vendor_notifications"
    __table_args__ = (UniqueConstraint("profile_id", "dedupe_key", name="uq_vendor_notification_key"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("vendor_profiles.id", ondelete="CASCADE"), index=True)
    event: Mapped[str] = mapped_column(String(64))
    group: Mapped[str] = mapped_column(String(32), default="")
    title_fa: Mapped[str] = mapped_column(String(255), default="")
    body_fa: Mapped[str] = mapped_column(Text, default="")
    link: Mapped[str] = mapped_column(String(255), default="")
    dedupe_key: Mapped[str] = mapped_column(String(160))
    channels: Mapped[str] = mapped_column(String(64), default="in_app")  # e.g. "in_app,sms,email"
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class VendorReturn(Base):
    """Phase 2b read model of return requests on this vendor's sub-orders (fed by return.upsert events)."""
    __tablename__ = "vendor_returns"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)  # orders return id
    catalog_vendor_id: Mapped[int] = mapped_column(Integer, index=True)
    order_id: Mapped[int] = mapped_column(Integer, index=True)
    vendor_order_id: Mapped[int] = mapped_column(Integer, index=True)
    status: Mapped[str] = mapped_column(String(24), index=True)
    decider: Mapped[str] = mapped_column(String(16), default="vendor")
    payload_json: Mapped[str] = mapped_column(Text, default="{}")
    version: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class VendorWholesaleRequest(Base):
    __tablename__ = "vendor_wholesale_requests"
    __table_args__ = (Index("ix_vendor_wholesale_requests_inbox", "catalog_vendor_id", "status"),)

    access_id: Mapped[int] = mapped_column(primary_key=True)
    catalog_vendor_id: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16))
    event_sequence: Mapped[int]
    snapshot_json: Mapped[str] = mapped_column(Text)


class VendorScoreSnapshot(Base):
    __tablename__ = "vendor_score_snapshot"

    vendor_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    event_sequence: Mapped[int]
    payload_json: Mapped[str] = mapped_column(Text)
