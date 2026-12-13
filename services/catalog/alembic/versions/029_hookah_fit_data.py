"""Add admin-managed hookah fit vocabulary, slots and compatibility rules."""
from alembic import op
import sqlalchemy as sa


revision = "029_hookah_fit_data"
down_revision = "028_wallet_hidden_vendor"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "fit_interfaces",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("key", sa.String(64), nullable=False),
        sa.Column("label_fa", sa.String(128), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False, server_default="enum"),
        sa.Column("unit", sa.String(32), nullable=False, server_default=""),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("key", name="uq_fit_interfaces_key"),
        sa.CheckConstraint("kind IN ('enum', 'number')", name="ck_fit_interfaces_kind"),
    )
    op.create_table(
        "fit_interface_values",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("interface_id", sa.Integer(), sa.ForeignKey("fit_interfaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("code", sa.String(96), nullable=False),
        sa.Column("label_fa", sa.String(128), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("interface_id", "code", name="uq_fit_interface_value_code"),
    )
    op.create_index("ix_fit_interface_values_interface_id", "fit_interface_values", ["interface_id"])

    op.create_table(
        "builder_slots",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("key", sa.String(64), nullable=False),
        sa.Column("label_fa", sa.String(128), nullable=False),
        sa.Column("product_type_key", sa.String(32), nullable=True),
        sa.Column("kind", sa.String(24), nullable=False, server_default="product"),
        sa.Column("is_optional", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("required_interface_keys_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("key", name="uq_builder_slots_key"),
        sa.UniqueConstraint("product_type_key", name="uq_builder_slots_product_type"),
        sa.CheckConstraint("kind IN ('product', 'flavor_suggest')", name="ck_builder_slots_kind"),
    )

    op.create_table(
        "slot_rules",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("slot_a_id", sa.Integer(), sa.ForeignKey("builder_slots.id", ondelete="CASCADE"), nullable=False),
        sa.Column("value_a_id", sa.Integer(), sa.ForeignKey("fit_interface_values.id", ondelete="CASCADE"), nullable=False),
        sa.Column("slot_b_id", sa.Integer(), sa.ForeignKey("builder_slots.id", ondelete="CASCADE"), nullable=False),
        sa.Column("value_b_id", sa.Integer(), sa.ForeignKey("fit_interface_values.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("reason_fa", sa.String(512), nullable=False, server_default=""),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("slot_a_id", "value_a_id", "slot_b_id", "value_b_id", name="uq_slot_rule_pair"),
        sa.CheckConstraint("status IN ('compatible', 'needs_adapter', 'incompatible', 'unknown')", name="ck_slot_rules_status"),
    )
    for column in ("slot_a_id", "value_a_id", "slot_b_id", "value_b_id"):
        op.create_index(f"ix_slot_rules_{column}", "slot_rules", [column])

    op.create_table(
        "compat_overrides",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("product_a_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="CASCADE"), nullable=False),
        sa.Column("product_b_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("reason_fa", sa.String(512), nullable=False, server_default=""),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("product_a_id", "product_b_id", name="uq_compat_override_products"),
        sa.CheckConstraint("product_a_id < product_b_id", name="ck_compat_override_product_order"),
        sa.CheckConstraint("status IN ('compatible', 'needs_adapter', 'incompatible', 'unknown')", name="ck_compat_overrides_status"),
    )
    for column in ("product_a_id", "product_b_id"):
        op.create_index(f"ix_compat_overrides_{column}", "compat_overrides", [column])


def downgrade() -> None:
    for column in ("product_b_id", "product_a_id"):
        op.drop_index(f"ix_compat_overrides_{column}", table_name="compat_overrides")
    op.drop_table("compat_overrides")

    for column in ("value_b_id", "slot_b_id", "value_a_id", "slot_a_id"):
        op.drop_index(f"ix_slot_rules_{column}", table_name="slot_rules")
    op.drop_table("slot_rules")
    op.drop_table("builder_slots")
    op.drop_index("ix_fit_interface_values_interface_id", table_name="fit_interface_values")
    op.drop_table("fit_interface_values")
    op.drop_table("fit_interfaces")
