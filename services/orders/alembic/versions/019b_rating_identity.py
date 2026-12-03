"""Track rating identity checks for paid sub-orders, including pre-rating history."""
from alembic import op
import sqlalchemy as sa

revision = "019b_rating_identity"
down_revision = "019a_review_signals"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("vendor_orders", sa.Column("rating_owner_user_id", sa.Integer()))
    op.add_column("vendor_orders", sa.Column("identity_checked_at", sa.DateTime(timezone=True)))
    op.add_column("vendor_orders", sa.Column("identity_retry_after", sa.DateTime(timezone=True)))
    op.create_index("ix_vo_identity_check", "vendor_orders", ["identity_checked_at", "identity_retry_after", "id"])


def downgrade():
    op.drop_index("ix_vo_identity_check", table_name="vendor_orders")
    for field in ("identity_retry_after", "identity_checked_at", "rating_owner_user_id"):
        op.drop_column("vendor_orders", field)
