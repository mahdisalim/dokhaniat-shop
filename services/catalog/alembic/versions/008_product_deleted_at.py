"""soft-delete products via deleted_at

Revision ID: 008_product_deleted_at
Revises: 007_sections_content_links
"""
from alembic import op
import sqlalchemy as sa

revision = "008_product_deleted_at"
down_revision = "007_sections_content_links"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("products", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_products_deleted_at", "products", ["deleted_at"])


def downgrade():
    op.drop_index("ix_products_deleted_at", table_name="products")
    op.drop_column("products", "deleted_at")
