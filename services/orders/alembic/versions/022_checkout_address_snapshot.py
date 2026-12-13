"""Keep the chosen saved address on each new order."""
from alembic import op
import sqlalchemy as sa


revision = "022_checkout_address_snapshot"
down_revision = "021_affiliate_item_category"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("orders", sa.Column("address_id", sa.Integer(), nullable=True))
    op.add_column("orders", sa.Column("ship_name", sa.String(length=128), nullable=True))
    op.add_column("orders", sa.Column("ship_phone", sa.String(length=32), nullable=True))
    op.add_column("orders", sa.Column("ship_province", sa.String(length=64), nullable=True))
    op.add_column("orders", sa.Column("ship_city", sa.String(length=64), nullable=True))
    op.add_column("orders", sa.Column("ship_line1", sa.Text(), nullable=True))
    op.add_column("orders", sa.Column("ship_postal_code", sa.String(length=20), nullable=True))
    op.create_index("ix_orders_address_id", "orders", ["address_id"])


def downgrade() -> None:
    op.drop_index("ix_orders_address_id", table_name="orders")
    op.drop_column("orders", "ship_postal_code")
    op.drop_column("orders", "ship_line1")
    op.drop_column("orders", "ship_city")
    op.drop_column("orders", "ship_province")
    op.drop_column("orders", "ship_phone")
    op.drop_column("orders", "ship_name")
    op.drop_column("orders", "address_id")
