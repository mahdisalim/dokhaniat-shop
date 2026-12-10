"""Snapshot product category on order lines for affiliate rate resolution."""
from alembic import op
import sqlalchemy as sa

revision = "021_affiliate_item_category"
down_revision = "020_club_hooks"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("order_items", sa.Column("category_id", sa.Integer(), nullable=True))
    op.create_index("ix_order_items_category_id", "order_items", ["category_id"])


def downgrade():
    op.drop_index("ix_order_items_category_id", table_name="order_items")
    op.drop_column("order_items", "category_id")
