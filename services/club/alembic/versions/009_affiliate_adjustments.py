"""Hold commission reversals that happen after payout was requested or paid."""
from alembic import op
import sqlalchemy as sa

revision = "009_affiliate_adjustments"
down_revision = "008_affiliate"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "aff_commission_adjustments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("commission_id", sa.Integer(), nullable=False),
        sa.Column("amount_toman", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="needs_review"),
        sa.Column("reason", sa.String(48), nullable=False, server_default="return_after_payout"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("commission_id", name="uq_aff_commission_adjustment_commission"),
    )
    op.create_index("ix_aff_commission_adjustments_commission_id", "aff_commission_adjustments", ["commission_id"])
    op.create_index("ix_aff_commission_adjustments_status", "aff_commission_adjustments", ["status"])


def downgrade():
    op.drop_index("ix_aff_commission_adjustments_status", table_name="aff_commission_adjustments")
    op.drop_index("ix_aff_commission_adjustments_commission_id", table_name="aff_commission_adjustments")
    op.drop_table("aff_commission_adjustments")
