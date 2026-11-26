"""Add price_on_request flag and product image original_path.

Revision ID: 012_price_on_request
"""
from alembic import op
import sqlalchemy as sa

revision = "012_price_on_request"
down_revision = "011_stock_alerts"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "products",
        sa.Column("price_on_request", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "product_images",
        sa.Column("original_path", sa.String(512), nullable=True),
    )


def downgrade():
    op.drop_column("product_images", "original_path")
    op.drop_column("products", "price_on_request")
