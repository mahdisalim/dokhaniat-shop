"""product builder tags + SEO + view_count"""
from alembic import op
import sqlalchemy as sa

revision = "005_product_builder_seo"
down_revision = "004_builder_rules"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("products", sa.Column("slug", sa.String(128), nullable=True))
    op.add_column("products", sa.Column("meta_title_fa", sa.String(255), server_default="", nullable=False))
    op.add_column("products", sa.Column("meta_description_fa", sa.String(512), server_default="", nullable=False))
    op.add_column("products", sa.Column("builder_enabled", sa.Boolean(), server_default="false", nullable=False))
    op.add_column("products", sa.Column("builder_needs_json", sa.Text(), server_default="[]", nullable=False))
    op.add_column("products", sa.Column("builder_rooms_json", sa.Text(), server_default="[]", nullable=False))
    op.add_column("products", sa.Column("builder_qty_rule", sa.String(64), server_default="per_room", nullable=False))
    op.add_column("products", sa.Column("builder_prereq_skus_json", sa.Text(), server_default="[]", nullable=False))
    op.add_column("products", sa.Column("builder_supports_wired", sa.Boolean(), server_default="true", nullable=False))
    op.add_column("products", sa.Column("builder_supports_wireless", sa.Boolean(), server_default="true", nullable=False))
    op.add_column("products", sa.Column("builder_tier", sa.String(16), server_default="standard", nullable=False))
    op.add_column("products", sa.Column("builder_alt_skus_json", sa.Text(), server_default="[]", nullable=False))
    op.add_column("products", sa.Column("builder_why_template_fa", sa.String(255), server_default="", nullable=False))
    op.add_column("products", sa.Column("builder_priority_tags_json", sa.Text(), server_default="[]", nullable=False))
    op.add_column("products", sa.Column("view_count", sa.Integer(), server_default="0", nullable=False))
    op.add_column("products", sa.Column("low_stock_threshold", sa.Integer(), server_default="5", nullable=False))
    op.create_index("ix_products_slug", "products", ["slug"], unique=True)
    op.create_index("ix_products_builder_enabled", "products", ["builder_enabled"])


def downgrade():
    op.drop_index("ix_products_builder_enabled", table_name="products")
    op.drop_index("ix_products_slug", table_name="products")
    for col in (
        "low_stock_threshold", "view_count", "builder_priority_tags_json", "builder_why_template_fa",
        "builder_alt_skus_json", "builder_tier", "builder_supports_wireless", "builder_supports_wired",
        "builder_prereq_skus_json", "builder_qty_rule", "builder_rooms_json", "builder_needs_json",
        "builder_enabled", "meta_description_fa", "meta_title_fa", "slug",
    ):
        op.drop_column("products", col)
