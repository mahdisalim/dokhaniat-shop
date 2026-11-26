"""Quote inventory holds and ledger quote_id.

Revision ID: 010_quote_holds
"""
from alembic import op
import sqlalchemy as sa

revision = "010_quote_holds"
down_revision = "009_inventory_reserved"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("inventory_ledger", sa.Column("quote_id", sa.Integer(), nullable=True))
    op.create_index("ix_inventory_ledger_quote_id", "inventory_ledger", ["quote_id"])
    op.create_table(
        "inventory_quote_state",
        sa.Column("quote_id", sa.Integer(), primary_key=True),
        sa.Column("state", sa.String(length=16), nullable=False, server_default="none"),
        sa.Column("items_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade():
    op.drop_table("inventory_quote_state")
    op.drop_index("ix_inventory_ledger_quote_id", table_name="inventory_ledger")
    op.drop_column("inventory_ledger", "quote_id")
