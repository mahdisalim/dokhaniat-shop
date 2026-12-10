"""Initial customer club, points ledger, shared retail/wholesale wallet."""
from alembic import op
import sqlalchemy as sa

revision = "001_foundation"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "club_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("club_title_fa", sa.String(120), nullable=False, server_default=""),
        sa.Column("terms_text_fa", sa.Text(), nullable=False, server_default=""),
        sa.Column("earn_every_toman", sa.BigInteger()), sa.Column("earn_points", sa.Integer()),
        sa.Column("points_cap_per_order", sa.Integer()), sa.Column("return_window_days", sa.Integer()),
        sa.Column("earn_on_quote_orders", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("expiry_days", sa.Integer()),
        sa.Column("expiry_notice_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("expiry_notice_days", sa.Integer()), sa.Column("code_prefix", sa.String(12), nullable=False, server_default=""),
        sa.Column("cancel_refund_mode", sa.String(16), nullable=False, server_default="points"),
        sa.Column("tiers_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("tier_window_days", sa.Integer()), sa.Column("tier_grace_days", sa.Integer()),
        sa.Column("b2b_points_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("b2b_toman_per_point", sa.BigInteger()), sa.Column("b2b_points_cap_per_order", sa.Integer()),
        sa.Column("b2b_quote_earn", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("activated_at", sa.DateTime(timezone=True)),
        sa.Column("tier_recalc_at", sa.DateTime(timezone=True)),
        sa.Column("worker_last_run_at", sa.DateTime(timezone=True)),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_by_admin_id", sa.Integer()),
    )
    op.create_table(
        "club_accounts", sa.Column("user_id", sa.Integer(), primary_key=True),
        sa.Column("balance_cache", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("tier_id", sa.Integer()), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "club_ledger", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False), sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("channel", sa.String(16), nullable=False, server_default="retail"),
        sa.Column("points", sa.Integer(), nullable=False), sa.Column("batch_id", sa.Integer()),
        sa.Column("ref_type", sa.String(48), nullable=False, server_default=""),
        sa.Column("ref_id", sa.Integer()), sa.Column("note", sa.Text(), nullable=False, server_default=""),
        sa.Column("actor", sa.String(64), nullable=False, server_default="system"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("kind", "ref_type", "ref_id", name="uq_club_ledger_ref"),
    )
    op.create_index("ix_club_ledger_user_id", "club_ledger", ["user_id"])
    op.create_index("ix_club_ledger_batch_id", "club_ledger", ["batch_id"])
    op.create_index("ix_club_ledger_created_at", "club_ledger", ["created_at"])
    op.create_table(
        "club_batches", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False), sa.Column("points_total", sa.Integer(), nullable=False),
        sa.Column("points_left", sa.Integer(), nullable=False),
        sa.Column("shortfall_points", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("channel", sa.String(16), nullable=False, server_default="retail"),
        sa.Column("source_kind", sa.String(24), nullable=False, server_default="order"),
        sa.Column("source_ledger_id", sa.Integer()),
        sa.Column("vendor_order_id", sa.Integer(), unique=True),
        sa.Column("earned_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("finalize_at", sa.DateTime(timezone=True), nullable=False), sa.Column("expires_at", sa.DateTime(timezone=True)),
    )
    for name, cols in (("ix_club_batches_user_id", ["user_id"]), ("ix_club_batches_vendor_order_id", ["vendor_order_id"]),
                       ("ix_club_batches_status", ["status"]), ("ix_club_batches_finalize_at", ["finalize_at"]),
                       ("ix_club_batches_expires_at", ["expires_at"]), ("ix_club_batches_source_kind", ["source_kind"])):
        op.create_index(name, "club_batches", cols)
    op.create_table(
        "club_order_sync", sa.Column("vendor_order_id", sa.Integer(), primary_key=True),
        sa.Column("order_id", sa.Integer(), nullable=False), sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("touched_at", sa.String(64), nullable=False, server_default=""),
        sa.Column("eligible_base_toman", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("points_planned", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("reversed_points", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("skipped_reason", sa.String(48), nullable=False, server_default=""),
        sa.Column("finalized_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_club_order_sync_order_id", "club_order_sync", ["order_id"])
    op.create_index("ix_club_order_sync_user_id", "club_order_sync", ["user_id"])
    op.create_table("club_cursor", sa.Column("key", sa.String(32), primary_key=True),
                    sa.Column("value", sa.Text(), nullable=False, server_default=""),
                    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_table("club_tiers", sa.Column("id", sa.Integer(), primary_key=True),
                    sa.Column("name_fa", sa.String(80), nullable=False),
                    sa.Column("min_spend_toman", sa.BigInteger(), nullable=False, server_default="0"),
                    sa.Column("earn_multiplier_percent", sa.Integer(), nullable=False, server_default="100"),
                    sa.Column("reward_discount_percent", sa.Integer(), nullable=False, server_default="0"),
                    sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
                    sa.Column("benefits_text_fa", sa.Text(), nullable=False, server_default=""),
                    sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
                    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_table("club_rewards", sa.Column("id", sa.Integer(), primary_key=True),
                    sa.Column("title_fa", sa.String(160), nullable=False), sa.Column("points_cost", sa.Integer(), nullable=False),
                    sa.Column("discount_kind", sa.String(16), nullable=False), sa.Column("discount_value", sa.BigInteger(), nullable=False),
                    sa.Column("max_cap_toman", sa.BigInteger()), sa.Column("min_order_toman", sa.BigInteger()),
                    sa.Column("code_valid_days", sa.Integer(), nullable=False),
                    sa.Column("min_tier_id", sa.Integer()), sa.Column("stock_total", sa.Integer()),
                    sa.Column("per_user_limit", sa.Integer()),
                    sa.Column("channel_scope", sa.String(16), nullable=False, server_default="all"),
                    sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.false()),
                    sa.Column("starts_at", sa.DateTime(timezone=True)), sa.Column("ends_at", sa.DateTime(timezone=True)),
                    sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
                    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_table("club_reward_purchases", sa.Column("id", sa.Integer(), primary_key=True),
                    sa.Column("user_id", sa.Integer(), nullable=False), sa.Column("reward_id", sa.Integer()),
                    sa.Column("points_spent", sa.Integer(), nullable=False), sa.Column("discount_code_id", sa.Integer()),
                    sa.Column("snapshot_json", sa.Text(), nullable=False, server_default="{}"),
                    sa.Column("idempotency_key", sa.String(80), nullable=False),
                    sa.Column("status", sa.String(24), nullable=False, server_default="issued"),
                    sa.Column("refunded_order_id", sa.Integer()),
                    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
                    sa.UniqueConstraint("user_id", "idempotency_key", name="uq_club_reward_purchase_idem"))
    op.create_index("ix_club_reward_purchases_user_id", "club_reward_purchases", ["user_id"])
    op.create_index("ix_club_reward_purchases_discount_code_id", "club_reward_purchases", ["discount_code_id"])
    op.create_table("club_referral_campaigns", sa.Column("id", sa.Integer(), primary_key=True),
                    sa.Column("name_fa", sa.String(120), nullable=False), sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.false()),
                    sa.Column("starts_at", sa.DateTime(timezone=True)), sa.Column("ends_at", sa.DateTime(timezone=True)),
                    sa.Column("inviter_kind", sa.String(16), nullable=False, server_default="none"),
                    sa.Column("inviter_points", sa.Integer()), sa.Column("inviter_discount_kind", sa.String(16)),
                    sa.Column("inviter_discount_value", sa.BigInteger()), sa.Column("inviter_max_cap_toman", sa.BigInteger()),
                    sa.Column("inviter_min_order_toman", sa.BigInteger()), sa.Column("inviter_code_valid_days", sa.Integer()),
                    sa.Column("invitee_kind", sa.String(16), nullable=False, server_default="none"),
                    sa.Column("invitee_points", sa.Integer()), sa.Column("invitee_discount_kind", sa.String(16)),
                    sa.Column("invitee_discount_value", sa.BigInteger()), sa.Column("invitee_max_cap_toman", sa.BigInteger()),
                    sa.Column("invitee_min_order_toman", sa.BigInteger()), sa.Column("invitee_code_valid_days", sa.Integer()),
                    sa.Column("max_rewards_per_inviter", sa.Integer()),
                    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_table("club_referral_codes", sa.Column("user_id", sa.Integer(), primary_key=True),
                    sa.Column("code", sa.String(16), nullable=False, unique=True),
                    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_index("ix_club_referral_codes_code", "club_referral_codes", ["code"])
    op.create_table("club_referrals", sa.Column("id", sa.Integer(), primary_key=True),
                    sa.Column("campaign_id", sa.Integer(), nullable=False), sa.Column("inviter_user_id", sa.Integer(), nullable=False),
                    sa.Column("invitee_user_id", sa.Integer(), nullable=False, unique=True),
                    sa.Column("status", sa.String(16), nullable=False, server_default="registered"),
                    sa.Column("reject_reason", sa.Text(), nullable=False, server_default=""),
                    sa.Column("invitee_first_order_id", sa.Integer()), sa.Column("inviter_reward_note", sa.String(160), nullable=False, server_default=""),
                    sa.Column("inviter_code_id", sa.Integer()), sa.Column("invitee_code_id", sa.Integer()),
                    sa.Column("inviter_rewarded_at", sa.DateTime(timezone=True)), sa.Column("invitee_rewarded_at", sa.DateTime(timezone=True)),
                    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_index("ix_club_referral_campaigns_name_fa", "club_referral_campaigns", ["name_fa"])
    op.create_index("ix_club_referrals_campaign_id", "club_referrals", ["campaign_id"])
    op.create_index("ix_club_referrals_inviter_user_id", "club_referrals", ["inviter_user_id"])


def downgrade():
    op.drop_index("ix_club_referrals_inviter_user_id", table_name="club_referrals")
    op.drop_index("ix_club_referrals_campaign_id", table_name="club_referrals")
    op.drop_table("club_referrals")
    op.drop_index("ix_club_referral_campaigns_name_fa", table_name="club_referral_campaigns")
    op.drop_index("ix_club_referral_codes_code", table_name="club_referral_codes")
    op.drop_table("club_referral_codes")
    op.drop_table("club_referral_campaigns")
    op.drop_index("ix_club_reward_purchases_discount_code_id", table_name="club_reward_purchases")
    op.drop_index("ix_club_reward_purchases_user_id", table_name="club_reward_purchases")
    op.drop_table("club_reward_purchases")
    op.drop_table("club_rewards")
    op.drop_table("club_tiers")
    op.drop_table("club_cursor")
    op.drop_index("ix_club_order_sync_user_id", table_name="club_order_sync")
    op.drop_index("ix_club_order_sync_order_id", table_name="club_order_sync")
    op.drop_table("club_order_sync")
    for name in ("ix_club_batches_source_kind", "ix_club_batches_expires_at", "ix_club_batches_finalize_at", "ix_club_batches_status",
                 "ix_club_batches_vendor_order_id", "ix_club_batches_user_id"):
        op.drop_index(name, table_name="club_batches")
    op.drop_table("club_batches")
    op.drop_index("ix_club_ledger_created_at", table_name="club_ledger")
    op.drop_index("ix_club_ledger_batch_id", table_name="club_ledger")
    op.drop_index("ix_club_ledger_user_id", table_name="club_ledger")
    op.drop_table("club_ledger")
    op.drop_table("club_accounts")
    op.drop_table("club_settings")
