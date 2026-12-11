"""Track idempotent wallet-order refunds and their original bucket allocations."""
import os
import re

from alembic import op
import sqlalchemy as sa


revision = "006_order_wallet_refunds"
down_revision = "005_wallet_gift_campaigns"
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

    if op.get_bind().dialect.name == "postgresql":
        runtime_user = os.getenv("WALLET_RUNTIME_USER", "wallet_app")
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", runtime_user):
            raise RuntimeError("WALLET_RUNTIME_USER must be a simple PostgreSQL role name")
        exists = op.get_bind().execute(
            sa.text("SELECT 1 FROM pg_roles WHERE rolname = :role"), {"role": runtime_user}
        ).scalar()
        if exists:
            role = f'"{runtime_user}"'
            op.execute(f"GRANT SELECT, INSERT ON wallet_order_refunds TO {role}")
            op.execute(f'GRANT USAGE ON SEQUENCE "wallet_order_refunds_id_seq" TO {role}')


def downgrade() -> None:
    op.drop_index("ix_wallet_order_refunds_payment", table_name="wallet_order_refunds")
    op.drop_table("wallet_order_refunds")
