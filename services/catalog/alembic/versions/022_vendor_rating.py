"""Store the public seller rating projection."""
from alembic import op
import sqlalchemy as sa

revision = "022_vendor_rating"
down_revision = "021_wholesale"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("vendors", sa.Column("rating_score", sa.Numeric(2, 1)))
    op.add_column("vendors", sa.Column("rating_is_new", sa.Boolean, nullable=False, server_default=sa.true()))
    op.add_column("vendors", sa.Column("rating_on_time_pct", sa.SmallInteger))
    op.add_column("vendors", sa.Column("rating_reviews_n", sa.Integer, nullable=False, server_default="0"))
    op.add_column("vendors", sa.Column("sales_n_bucket", sa.Integer, nullable=False, server_default="0"))
    op.add_column("vendors", sa.Column("rating_updated_at", sa.DateTime(timezone=True)))
    op.add_column("vendors", sa.Column("rating_active_since", sa.DateTime(timezone=True)))


def downgrade() -> None:
    for column in ("rating_active_since", "rating_updated_at", "sales_n_bucket", "rating_reviews_n",
                   "rating_on_time_pct", "rating_is_new", "rating_score"):
        op.drop_column("vendors", column)
