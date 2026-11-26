"""Cart line price snapshot, notices, and availability flags.

Revision ID: 008_cart_reconcile
"""
from alembic import op
import sqlalchemy as sa

revision = "008_cart_reconcile"
down_revision = "007_quotes_discounts"
branch_labels = None
depends_on = None


def _add_cols(table: str):
    op.add_column(table, sa.Column("seen_price_toman", sa.BigInteger(), nullable=True))
    op.add_column(table, sa.Column("notice_json", sa.Text(), nullable=False, server_default=""))
    op.add_column(table, sa.Column("unavailable", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column(table, sa.Column("price_locked", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.execute(f"UPDATE {table} SET seen_price_toman = unit_price_toman WHERE seen_price_toman IS NULL")


def upgrade():
    _add_cols("cart_items")
    _add_cols("guest_cart_items")


def downgrade():
    for table in ("cart_items", "guest_cart_items"):
        op.drop_column(table, "price_locked")
        op.drop_column(table, "unavailable")
        op.drop_column(table, "notice_json")
        op.drop_column(table, "seen_price_toman")
