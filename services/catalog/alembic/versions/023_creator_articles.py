from alembic import op
import sqlalchemy as sa

revision = "023_creator_articles"
down_revision = "022a_category_rating"
branch_labels = depends_on = None


def upgrade():
    op.add_column("articles", sa.Column("creator_ref", sa.Integer, nullable=True))
    op.create_index("uq_article_creator_ref", "articles", ["creator_ref"], unique=True)
    op.add_column("articles", sa.Column("source", sa.String(16), server_default="team", nullable=False))


def downgrade():
    op.drop_column("articles", "source")
    op.drop_index("uq_article_creator_ref", table_name="articles")
    op.drop_column("articles", "creator_ref")
