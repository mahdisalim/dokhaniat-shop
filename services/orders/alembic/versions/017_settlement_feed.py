"""Phase 3b: settlement feed cursor for the seller ledger.

- orders.settlement_touched_at (+ index); backfilled with paid_at for already-paid orders so the
  ledger picks up history once. Back up the DB first.

Revision ID: 017_settlement_feed
"""
from alembic import op
import sqlalchemy as sa

revision = "017_settlement_feed"
down_revision = "016_commission_payments"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("orders", sa.Column("settlement_touched_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_orders_settlement_touched_at", "orders", ["settlement_touched_at"])
    op.execute("UPDATE orders SET settlement_touched_at = paid_at WHERE paid_at IS NOT NULL")


def downgrade() -> None:
    op.drop_index("ix_orders_settlement_touched_at", table_name="orders")
    op.drop_column("orders", "settlement_touched_at")
