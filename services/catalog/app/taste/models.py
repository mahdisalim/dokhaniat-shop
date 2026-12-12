"""Admin-managed taste dimensions, product tags and test-type rules."""
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class TasteDimension(Base):
    __tablename__ = "taste_dimensions"
    __table_args__ = (UniqueConstraint("key", name="uq_taste_dimensions_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(48), nullable=False)
    label_fa: Mapped[str] = mapped_column(String(128), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TasteTagMap(Base):
    """Maps a typed product-spec value into an admin-defined taste tag."""
    __tablename__ = "taste_tag_maps"
    __table_args__ = (
        UniqueConstraint(
            "product_type_key", "source_field_key", "source_value", "dimension_key",
            name="uq_taste_tag_map_source",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_type_key: Mapped[str] = mapped_column(
        String(32), ForeignKey("product_types.key", ondelete="CASCADE", name="fk_taste_tag_maps_product_type_key"),
        nullable=False, index=True,
    )
    source_field_key: Mapped[str] = mapped_column(String(64), nullable=False)
    source_value: Mapped[str] = mapped_column(String(128), nullable=False)
    dimension_key: Mapped[str] = mapped_column(
        String(48), ForeignKey("taste_dimensions.key", ondelete="CASCADE"), nullable=False, index=True
    )
    tag_key: Mapped[str] = mapped_column(String(64), nullable=False)
    label_fa: Mapped[str] = mapped_column(String(128), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TasteProductTag(Base):
    """An admin-assigned normalized tag on one catalog product."""
    __tablename__ = "taste_product_tags"
    __table_args__ = (
        UniqueConstraint("product_id", "dimension_key", "tag_key", name="uq_taste_product_tag"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dimension_key: Mapped[str] = mapped_column(
        String(48), ForeignKey("taste_dimensions.key", ondelete="CASCADE"), nullable=False, index=True
    )
    tag_key: Mapped[str] = mapped_column(String(64), nullable=False)
    label_fa: Mapped[str] = mapped_column(String(128), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TasteTypeRule(Base):
    """Product-family mappings and admin-configured answer-to-type scores."""
    __tablename__ = "taste_type_rules"
    __table_args__ = (
        CheckConstraint("rule_kind IN ('product_mapping', 'answer_score')", name="ck_taste_type_rules_kind"),
        CheckConstraint(
            "(rule_kind = 'product_mapping' AND product_type_key IS NOT NULL AND dimension_key IS NULL AND option_value IS NULL AND score IS NULL) "
            "OR (rule_kind = 'answer_score' AND product_type_key IS NULL AND dimension_key IS NOT NULL AND option_value IS NOT NULL AND score IS NOT NULL)",
            name="ck_taste_type_rules_shape",
        ),
        Index(
            "uq_taste_type_rule_product_mapping", "test_type_key", "product_type_key", unique=True,
            sqlite_where=text("rule_kind = 'product_mapping'"),
            postgresql_where=text("rule_kind = 'product_mapping'"),
        ),
        Index(
            "uq_taste_type_rule_answer_score", "test_type_key", "dimension_key", "option_value", unique=True,
            sqlite_where=text("rule_kind = 'answer_score'"),
            postgresql_where=text("rule_kind = 'answer_score'"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    test_type_key: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    rule_kind: Mapped[str] = mapped_column(String(24), nullable=False)
    product_type_key: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("product_types.key", ondelete="CASCADE", name="fk_taste_type_rules_product_type_key"),
        nullable=True,
    )
    dimension_key: Mapped[str | None] = mapped_column(
        String(48), ForeignKey("taste_dimensions.key", ondelete="CASCADE"), nullable=True, index=True
    )
    option_value: Mapped[str | None] = mapped_column(String(128), nullable=True)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TasteSetting(Base):
    __tablename__ = "taste_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value_json: Mapped[str] = mapped_column(Text, nullable=False, default="null")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
