"""Record privacy-preserving review burst signals and a single prompt per shipment."""
from alembic import op
import sqlalchemy as sa

revision = "019a_review_signals"
down_revision = "019_seller_rating"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("seller_reviews", sa.Column("source_hash", sa.String(64)))
    op.add_column("seller_reviews", sa.Column("young_account", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_index("ix_review_vendor_time", "seller_reviews", ["vendor_id", "created_at"])
    op.add_column("vendor_orders", sa.Column("review_prompt_at", sa.DateTime(timezone=True)))


def downgrade():
    op.drop_column("vendor_orders", "review_prompt_at")
    op.drop_index("ix_review_vendor_time", table_name="seller_reviews")
    op.drop_column("seller_reviews", "young_account")
    op.drop_column("seller_reviews", "source_hash")
