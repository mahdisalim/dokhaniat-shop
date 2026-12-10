"""Expand affiliate settlement, targeted invitations and monthly levels."""
from alembic import op
import sqlalchemy as sa

revision = "011_affiliate_expansion"
down_revision = "010_stack_merge"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("club_settings", sa.Column("affiliate_direct_bonus_bp", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("aff_partners", sa.Column("level_id", sa.Integer(), nullable=True))
    op.add_column("aff_partners", sa.Column("level_period_key", sa.String(16), nullable=False, server_default=""))
    op.add_column("aff_levels", sa.Column("bonus_bp", sa.Integer(), nullable=False, server_default="0"))
    op.alter_column("aff_levels", "active", server_default=sa.false())
    op.add_column("aff_category_rates", sa.Column("rate_bp", sa.Integer(), nullable=False, server_default="0"))
    op.alter_column("aff_category_rates", "active", server_default=sa.false())
    op.add_column("aff_commissions", sa.Column("rate_bp", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("aff_commissions", sa.Column("platform_amount_toman", sa.BigInteger(), nullable=False, server_default="0"))
    op.add_column("aff_commissions", sa.Column("vendor_amount_toman", sa.BigInteger(), nullable=False, server_default="0"))
    op.add_column("aff_commissions", sa.Column("vendor_fee_target_toman", sa.BigInteger(), nullable=False, server_default="0"))
    op.add_column("aff_commissions", sa.Column("vendor_fee_posted_toman", sa.BigInteger(), nullable=False, server_default="0"))
    op.add_column("aff_commissions", sa.Column("vendor_fee_reversed_toman", sa.BigInteger(), nullable=False, server_default="0"))
    op.add_column("aff_commissions", sa.Column("vendor_id", sa.Integer(), nullable=True))
    op.add_column("aff_commissions", sa.Column("channel", sa.String(16), nullable=False, server_default="retail"))
    op.add_column("aff_commissions", sa.Column("breakdown_json", sa.Text(), nullable=False, server_default="{}"))
    op.add_column("aff_commissions", sa.Column("vendor_fee_status", sa.String(16), nullable=False, server_default="pending"))
    op.add_column("aff_commissions", sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_aff_commissions_vendor_id", "aff_commissions", ["vendor_id"])
    op.create_index("ix_aff_commissions_vendor_fee_status", "aff_commissions", ["vendor_fee_status"])
    op.create_index("ix_aff_commissions_delivered_at", "aff_commissions", ["delivered_at"])
    op.create_table(
        "aff_targeted_invites",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("vendor_id", sa.Integer(), nullable=False),
        sa.Column("partner_id", sa.Integer(), nullable=False),
        sa.Column("scope", sa.String(16), nullable=False, server_default="all"),
        sa.Column("scope_id", sa.Integer(), nullable=True),
        sa.Column("rate_bp", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("terms_text_fa", sa.Text(), nullable=False, server_default=""),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="invited"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("responded_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_aff_targeted_invites_vendor_id", "aff_targeted_invites", ["vendor_id"])
    op.create_index("ix_aff_targeted_invites_partner_id", "aff_targeted_invites", ["partner_id"])
    op.create_index("ix_aff_targeted_invites_status", "aff_targeted_invites", ["status"])
    op.create_table(
        "aff_cash_batches",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("created_by_admin_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "aff_cash_batch_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("batch_id", sa.Integer(), nullable=False),
        sa.Column("payout_id", sa.Integer(), nullable=False),
        sa.UniqueConstraint("payout_id", name="uq_aff_cash_batch_item_payout"),
    )
    op.create_index("ix_aff_cash_batch_items_batch_id", "aff_cash_batch_items", ["batch_id"])
    op.create_index("ix_aff_cash_batch_items_payout_id", "aff_cash_batch_items", ["payout_id"])


def downgrade():
    op.drop_index("ix_aff_cash_batch_items_payout_id", table_name="aff_cash_batch_items")
    op.drop_index("ix_aff_cash_batch_items_batch_id", table_name="aff_cash_batch_items")
    op.drop_table("aff_cash_batch_items")
    op.drop_table("aff_cash_batches")
    op.drop_index("ix_aff_targeted_invites_status", table_name="aff_targeted_invites")
    op.drop_index("ix_aff_targeted_invites_partner_id", table_name="aff_targeted_invites")
    op.drop_index("ix_aff_targeted_invites_vendor_id", table_name="aff_targeted_invites")
    op.drop_table("aff_targeted_invites")
    op.drop_index("ix_aff_commissions_delivered_at", table_name="aff_commissions")
    op.drop_index("ix_aff_commissions_vendor_fee_status", table_name="aff_commissions")
    op.drop_index("ix_aff_commissions_vendor_id", table_name="aff_commissions")
    for column in ("delivered_at", "vendor_fee_status", "breakdown_json", "channel", "vendor_id", "vendor_fee_reversed_toman",
                   "vendor_fee_posted_toman", "vendor_fee_target_toman", "vendor_amount_toman",
                   "platform_amount_toman", "rate_bp"):
        op.drop_column("aff_commissions", column)
    op.alter_column("aff_category_rates", "active", server_default=sa.true())
    op.drop_column("aff_category_rates", "rate_bp")
    op.alter_column("aff_levels", "active", server_default=sa.true())
    op.drop_column("aff_levels", "bonus_bp")
    op.drop_column("aff_partners", "level_period_key")
    op.drop_column("aff_partners", "level_id")
    op.drop_column("club_settings", "affiliate_direct_bonus_bp")
