"""Add configurable wholesale tier windows and delivered spend projection."""
from alembic import op
import sqlalchemy as sa

revision = "006_wholesale_tiers"
down_revision = "005_admin_configuration"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("club_order_sync", sa.Column("channel", sa.String(16), nullable=False, server_default="retail"))
    op.create_index("ix_club_order_sync_channel", "club_order_sync", ["channel"])
    op.add_column("club_order_sync", sa.Column("eligible_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_club_order_sync_eligible_at", "club_order_sync", ["eligible_at"])
    op.add_column("club_settings", sa.Column("wholesale_tiers_enabled", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("club_settings", sa.Column("wholesale_window_days", sa.Integer(), nullable=False, server_default="0"))
    op.create_check_constraint("ck_club_settings_wholesale_window_days_nonnegative", "club_settings",
                               "wholesale_window_days >= 0")
    op.create_table(
        "club_wholesale_tiers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name_fa", sa.String(80), nullable=False),
        sa.Column("min_spend_toman", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("discount_percent", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("discount_cap_toman", sa.BigInteger()),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("min_spend_toman >= 0", name="ck_club_wholesale_tiers_min_spend_nonnegative"),
        sa.CheckConstraint("discount_percent BETWEEN 0 AND 100", name="ck_club_wholesale_tiers_discount_percent"),
        sa.CheckConstraint("discount_cap_toman IS NULL OR discount_cap_toman >= 0", name="ck_club_wholesale_tiers_discount_cap_nonnegative"),
    )
    op.create_index("ix_club_wholesale_tiers_active", "club_wholesale_tiers", ["active"])


def downgrade():
    op.drop_constraint("ck_club_settings_wholesale_window_days_nonnegative", "club_settings", type_="check")
    op.drop_column("club_settings", "wholesale_window_days")
    op.drop_column("club_settings", "wholesale_tiers_enabled")
    op.drop_index("ix_club_order_sync_eligible_at", table_name="club_order_sync")
    op.drop_column("club_order_sync", "eligible_at")
    op.drop_index("ix_club_wholesale_tiers_active", table_name="club_wholesale_tiers")
    op.drop_table("club_wholesale_tiers")
    op.drop_index("ix_club_order_sync_channel", table_name="club_order_sync")
    op.drop_column("club_order_sync", "channel")
