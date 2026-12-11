"""Track idempotent wallet-order refunds and their original bucket allocations."""
from alembic import op
import sqlalchemy as sa


revision = "005_order_wallet_refunds"
down_revision = "004_wallet_gift_campaigns"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "wallet_order_refunds",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("payment_id", sa.String(length=128), nullable=False),
        sa.Column("holder_id", sa.String(length=128), nullable=False),
        sa.Column("refund_ref", sa.String(length=128), nullable=False),
        sa.Column("amount_toman", sa.BigInteger(), nullable=False),
        sa.Column("transaction_id", sa.Integer(), sa.ForeignKey("wallet_transactions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("allocations_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("amount_toman > 0", name="ck_wallet_order_refund_amount_positive"),
        sa.UniqueConstraint("refund_ref", name="uq_wallet_order_refund_ref"),
    )
    op.create_index("ix_wallet_order_refunds_payment", "wallet_order_refunds", ["payment_id", "id"])


def downgrade() -> None:
    op.drop_index("ix_wallet_order_refunds_payment", table_name="wallet_order_refunds")
    op.drop_table("wallet_order_refunds")
