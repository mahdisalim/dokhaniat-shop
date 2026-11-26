"""reviews, gallery, demo flags, spec attrs, stock notify"""
from alembic import op
import sqlalchemy as sa

revision = "003_reviews"
down_revision = "002"
branch_labels = None
depends_on = None

def upgrade():
    # existing seed catalog treated as demo so clear-demo works
    op.add_column("categories", sa.Column("is_demo", sa.Boolean(), server_default="false", nullable=False))
    op.add_column("subcategories", sa.Column("is_demo", sa.Boolean(), server_default="false", nullable=False))
    op.add_column("products", sa.Column("is_demo", sa.Boolean(), server_default="false", nullable=False))
    op.add_column("products", sa.Column("guide_fa", sa.Text(), server_default="", nullable=False))
    op.add_column("products", sa.Column("gallery_json", sa.Text(), server_default="[]", nullable=False))
    op.add_column("products", sa.Column("avg_rating", sa.Float(), server_default="0", nullable=False))
    op.add_column("products", sa.Column("review_count", sa.Integer(), server_default="0", nullable=False))
    op.create_table(
        "category_spec_attrs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("category_id", sa.Integer(), sa.ForeignKey("categories.id", ondelete="CASCADE")),
        sa.Column("key", sa.String(64), nullable=False),
        sa.Column("label_fa", sa.String(128), nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default="0"),
    )
    op.create_table(
        "reviews",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="CASCADE")),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("user_name", sa.String(128), server_default=""),
        sa.Column("rating", sa.Integer(), server_default="5"),
        sa.Column("body_fa", sa.Text(), server_default=""),
        sa.Column("status", sa.String(16), server_default="pending"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_reviews_product_id", "reviews", ["product_id"])
    op.create_table(
        "stock_notify",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="CASCADE")),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("product_id", "email", name="uq_stock_notify"),
    )

    op.execute("UPDATE products SET is_demo = true")
    op.execute("UPDATE categories SET is_demo = true")
    op.execute("UPDATE subcategories SET is_demo = true")

def downgrade():
    op.drop_table("stock_notify")
    op.drop_table("reviews")
    op.drop_table("category_spec_attrs")
    for col, table in [
        ("review_count", "products"), ("avg_rating", "products"), ("gallery_json", "products"),
        ("guide_fa", "products"), ("is_demo", "products"), ("is_demo", "subcategories"), ("is_demo", "categories"),
    ]:
        op.drop_column(table, col)
