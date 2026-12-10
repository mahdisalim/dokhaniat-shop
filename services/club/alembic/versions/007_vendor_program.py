"""Add vendor membership program and paid plans."""
from alembic import op
import sqlalchemy as sa

revision = "007_vendor_program"
down_revision = "006_wholesale_tiers"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("club_settings", sa.Column("vendor_program_enabled", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_table(
        "vendor_plan_levels",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(48), nullable=False, unique=True),
        sa.Column("title_fa", sa.String(120), nullable=False),
        sa.Column("description_fa", sa.Text(), nullable=False, server_default=""),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_vendor_plan_levels_code", "vendor_plan_levels", ["code"])
    op.create_table(
        "vendor_plan_prices",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("level_id", sa.Integer(), nullable=False),
        sa.Column("duration_months", sa.Integer(), nullable=False),
        sa.Column("price_toman", sa.BigInteger(), nullable=False),
        sa.Column("discount_type", sa.String(16), nullable=False, server_default="none"),
        sa.Column("discount_value", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("discount_starts_at", sa.DateTime(timezone=True)),
        sa.Column("discount_ends_at", sa.DateTime(timezone=True)),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.UniqueConstraint("level_id", "duration_months", name="uq_vendor_plan_price_duration"),
        sa.CheckConstraint("duration_months IN (1, 3, 12)", name="ck_vendor_plan_price_duration"),
        sa.CheckConstraint("price_toman >= 0", name="ck_vendor_plan_price_nonnegative"),
    )
    op.create_index("ix_vendor_plan_prices_level_id", "vendor_plan_prices", ["level_id"])
    op.create_table(
        "vendor_plan_level_perks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("level_id", sa.Integer(), nullable=False),
        sa.Column("type", sa.String(32), nullable=False),
        sa.Column("params_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_index("ix_vendor_plan_level_perks_level_id", "vendor_plan_level_perks", ["level_id"])
    op.create_table(
        "vendor_plan_subscriptions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("vendor_id", sa.Integer(), nullable=False),
        sa.Column("level_id", sa.Integer(), nullable=False),
        sa.Column("duration_months", sa.Integer(), nullable=False),
        sa.Column("anchor_day", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("source", sa.String(16), nullable=False, server_default="purchase"),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    for column in ("vendor_id", "level_id", "status", "ends_at"):
        op.create_index(f"ix_vendor_plan_subscriptions_{column}", "vendor_plan_subscriptions", [column])
    op.create_table(
        "vendor_plan_purchases",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("vendor_id", sa.Integer(), nullable=False),
        sa.Column("payer_user_id", sa.Integer(), nullable=False),
        sa.Column("level_id", sa.Integer(), nullable=False),
        sa.Column("vendor_plan_price_id", sa.Integer(), nullable=False),
        sa.Column("duration_months", sa.Integer(), nullable=False),
        sa.Column("base_price_toman", sa.BigInteger(), nullable=False),
        sa.Column("discount_type", sa.String(16), nullable=False),
        sa.Column("discount_value", sa.BigInteger(), nullable=False),
        sa.Column("final_price_toman", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="created"),
        sa.Column("payment_id", sa.Integer()),
        sa.Column("idempotency_key", sa.String(80), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("paid_at", sa.DateTime(timezone=True)),
        sa.Column("subscription_id", sa.Integer()),
        sa.Column("starts_at_snapshot", sa.DateTime(timezone=True)),
        sa.Column("ends_at_snapshot", sa.DateTime(timezone=True)),
        sa.Column("anchor_day_snapshot", sa.Integer()),
        sa.Column("snapshot_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("vendor_id", "idempotency_key", name="uq_vendor_plan_purchase_idempotency"),
    )
    for column in ("vendor_id", "status", "expires_at"):
        op.create_index(f"ix_vendor_plan_purchases_{column}", "vendor_plan_purchases", [column])
    op.create_table(
        "vendor_member_programs",
        sa.Column("vendor_id", sa.Integer(), primary_key=True),
        sa.Column("member_prices_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("member_free_shipping", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("wholesale_extra_pct", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("joined_at", sa.DateTime(timezone=True)),
        sa.Column("terms_version", sa.String(32), nullable=False, server_default=""),
        sa.Column("left_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("wholesale_extra_pct BETWEEN 0 AND 100", name="ck_vendor_member_program_wholesale_pct"),
    )


def downgrade():
    op.drop_column("club_settings", "vendor_program_enabled")
    op.drop_table("vendor_member_programs")
    for column in ("expires_at", "status", "vendor_id"):
        op.drop_index(f"ix_vendor_plan_purchases_{column}", table_name="vendor_plan_purchases")
    op.drop_table("vendor_plan_purchases")
    for column in ("ends_at", "status", "level_id", "vendor_id"):
        op.drop_index(f"ix_vendor_plan_subscriptions_{column}", table_name="vendor_plan_subscriptions")
    op.drop_table("vendor_plan_subscriptions")
    op.drop_index("ix_vendor_plan_level_perks_level_id", table_name="vendor_plan_level_perks")
    op.drop_table("vendor_plan_level_perks")
    op.drop_index("ix_vendor_plan_prices_level_id", table_name="vendor_plan_prices")
    op.drop_table("vendor_plan_prices")
    op.drop_index("ix_vendor_plan_levels_code", table_name="vendor_plan_levels")
    op.drop_table("vendor_plan_levels")
