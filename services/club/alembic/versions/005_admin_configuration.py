"""Add admin-configurable club plans and mission definitions."""
from alembic import op
import sqlalchemy as sa

revision = "005_admin_configuration"
down_revision = "004_subscription_monthly_claims"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("club_rewards", sa.Column("members_only", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_table(
        "missions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("type", sa.String(32), nullable=False),
        sa.Column("params_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("points", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("starts_at", sa.DateTime(timezone=True)),
        sa.Column("ends_at", sa.DateTime(timezone=True)),
        sa.Column("claim_days", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("yearly_cap", sa.Integer()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("points >= 0", name="ck_missions_points_nonnegative"),
        sa.CheckConstraint("claim_days >= 0", name="ck_missions_claim_days_nonnegative"),
        sa.CheckConstraint("yearly_cap IS NULL OR yearly_cap >= 0", name="ck_missions_yearly_cap_nonnegative"),
    )
    op.create_index("ix_missions_is_active", "missions", ["is_active"])
    op.create_table(
        "mission_progress",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("mission_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("period_key", sa.String(16), nullable=False, server_default=""),
        sa.Column("count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("claimable_until", sa.DateTime(timezone=True)),
        sa.Column("claimed_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("mission_id", "user_id", "period_key", name="uq_mission_progress_period"),
    )
    for column in ("mission_id", "user_id", "period_key", "claimable_until"):
        op.create_index(f"ix_mission_progress_{column}", "mission_progress", [column])


def downgrade():
    for column in ("claimable_until", "period_key", "user_id", "mission_id"):
        op.drop_index(f"ix_mission_progress_{column}", table_name="mission_progress")
    op.drop_table("mission_progress")
    op.drop_index("ix_missions_is_active", table_name="missions")
    op.drop_table("missions")
    op.drop_column("club_rewards", "members_only")
