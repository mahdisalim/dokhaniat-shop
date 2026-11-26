"""Per-quote inventory reservation flag (default off).

Revision ID: 009_quote_reserve
"""
from alembic import op
import sqlalchemy as sa

revision = "009_quote_reserve"
down_revision = "008_cart_reconcile"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "quotes",
        sa.Column("reserve_inventory", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade():
    op.drop_column("quotes", "reserve_inventory")
