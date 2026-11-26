"""Typed spec schema, product types, requires relation, kits, articles, product content sections.

Revision ID: 013_plan_content
"""
from alembic import op
import sqlalchemy as sa

revision = "013_plan_content"
down_revision = "012_price_on_request"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("products", sa.Column("product_type", sa.String(32), nullable=False, server_default=""))
    op.add_column("products", sa.Column("content_json", sa.Text(), nullable=False, server_default="{}"))
    op.add_column("products", sa.Column("needs_model_code", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_index("ix_products_product_type", "products", ["product_type"])

    op.add_column("products", sa.Column("builder_mode", sa.String(16), nullable=False, server_default="auto"))
    op.add_column("builder_needs", sa.Column("match_json", sa.Text(), nullable=False, server_default="{}"))

    op.create_table(
        "product_types",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("key", sa.String(32), nullable=False, unique=True),
        sa.Column("label_fa", sa.String(128), nullable=False),
        sa.Column("category_id", sa.Integer(), sa.ForeignKey("categories.id", ondelete="SET NULL"), nullable=True),
        sa.Column("is_key_family", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("description_fa", sa.Text(), nullable=False, server_default=""),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_table(
        "product_type_fields",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("type_key", sa.String(32), nullable=False),
        sa.Column("key", sa.String(64), nullable=False),
        sa.Column("label_fa", sa.String(128), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False, server_default="text"),
        sa.Column("unit", sa.String(32), nullable=False, server_default=""),
        sa.Column("options_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("group_fa", sa.String(64), nullable=False, server_default=""),
        sa.Column("help_fa", sa.String(255), nullable=False, server_default=""),
        sa.Column("filterable", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("comparable", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("aliases_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.UniqueConstraint("type_key", "key", name="uq_type_field"),
    )
    op.create_index("ix_product_type_fields_type_key", "product_type_fields", ["type_key"])
    op.create_table(
        "product_requires",
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("required_product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("note_fa", sa.String(255), nullable=False, server_default=""),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_index("ix_product_requires_required_product_id", "product_requires", ["required_product_id"])
    op.create_table(
        "kits",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("slug", sa.String(128), nullable=False, unique=True),
        sa.Column("context", sa.String(64), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False, server_default="kit"),
        sa.Column("title_fa", sa.String(255), nullable=False),
        sa.Column("summary_fa", sa.Text(), nullable=False, server_default=""),
        sa.Column("items_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_published", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_kits_context", "kits", ["context"])
    op.create_table(
        "articles",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("slug", sa.String(128), nullable=False, unique=True),
        sa.Column("title_fa", sa.String(255), nullable=False),
        sa.Column("excerpt_fa", sa.Text(), nullable=False, server_default=""),
        sa.Column("body_fa", sa.Text(), nullable=False, server_default=""),
        sa.Column("blocks_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("cover_path", sa.String(512), nullable=True),
        sa.Column("cover_srcset", sa.String(1024), nullable=False, server_default=""),
        sa.Column("category_fa", sa.String(64), nullable=False, server_default=""),
        sa.Column("tags_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("author_fa", sa.String(128), nullable=False, server_default=""),
        sa.Column("reading_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("publish_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("meta_title_fa", sa.String(255), nullable=False, server_default=""),
        sa.Column("meta_description_fa", sa.String(512), nullable=False, server_default=""),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_articles_category_fa", "articles", ["category_fa"])
    op.create_table(
        "article_products",
        sa.Column("article_id", sa.Integer(), sa.ForeignKey("articles.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="CASCADE"), primary_key=True),
    )
    op.create_index("ix_article_products_product_id", "article_products", ["product_id"])


def downgrade():
    op.drop_index("ix_article_products_product_id", table_name="article_products")
    op.drop_table("article_products")
    op.drop_index("ix_articles_category_fa", table_name="articles")
    op.drop_table("articles")
    op.drop_index("ix_kits_context", table_name="kits")
    op.drop_table("kits")
    op.drop_index("ix_product_requires_required_product_id", table_name="product_requires")
    op.drop_table("product_requires")
    op.drop_index("ix_product_type_fields_type_key", table_name="product_type_fields")
    op.drop_table("product_type_fields")
    op.drop_table("product_types")
    op.drop_column("builder_needs", "match_json")
    op.drop_column("products", "builder_mode")
    op.drop_index("ix_products_product_type", table_name="products")
    for col in ("needs_model_code", "content_json", "product_type"):
        op.drop_column("products", col)
