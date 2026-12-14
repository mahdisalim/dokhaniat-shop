"""Admin-managed fit vocabulary and rules for the hookah builder."""
from datetime import datetime

from sqlalchemy import (
    Boolean,
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class FitInterface(Base):
    __tablename__ = "fit_interfaces"
    __table_args__ = (
        CheckConstraint("kind IN ('enum', 'number')", name="ck_fit_interfaces_kind"),
        UniqueConstraint("key", name="uq_fit_interfaces_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(64), nullable=False)
    label_fa: Mapped[str] = mapped_column(String(128), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False, default="enum")
    unit: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class FitInterfaceValue(Base):
    __tablename__ = "fit_interface_values"
    __table_args__ = (
        UniqueConstraint("interface_id", "code", name="uq_fit_interface_value_code"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    interface_id: Mapped[int] = mapped_column(
        ForeignKey("fit_interfaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(String(96), nullable=False)
    label_fa: Mapped[str] = mapped_column(String(128), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class BuilderSlot(Base):
    __tablename__ = "builder_slots"
    __table_args__ = (
        CheckConstraint("kind IN ('product', 'flavor_suggest')", name="ck_builder_slots_kind"),
        UniqueConstraint("key", name="uq_builder_slots_key"),
        UniqueConstraint("product_type_key", name="uq_builder_slots_product_type"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(64), nullable=False)
    label_fa: Mapped[str] = mapped_column(String(128), nullable=False)
    product_type_key: Mapped[str | None] = mapped_column(String(32), nullable=True)
    kind: Mapped[str] = mapped_column(String(24), nullable=False, default="product")
    is_optional: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    required_interface_keys_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SlotRule(Base):
    __tablename__ = "slot_rules"
    __table_args__ = (
        UniqueConstraint(
            "slot_a_id", "value_a_id", "slot_b_id", "value_b_id", name="uq_slot_rule_pair"
        ),
        CheckConstraint(
            "status IN ('compatible', 'needs_adapter', 'incompatible', 'unknown')",
            name="ck_slot_rules_status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slot_a_id: Mapped[int] = mapped_column(
        ForeignKey("builder_slots.id", ondelete="CASCADE"), nullable=False, index=True
    )
    value_a_id: Mapped[int] = mapped_column(
        ForeignKey("fit_interface_values.id", ondelete="CASCADE"), nullable=False, index=True
    )
    slot_b_id: Mapped[int] = mapped_column(
        ForeignKey("builder_slots.id", ondelete="CASCADE"), nullable=False, index=True
    )
    value_b_id: Mapped[int] = mapped_column(
        ForeignKey("fit_interface_values.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    reason_fa: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CompatOverride(Base):
    __tablename__ = "compat_overrides"
    __table_args__ = (
        UniqueConstraint("product_a_id", "product_b_id", name="uq_compat_override_products"),
        CheckConstraint("product_a_id < product_b_id", name="ck_compat_override_product_order"),
        CheckConstraint(
            "status IN ('compatible', 'needs_adapter', 'incompatible', 'unknown')",
            name="ck_compat_overrides_status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_a_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_b_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    reason_fa: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class HookahBuild(Base):
    """A saved hookah set. User and guest ownership are scalar references across services."""
    __tablename__ = "hookah_build"
    __table_args__ = (
        CheckConstraint("source IN ('user', 'admin', 'creator')", name="ck_hookah_build_source"),
        CheckConstraint("status IN ('draft', 'pending', 'published')", name="ck_hookah_build_status"),
        CheckConstraint("price_snapshot_toman >= 0", name="ck_hookah_build_price_snapshot"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    share_code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True, index=True)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    user_realm: Mapped[str] = mapped_column(String(16), nullable=False, default="customer", server_default="customer", index=True)
    guest_token: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="admin")
    creator_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)
    title_fa: Mapped[str] = mapped_column(String(255), nullable=False)
    slots_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    price_snapshot_toman: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    is_public: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class HookahBuilderSettings(Base):
    """Admin-controlled publication policy for hookah builds."""
    __tablename__ = "hookah_builder_settings"
    __table_args__ = (
        CheckConstraint("unknown_policy IN ('block', 'allow_with_warning')", name="ck_hookah_builder_unknown_policy"),
        CheckConstraint("min_slot_coverage_for_publish BETWEEN 0 AND 100", name="ck_hookah_builder_min_coverage"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    unknown_policy: Mapped[str] = mapped_column(String(24), nullable=False, default="allow_with_warning", server_default="allow_with_warning")
    min_slot_coverage_for_publish: Mapped[int] = mapped_column(Integer, nullable=False, default=100, server_default="100")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
