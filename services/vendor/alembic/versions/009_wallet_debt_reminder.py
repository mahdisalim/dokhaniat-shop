"""Track when an approved seller was last reminded about Wallet debt."""
from alembic import op
import sqlalchemy as sa


revision = "009_wallet_debt_reminder"
down_revision = "008_vendor_scores"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "vendor_profiles",
        sa.Column("wallet_debt_reminder_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("vendor_profiles", "wallet_debt_reminder_at")
