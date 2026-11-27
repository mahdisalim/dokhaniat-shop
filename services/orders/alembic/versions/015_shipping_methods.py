"""Phase 2b.1: the vendor shipping method picked at checkout, kept on the sub-order.

Revision ID: 015_shipping_methods
"""
from alembic import op
import sqlalchemy as sa

revision = "015_shipping_methods"
down_revision = "014_delivery_returns"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("vendor_orders", sa.Column("shipping_method_id", sa.String(32), nullable=False, server_default=""))
    op.add_column("vendor_orders", sa.Column("shipping_method_name_fa", sa.String(64), nullable=False, server_default=""))


def downgrade() -> None:
    op.drop_column("vendor_orders", "shipping_method_name_fa")
    op.drop_column("vendor_orders", "shipping_method_id")
