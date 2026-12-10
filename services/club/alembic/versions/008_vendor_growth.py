"""Vendor tiers, rebates, campaigns, discounts, placements and affiliate bonuses."""
from alembic import op
import sqlalchemy as sa

revision = "008_vendor_growth"
down_revision = "007_vendor_program"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("club_order_sync", sa.Column("vendor_id", sa.Integer(), nullable=True))
    op.add_column("club_order_sync", sa.Column("commission_base_toman", sa.BigInteger(), nullable=False, server_default="0"))
    op.add_column("club_order_sync", sa.Column("commission_period", sa.String(12), nullable=False, server_default=""))
    op.add_column("club_order_sync", sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_club_order_sync_vendor_id", "club_order_sync", ["vendor_id"])
    op.create_index("ix_club_order_sync_commission_period", "club_order_sync", ["commission_period"])
    op.create_index("ix_club_order_sync_delivered_at", "club_order_sync", ["delivered_at"])

    op.create_table(
        "vendor_tiers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(32), nullable=False, unique=True),
        sa.Column("name_fa", sa.String(80), nullable=False),
        sa.Column("min_delivered", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("min_sales_toman", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("min_score", sa.Float(), nullable=True),
        sa.Column("max_cancel_rate_bp", sa.Integer(), nullable=True),
        sa.Column("max_late_rate_bp", sa.Integer(), nullable=True),
        sa.Column("max_return_rate_bp", sa.Integer(), nullable=True),
        sa.Column("min_age_days", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("commission_rebate_pct", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("featured_slots", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("badge_fa", sa.String(80), nullable=False, server_default=""),
        sa.Column("support_priority", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.CheckConstraint("min_delivered >= 0 AND min_sales_toman >= 0 AND min_age_days >= 0", name="ck_vendor_tier_min_metrics"),
        sa.CheckConstraint("commission_rebate_pct BETWEEN 0 AND 100", name="ck_vendor_tier_rebate_pct"),
    )
    op.create_table(
        "vendor_status",
        sa.Column("vendor_id", sa.Integer(), primary_key=True),
        sa.Column("tier_id", sa.Integer(), nullable=True, index=True),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("metrics_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("next_eval_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("manual_override_tier_id", sa.Integer(), nullable=True, index=True),
        sa.Column("override_reason", sa.Text(), nullable=False, server_default=""),
    )
    op.create_table(
        "vendor_rebates",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("vendor_id", sa.Integer(), nullable=False, index=True),
        sa.Column("period_key", sa.String(24), nullable=False, index=True),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("commission_base_toman", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("pct", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("amount_toman", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("ledger_ref_key", sa.String(96), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="computed", index=True),
        sa.Column("posted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("commission_base_toman >= 0 AND pct BETWEEN 0 AND 100 AND amount_toman >= 0", name="ck_vendor_rebate_amount"),
        sa.UniqueConstraint("ledger_ref_key", name="uq_vendor_rebate_ledger_ref"),
    )
    op.create_table(
        "vendor_campaigns",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("params_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_table(
        "vendor_campaign_enrollments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("campaign_id", sa.Integer(), nullable=False, index=True),
        sa.Column("vendor_id", sa.Integer(), nullable=False, index=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("campaign_id", "vendor_id", name="uq_vendor_campaign_enrollment"),
    )
    op.create_table(
        "vendor_b2b_tier_discounts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("vendor_id", sa.Integer(), nullable=False, index=True),
        sa.Column("b2b_tier_id", sa.Integer(), nullable=False, index=True),
        sa.Column("extra_pct", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.UniqueConstraint("vendor_id", "b2b_tier_id", name="uq_vendor_b2b_tier_discount"),
        sa.CheckConstraint("extra_pct BETWEEN 0 AND 100", name="ck_vendor_b2b_discount_pct"),
    )
    op.create_table(
        "featured_slots",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("vendor_id", sa.Integer(), nullable=False, index=True),
        sa.Column("product_id", sa.Integer(), nullable=True, index=True),
        sa.Column("offer_id", sa.Integer(), nullable=True, index=True),
        sa.Column("placement", sa.String(16), nullable=False),
        sa.Column("category_id", sa.Integer(), nullable=True, index=True),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="inactive", index=True),
        sa.CheckConstraint("placement IN ('home', 'category')", name="ck_featured_slot_placement"),
        sa.CheckConstraint("source IN ('tier', 'plan', 'admin')", name="ck_featured_slot_source"),
    )
    op.create_table(
        "vendor_affiliate_bonus",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("vendor_id", sa.Integer(), nullable=False, index=True),
        sa.Column("scope", sa.String(16), nullable=False),
        sa.Column("scope_id", sa.Integer(), nullable=True),
        sa.Column("extra_bp", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.CheckConstraint("scope IN ('all', 'category', 'product') AND extra_bp >= 0", name="ck_vendor_affiliate_bonus_scope"),
    )


def downgrade():
    op.drop_table("vendor_affiliate_bonus")
    op.drop_table("featured_slots")
    op.drop_table("vendor_b2b_tier_discounts")
    op.drop_table("vendor_campaign_enrollments")
    op.drop_table("vendor_campaigns")
    op.drop_table("vendor_rebates")
    op.drop_table("vendor_status")
    op.drop_table("vendor_tiers")
    op.drop_index("ix_club_order_sync_delivered_at", table_name="club_order_sync")
    op.drop_index("ix_club_order_sync_commission_period", table_name="club_order_sync")
    op.drop_index("ix_club_order_sync_vendor_id", table_name="club_order_sync")
    op.drop_column("club_order_sync", "delivered_at")
    op.drop_column("club_order_sync", "commission_period")
    op.drop_column("club_order_sync", "commission_base_toman")
    op.drop_column("club_order_sync", "vendor_id")
