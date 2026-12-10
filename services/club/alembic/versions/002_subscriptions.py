"""Customer subscription plans, price matrix, purchases and perk reservations."""
from alembic import op
import sqlalchemy as sa

revision = "002_subscriptions"
down_revision = "001_foundation"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("club_order_sync", sa.Column("cashback_points_planned", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("club_order_sync", sa.Column("cashback_period", sa.String(12), nullable=False, server_default=""))
    op.create_table(
        "plan_levels",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(48), nullable=False, unique=True),
        sa.Column("title_fa", sa.String(120), nullable=False),
        sa.Column("description_fa", sa.Text(), nullable=False, server_default=""),
        sa.Column("trial_days", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("featured", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_plan_levels_code", "plan_levels", ["code"])
    op.create_table(
        "sub_plan_perks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("level_id", sa.Integer(), nullable=False),
        sa.Column("type", sa.String(32), nullable=False),
        sa.Column("params_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.UniqueConstraint("level_id", "type", name="uq_sub_plan_perk_type"),
    )
    op.create_index("ix_sub_plan_perks_level_id", "sub_plan_perks", ["level_id"])
    op.create_table(
        "plan_prices",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("level_id", sa.Integer(), nullable=False),
        sa.Column("duration_months", sa.Integer(), nullable=False),
        sa.Column("price_toman", sa.BigInteger(), nullable=False),
        sa.Column("discount_type", sa.String(16), nullable=False, server_default="none"),
        sa.Column("discount_value", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("discount_starts_at", sa.DateTime(timezone=True)),
        sa.Column("discount_ends_at", sa.DateTime(timezone=True)),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("duration_months IN (1, 3, 12)", name="ck_plan_prices_duration"),
        sa.CheckConstraint("price_toman >= 0", name="ck_plan_prices_price_nonnegative"),
        sa.UniqueConstraint("level_id", "duration_months", name="uq_plan_price_level_duration"),
    )
    op.create_index("ix_plan_prices_level_id", "plan_prices", ["level_id"])
    op.create_table(
        "subscriptions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("level_id", sa.Integer(), nullable=False),
        sa.Column("anchor_day", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("source", sa.String(16), nullable=False, server_default="purchase"),
        sa.Column("duration_months", sa.Integer(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("duration_months IN (1, 3, 12)", name="ck_subscriptions_duration"),
        sa.CheckConstraint("anchor_day BETWEEN 1 AND 31", name="ck_subscriptions_anchor_day"),
    )
    op.create_index("ix_subscriptions_user_id", "subscriptions", ["user_id"])
    op.create_index("ix_subscriptions_level_id", "subscriptions", ["level_id"])
    op.create_index("ix_subscriptions_status", "subscriptions", ["status"])
    op.create_index("ix_subscriptions_ends_at", "subscriptions", ["ends_at"])
    op.create_table(
        "sub_purchases",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("level_id", sa.Integer(), nullable=False),
        sa.Column("plan_price_id", sa.Integer(), nullable=False),
        sa.Column("duration_months", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False, server_default="new"),
        sa.Column("base_price_toman", sa.BigInteger(), nullable=False),
        sa.Column("discount_type", sa.String(16), nullable=False, server_default="none"),
        sa.Column("discount_value", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("final_price_toman", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="created"),
        sa.Column("payment_id", sa.Integer()),
        sa.Column("idempotency_key", sa.String(80), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("paid_at", sa.DateTime(timezone=True)),
        sa.Column("subscription_id", sa.Integer()),
        sa.Column("age_confirmed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("starts_at_snapshot", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at_snapshot", sa.DateTime(timezone=True), nullable=False),
        sa.Column("anchor_day_snapshot", sa.Integer(), nullable=False),
        sa.Column("snapshot_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("duration_months IN (1, 3, 12)", name="ck_sub_purchases_duration"),
        sa.UniqueConstraint("user_id", "idempotency_key", name="uq_sub_purchase_idempotency"),
    )
    op.create_index("ix_sub_purchases_user_id", "sub_purchases", ["user_id"])
    op.create_index("ix_sub_purchases_status", "sub_purchases", ["status"])
    op.create_index("ix_sub_purchases_expires_at", "sub_purchases", ["expires_at"])
    op.create_table(
        "sub_perk_usage",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("subscription_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("perk_type", sa.String(32), nullable=False),
        sa.Column("period_key", sa.String(12), nullable=False),
        sa.Column("order_id", sa.Integer()),
        sa.Column("vendor_id", sa.Integer()),
        sa.Column("vendor_order_id", sa.Integer()),
        sa.Column("checkout_token", sa.String(80), nullable=False),
        sa.Column("amount_toman", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("funded_by", sa.String(16), nullable=False, server_default="platform"),
        sa.Column("status", sa.String(16), nullable=False, server_default="reserved"),
        sa.Column("reserved_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("perk_type", "vendor_order_id", name="uq_sub_perk_vendor_order"),
    )
    for column in ("subscription_id", "user_id", "checkout_token", "status", "reserved_until"):
        op.create_index(f"ix_sub_perk_usage_{column}", "sub_perk_usage", [column])
    op.create_table(
        "early_access_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("product_id", sa.Integer(), nullable=False),
        sa.Column("offer_id", sa.Integer()),
        sa.Column("public_starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Integer()),
        sa.Column("note", sa.String(255), nullable=False, server_default=""),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.create_index("ix_early_access_items_product_id", "early_access_items", ["product_id"])
    op.create_index("ix_early_access_items_public_starts_at", "early_access_items", ["public_starts_at"])


def downgrade():
    op.drop_column("club_order_sync", "cashback_period")
    op.drop_column("club_order_sync", "cashback_points_planned")
    op.drop_index("ix_early_access_items_public_starts_at", table_name="early_access_items")
    op.drop_index("ix_early_access_items_product_id", table_name="early_access_items")
    op.drop_table("early_access_items")
    for column in ("reserved_until", "status", "checkout_token", "user_id", "subscription_id"):
        op.drop_index(f"ix_sub_perk_usage_{column}", table_name="sub_perk_usage")
    op.drop_table("sub_perk_usage")
    for name in ("ix_sub_purchases_expires_at", "ix_sub_purchases_status", "ix_sub_purchases_user_id"):
        op.drop_index(name, table_name="sub_purchases")
    op.drop_table("sub_purchases")
    for name in ("ix_subscriptions_ends_at", "ix_subscriptions_status", "ix_subscriptions_level_id", "ix_subscriptions_user_id"):
        op.drop_index(name, table_name="subscriptions")
    op.drop_table("subscriptions")
    op.drop_index("ix_plan_prices_level_id", table_name="plan_prices")
    op.drop_table("plan_prices")
    op.drop_index("ix_sub_plan_perks_level_id", table_name="sub_plan_perks")
    op.drop_table("sub_plan_perks")
    op.drop_index("ix_plan_levels_code", table_name="plan_levels")
    op.drop_table("plan_levels")
