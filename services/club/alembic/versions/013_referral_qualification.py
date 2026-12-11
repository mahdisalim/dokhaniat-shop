"""Persist referral finalization and issued codes."""
from alembic import op
import sqlalchemy as sa


revision = "013_referral_qualification"
down_revision = "012_mission_events"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("club_referrals", sa.Column("reward_eligible_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("club_referrals", sa.Column("inviter_reward_code", sa.String(length=32), nullable=True))
    op.add_column("club_referrals", sa.Column("invitee_reward_code", sa.String(length=32), nullable=True))
    op.create_index("ix_club_referrals_reward_eligible_at", "club_referrals", ["reward_eligible_at"])


def downgrade():
    has_referral_state = op.get_bind().execute(sa.text(
        "SELECT EXISTS (SELECT 1 FROM club_referrals WHERE reward_eligible_at IS NOT NULL "
        "OR inviter_reward_code IS NOT NULL OR invitee_reward_code IS NOT NULL)"
    )).scalar()
    if has_referral_state:
        raise RuntimeError(
            "Cannot downgrade 013_referral_qualification: referral qualification or issued-code "
            "data exists; export/archive that state before retrying."
        )
    op.drop_index("ix_club_referrals_reward_eligible_at", table_name="club_referrals")
    op.drop_column("club_referrals", "invitee_reward_code")
    op.drop_column("club_referrals", "inviter_reward_code")
    op.drop_column("club_referrals", "reward_eligible_at")
