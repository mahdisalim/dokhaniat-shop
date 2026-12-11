"""Allow Wallet debt policy to hide a vendor's offers from public and checkout reads."""
from alembic import op
import sqlalchemy as sa


revision = "028_wallet_hidden_vendor"
down_revision = "027_mission_event_outbox"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "vendors",
        sa.Column("wallet_hidden", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("vendors", "wallet_hidden")
