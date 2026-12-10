"""Affiliate partner, links, attribution, commissions and payouts."""
from alembic import op
import sqlalchemy as sa

revision = "006_affiliate"
down_revision = "005_vendor_program"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("club_settings", sa.Column("affiliate_enabled", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("club_settings", sa.Column("affiliate_attribution_days", sa.Integer(), nullable=False, server_default="30"))
    op.add_column("club_settings", sa.Column("affiliate_points_per_toman", sa.Integer(), nullable=False, server_default="1"))
    op.create_table("aff_partners",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("user_id", sa.Integer(), nullable=False, unique=True),
        sa.Column("kind", sa.String(16), nullable=False, server_default="customer"), sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("age_confirmed_at", sa.DateTime(timezone=True)), sa.Column("payout_mode", sa.String(16), nullable=False, server_default="points"),
        sa.Column("bank_details_json", sa.Text(), nullable=False, server_default="{}"), sa.Column("suspended_reason", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_index("ix_aff_partners_user_id", "aff_partners", ["user_id"])
    op.create_index("ix_aff_partners_status", "aff_partners", ["status"])
    op.create_table("aff_levels", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("code", sa.String(32), nullable=False, unique=True),
        sa.Column("name_fa", sa.String(80), nullable=False), sa.Column("min_orders", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("bonus_percent", sa.Integer(), nullable=False, server_default="0"), sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.create_table("aff_category_rates", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("category_id", sa.Integer(), unique=True),
        sa.Column("rate_percent", sa.Integer(), nullable=False, server_default="0"), sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.create_table("aff_links", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("partner_id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(32), nullable=False, unique=True), sa.Column("target_path", sa.String(500), nullable=False, server_default="/"),
        sa.Column("product_id", sa.Integer()), sa.Column("vendor_id", sa.Integer()), sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    for t,c in [("aff_links","partner_id"),("aff_links","code")]: op.create_index(f"ix_{t}_{c}",t,[c])
    op.create_table("aff_clicks", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("link_id", sa.Integer(), nullable=False),
        sa.Column("ip_hash", sa.String(64), nullable=False, server_default=""), sa.Column("ua_hash", sa.String(64), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_index("ix_aff_clicks_link_id", "aff_clicks", ["link_id"]); op.create_index("ix_aff_clicks_created_at", "aff_clicks", ["created_at"])
    op.create_table("aff_attributions", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("link_id", sa.Integer(), nullable=False),
        sa.Column("partner_id", sa.Integer(), nullable=False), sa.Column("user_id", sa.Integer()), sa.Column("visitor_key", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False), sa.Column("order_id", sa.Integer(), unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("visitor_key", name="uq_aff_attribution_visitor"))
    for c in ("link_id","partner_id","user_id","visitor_key","expires_at"): op.create_index(f"ix_aff_attributions_{c}","aff_attributions",[c])
    op.create_table("aff_commissions", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("partner_id", sa.Integer(), nullable=False),
        sa.Column("order_id", sa.Integer(), nullable=False), sa.Column("vendor_order_id", sa.Integer(), nullable=False, unique=True),
        sa.Column("base_toman", sa.BigInteger(), nullable=False, server_default="0"), sa.Column("rate_percent", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("amount_toman", sa.BigInteger(), nullable=False, server_default="0"), sa.Column("payout_mode", sa.String(16), nullable=False, server_default="points"),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"), sa.Column("finalized_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    for c in ("partner_id","order_id","status"): op.create_index(f"ix_aff_commissions_{c}","aff_commissions",[c])
    op.create_table("aff_payouts", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("partner_id", sa.Integer(), nullable=False),
        sa.Column("mode", sa.String(16), nullable=False), sa.Column("amount_toman", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(16), nullable=False, server_default="requested"), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_index("ix_aff_payouts_partner_id", "aff_payouts", ["partner_id"]); op.create_index("ix_aff_payouts_status", "aff_payouts", ["status"])
    op.create_table("aff_payout_items", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("payout_id", sa.Integer(), nullable=False),
        sa.Column("commission_id", sa.Integer(), nullable=False, unique=True))
    op.create_index("ix_aff_payout_items_payout_id", "aff_payout_items", ["payout_id"])


def downgrade():
    for table in ("aff_payout_items","aff_payouts","aff_commissions","aff_attributions","aff_clicks","aff_links","aff_category_rates","aff_levels","aff_partners"):
        op.drop_table(table)
    op.drop_column("club_settings", "affiliate_points_per_toman")
    op.drop_column("club_settings", "affiliate_attribution_days")
    op.drop_column("club_settings", "affiliate_enabled")
