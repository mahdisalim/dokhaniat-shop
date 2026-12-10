"""Allow admin-configured grace for delayed verified subscription callbacks."""
from alembic import op
import sqlalchemy as sa

revision = "003_payment_grace"
down_revision = "002_subscriptions"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("club_settings", sa.Column("payment_grace_seconds", sa.Integer(), nullable=False, server_default="0"))
    op.create_check_constraint("ck_club_settings_payment_grace_nonnegative", "club_settings", "payment_grace_seconds >= 0")


def downgrade():
    op.drop_constraint("ck_club_settings_payment_grace_nonnegative", "club_settings", type_="check")
    op.drop_column("club_settings", "payment_grace_seconds")
