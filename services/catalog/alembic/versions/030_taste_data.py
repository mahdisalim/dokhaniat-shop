"""Add admin-managed taste dimensions, product tags and test-type rules."""
from alembic import op
import sqlalchemy as sa


revision = "030_taste_data"
down_revision = "029_hookah_fit_data"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "taste_dimensions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("key", sa.String(48), nullable=False),
        sa.Column("label_fa", sa.String(128), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("key", name="uq_taste_dimensions_key"),
    )
    op.create_table(
        "taste_tag_maps",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "product_type_key", sa.String(32),
            sa.ForeignKey("product_types.key", name="fk_taste_tag_maps_product_type_key", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("source_field_key", sa.String(64), nullable=False),
        sa.Column("source_value", sa.String(128), nullable=False),
        sa.Column("dimension_key", sa.String(48), sa.ForeignKey("taste_dimensions.key", ondelete="CASCADE"), nullable=False),
        sa.Column("tag_key", sa.String(64), nullable=False),
        sa.Column("label_fa", sa.String(128), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("product_type_key", "source_field_key", "source_value", "dimension_key", name="uq_taste_tag_map_source"),
    )
    op.create_index("ix_taste_tag_maps_product_type_key", "taste_tag_maps", ["product_type_key"])
    op.create_index("ix_taste_tag_maps_dimension_key", "taste_tag_maps", ["dimension_key"])

    op.create_table(
        "taste_product_tags",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="CASCADE"), nullable=False),
        sa.Column("dimension_key", sa.String(48), sa.ForeignKey("taste_dimensions.key", ondelete="CASCADE"), nullable=False),
        sa.Column("tag_key", sa.String(64), nullable=False),
        sa.Column("label_fa", sa.String(128), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("product_id", "dimension_key", "tag_key", name="uq_taste_product_tag"),
    )
    op.create_index("ix_taste_product_tags_product_id", "taste_product_tags", ["product_id"])
    op.create_index("ix_taste_product_tags_dimension_key", "taste_product_tags", ["dimension_key"])

    op.create_table(
        "taste_type_rules",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("test_type_key", sa.String(32), nullable=False),
        sa.Column("rule_kind", sa.String(24), nullable=False),
        sa.Column(
            "product_type_key", sa.String(32),
            sa.ForeignKey("product_types.key", name="fk_taste_type_rules_product_type_key", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("dimension_key", sa.String(48), sa.ForeignKey("taste_dimensions.key", ondelete="CASCADE"), nullable=True),
        sa.Column("option_value", sa.String(128), nullable=True),
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("rule_kind IN ('product_mapping', 'answer_score')", name="ck_taste_type_rules_kind"),
        sa.CheckConstraint(
            "(rule_kind = 'product_mapping' AND product_type_key IS NOT NULL AND dimension_key IS NULL AND option_value IS NULL AND score IS NULL) "
            "OR (rule_kind = 'answer_score' AND product_type_key IS NULL AND dimension_key IS NOT NULL AND option_value IS NOT NULL AND score IS NOT NULL)",
            name="ck_taste_type_rules_shape",
        ),
    )
    op.create_index("ix_taste_type_rules_test_type_key", "taste_type_rules", ["test_type_key"])
    op.create_index("ix_taste_type_rules_dimension_key", "taste_type_rules", ["dimension_key"])
    op.create_index(
        "uq_taste_type_rule_product_mapping", "taste_type_rules", ["test_type_key", "product_type_key"],
        unique=True, postgresql_where=sa.text("rule_kind = 'product_mapping'"),
        sqlite_where=sa.text("rule_kind = 'product_mapping'"),
    )
    op.create_index(
        "uq_taste_type_rule_answer_score", "taste_type_rules", ["test_type_key", "dimension_key", "option_value"],
        unique=True, postgresql_where=sa.text("rule_kind = 'answer_score'"),
        sqlite_where=sa.text("rule_kind = 'answer_score'"),
    )

    op.create_table(
        "taste_settings",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("value_json", sa.Text(), nullable=False, server_default="null"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("taste_settings")
    op.drop_index("uq_taste_type_rule_answer_score", table_name="taste_type_rules")
    op.drop_index("uq_taste_type_rule_product_mapping", table_name="taste_type_rules")
    op.drop_index("ix_taste_type_rules_dimension_key", table_name="taste_type_rules")
    op.drop_index("ix_taste_type_rules_test_type_key", table_name="taste_type_rules")
    op.drop_table("taste_type_rules")
    op.drop_index("ix_taste_product_tags_dimension_key", table_name="taste_product_tags")
    op.drop_index("ix_taste_product_tags_product_id", table_name="taste_product_tags")
    op.drop_table("taste_product_tags")
    op.drop_index("ix_taste_tag_maps_dimension_key", table_name="taste_tag_maps")
    op.drop_index("ix_taste_tag_maps_product_type_key", table_name="taste_tag_maps")
    op.drop_table("taste_tag_maps")
    op.drop_table("taste_dimensions")
