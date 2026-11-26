"""Order shipping fee, VAT and official-invoice buyer fields (#23). All default to 0/empty.

Revision ID: 010_order_tax_shipping
"""
from alembic import op
import sqlalchemy as sa

revision = "010_order_tax_shipping"
down_revision = "009_quote_reserve"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("orders", sa.Column("subtotal_toman", sa.BigInteger(), nullable=True))
    op.add_column("orders", sa.Column("shipping_toman", sa.BigInteger(), nullable=False, server_default="0"))
    op.add_column("orders", sa.Column("shipping_label_fa", sa.String(80), nullable=False, server_default=""))
    op.add_column("orders", sa.Column("vat_percent", sa.Float(), nullable=False, server_default="0"))
    op.add_column("orders", sa.Column("vat_toman", sa.BigInteger(), nullable=False, server_default="0"))
    op.add_column("orders", sa.Column("buyer_type", sa.String(16), nullable=False, server_default="individual"))
    op.add_column("orders", sa.Column("buyer_json", sa.Text(), nullable=False, server_default=""))
    op.create_index("ix_orders_created_at", "orders", ["created_at"])


def downgrade():
    op.drop_index("ix_orders_created_at", table_name="orders")
    for c in ("buyer_json", "buyer_type", "vat_toman", "vat_percent", "shipping_label_fa", "shipping_toman", "subtotal_toman"):
        op.drop_column("orders", c)
