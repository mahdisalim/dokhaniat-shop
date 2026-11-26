"""Round 6: section/subsection page content + product/project ↔ section links"""
from alembic import op
import sqlalchemy as sa

revision = "007_sections_content_links"
down_revision = "006_images_views_audit_projects"
branch_labels = None
depends_on = None


def _content_cols(table: str, *, with_desc_image: bool):
    cols = [
        sa.Column("tagline_fa", sa.String(255), server_default="", nullable=False),
        sa.Column("icon", sa.String(32), server_default="", nullable=False),
        sa.Column("applications_json", sa.Text(), server_default="[]", nullable=False),
        sa.Column("benefits_json", sa.Text(), server_default="[]", nullable=False),
    ]
    if with_desc_image:
        cols += [
            sa.Column("description_fa", sa.Text(), server_default="", nullable=False),
            sa.Column("image_path", sa.String(512), nullable=True),
        ]
    for c in cols:
        op.add_column(table, c)


def upgrade():
    _content_cols("categories", with_desc_image=False)
    op.add_column("categories", sa.Column("consult_type", sa.String(32), server_default="general", nullable=False))
    _content_cols("subcategories", with_desc_image=True)
    op.add_column("subcategories", sa.Column("consult_type", sa.String(32), server_default="", nullable=False))
    op.add_column("subcategories", sa.Column("page_kind", sa.String(16), server_default="products", nullable=False))
    op.add_column("subcategories", sa.Column("show_builder", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("subcategories", sa.Column("is_default", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.create_index("ix_subcategories_slug", "subcategories", ["slug"])

    op.create_table(
        "product_subcategory_links",
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("subcategory_id", sa.Integer(), sa.ForeignKey("subcategories.id", ondelete="CASCADE"), primary_key=True),
    )
    op.create_index("ix_product_subcategory_links_subcategory_id", "product_subcategory_links", ["subcategory_id"])
    op.create_table(
        "project_category_links",
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("category_id", sa.Integer(), sa.ForeignKey("categories.id", ondelete="CASCADE"), primary_key=True),
    )
    op.create_index("ix_project_category_links_category_id", "project_category_links", ["category_id"])
    op.create_table(
        "project_subcategory_links",
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("subcategory_id", sa.Integer(), sa.ForeignKey("subcategories.id", ondelete="CASCADE"), primary_key=True),
    )
    op.create_index("ix_project_subcategory_links_subcategory_id", "project_subcategory_links", ["subcategory_id"])


def downgrade():
    op.drop_index("ix_project_subcategory_links_subcategory_id", table_name="project_subcategory_links")
    op.drop_table("project_subcategory_links")
    op.drop_index("ix_project_category_links_category_id", table_name="project_category_links")
    op.drop_table("project_category_links")
    op.drop_index("ix_product_subcategory_links_subcategory_id", table_name="product_subcategory_links")
    op.drop_table("product_subcategory_links")
    op.drop_index("ix_subcategories_slug", table_name="subcategories")
    for c in ("is_default", "show_builder", "page_kind", "consult_type", "image_path", "description_fa",
              "benefits_json", "applications_json", "icon", "tagline_fa"):
        op.drop_column("subcategories", c)
    for c in ("consult_type", "benefits_json", "applications_json", "icon", "tagline_fa"):
        op.drop_column("categories", c)
