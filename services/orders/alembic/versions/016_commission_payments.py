"""Phase 3a: commission snapshot per line/sub-order, payment deadline, 18+ confirmation.

- order_items: commission_rate_bp, commission_toman, commission_rule_id
- vendor_orders: commission_json (rules snapshot; commission_toman already exists, stays 0 for old rows),
  service_fee_toman (fixed platform fee per sub-order for platform delivery modes; 0 for old rows)
- orders: payment_expires_at (NULL for old rows = never expires), age_confirmed_at
Back up the DB first.

Revision ID: 016_commission_payments
"""
from alembic import op
import sqlalchemy as sa

revision = "016_commission_payments"
down_revision = "015_shipping_methods"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("order_items", sa.Column("commission_rate_bp", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("order_items", sa.Column("commission_toman", sa.BigInteger(), nullable=False, server_default="0"))
    op.add_column("order_items", sa.Column("commission_rule_id", sa.Integer(), nullable=True))
    op.add_column("vendor_orders", sa.Column("commission_json", sa.Text(), nullable=False, server_default="{}"))
    op.add_column("vendor_orders", sa.Column("service_fee_toman", sa.BigInteger(), nullable=False, server_default="0"))
    op.add_column("orders", sa.Column("payment_expires_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("orders", sa.Column("age_confirmed_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_orders_unpaid_expiry", "orders", ["payment_expires_at"], postgresql_where=sa.text("paid_at IS NULL"))


def downgrade() -> None:
    op.drop_index("ix_orders_unpaid_expiry", table_name="orders")
    op.drop_column("orders", "age_confirmed_at")
    op.drop_column("orders", "payment_expires_at")
    op.drop_column("vendor_orders", "service_fee_toman")
    op.drop_column("vendor_orders", "commission_json")
    op.drop_column("order_items", "commission_rule_id")
    op.drop_column("order_items", "commission_toman")
    op.drop_column("order_items", "commission_rate_bp")
