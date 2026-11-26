"""Blog/guide authors with avatars (preset or upload); articles.author_id.

No data is invented: existing articles keep their author_fa text and render the default avatar until an
author profile is assigned in the admin editor.

Revision ID: 016_authors
"""
from alembic import op
import sqlalchemy as sa

revision = "016_authors"
down_revision = "015_marketplace_vendors_offers"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "authors",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("slug", sa.String(64), nullable=False, unique=True),
        sa.Column("display_name_fa", sa.String(128), nullable=False),
        sa.Column("bio_fa", sa.Text(), nullable=False, server_default=""),
        sa.Column("kind", sa.String(16), nullable=False, server_default="person"),
        sa.Column("avatar_preset", sa.String(32), nullable=False, server_default="default"),
        sa.Column("avatar_path", sa.String(512), nullable=True),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_authors_user_id", "authors", ["user_id"])
    with op.batch_alter_table("articles") as b:
        b.add_column(sa.Column("author_id", sa.Integer(), nullable=True))
        b.create_foreign_key("fk_articles_author_id", "authors", ["author_id"], ["id"], ondelete="SET NULL")
        b.create_index("ix_articles_author_id", ["author_id"])


def downgrade():
    with op.batch_alter_table("articles") as b:
        b.drop_index("ix_articles_author_id")
        b.drop_constraint("fk_articles_author_id", type_="foreignkey")
        b.drop_column("author_id")
    op.drop_index("ix_authors_user_id", table_name="authors")
    op.drop_table("authors")
