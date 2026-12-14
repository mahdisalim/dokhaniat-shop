"""Admin-managed taste dimensions, product tags and test-type rules."""
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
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


class TasteTest(Base):
    __tablename__ = "taste_tests"
    __table_args__ = (UniqueConstraint("key", name="uq_taste_tests_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(32), nullable=False)
    title_fa: Mapped[str] = mapped_column(String(160), nullable=False)
    description_fa: Mapped[str] = mapped_column(Text, nullable=False, default="")
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class TasteQuestion(Base):
    __tablename__ = "taste_questions"
    __table_args__ = (
        UniqueConstraint("test_key", "key", name="uq_taste_question_test_key"),
        CheckConstraint("answer_kind IN ('single', 'multiple')", name="ck_taste_question_answer_kind"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    test_key: Mapped[str] = mapped_column(
        String(32), ForeignKey("taste_tests.key", ondelete="CASCADE"), nullable=False, index=True
    )
    key: Mapped[str] = mapped_column(String(48), nullable=False)
    dimension_key: Mapped[str] = mapped_column(
        String(48), ForeignKey("taste_dimensions.key", ondelete="RESTRICT"), nullable=False, index=True
    )
    label_fa: Mapped[str] = mapped_column(String(255), nullable=False)
    answer_kind: Mapped[str] = mapped_column(String(16), nullable=False, default="single")
    skip_if_answered: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    allow_unsure: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    help_fa: Mapped[str] = mapped_column(Text, nullable=False, default="")
    branch_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TasteOption(Base):
    __tablename__ = "taste_options"
    __table_args__ = (UniqueConstraint("question_id", "value", name="uq_taste_option_question_value"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    question_id: Mapped[int] = mapped_column(
        ForeignKey("taste_questions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    value: Mapped[str] = mapped_column(String(128), nullable=False)
    label_fa: Mapped[str] = mapped_column(String(160), nullable=False)
    effects_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TasteResult(Base):
    __tablename__ = "taste_results"
    __table_args__ = (
        CheckConstraint(
            "(user_id IS NOT NULL AND guest_token IS NULL) OR (user_id IS NULL AND guest_token IS NOT NULL)",
            name="ck_taste_result_owner",
        ),
        Index(
            "uq_taste_result_active_user_test", "user_realm", "user_id", "test_key", unique=True,
            sqlite_where=text("is_active = 1"), postgresql_where=text("is_active = true"),
        ),
        Index(
            "uq_taste_result_active_guest_test", "guest_token", "test_key", unique=True,
            sqlite_where=text("is_active = 1"), postgresql_where=text("is_active = true"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    user_realm: Mapped[str] = mapped_column(String(16), nullable=False, default="customer", server_default="customer", index=True)
    guest_token: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    test_key: Mapped[str] = mapped_column(
        String(32), ForeignKey("taste_tests.key", ondelete="CASCADE"), nullable=False, index=True
    )
    answers_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    profile_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    recs_snapshot_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    replaced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class TasteBuilderEventDaily(Base):
    """Anonymous daily event counters; the model deliberately has no visitor or answer fields."""
    __tablename__ = "taste_builder_event_daily"
    __table_args__ = (
        UniqueConstraint(
            "day", "event_name", "test_key", "entry_key", "question_key", "slot_key", "warning_code",
            name="uq_taste_builder_event_daily_bucket",
        ),
        CheckConstraint("count > 0", name="ck_taste_builder_event_daily_count"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    day: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    event_name: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    test_key: Mapped[str] = mapped_column(String(32), nullable=False, default="", server_default="")
    entry_key: Mapped[str] = mapped_column(String(32), nullable=False, default="", server_default="")
    question_key: Mapped[str] = mapped_column(String(48), nullable=False, default="", server_default="")
    slot_key: Mapped[str] = mapped_column(String(64), nullable=False, default="", server_default="")
    warning_code: Mapped[str] = mapped_column(String(32), nullable=False, default="", server_default="")
    count: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
