"""Add an admin-managed platform-store designation."""

from alembic import op
import sqlalchemy as sa

revision = "020_platform_store"
down_revision = "019_commission_rules"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "vendors",
        sa.Column("is_platform_store", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("vendors", "is_platform_store")
