"""Persist one monthly subscription-points claim per subscription and Jalali month."""
from alembic import op
import sqlalchemy as sa

revision = "004_subscription_monthly_claims"
down_revision = "003_payment_grace"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "sub_monthly_claims",
        sa.Column("subscription_id", sa.Integer(), nullable=False),
        sa.Column("period_key", sa.String(length=12), nullable=False),
        sa.Column("points", sa.Integer(), nullable=False),
        sa.Column("claimed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("subscription_id", "period_key", name="pk_sub_monthly_claims"),
    )


def downgrade():
    op.drop_table("sub_monthly_claims")
