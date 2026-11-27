"""Phase 3a: payment hardening (idempotency key, verified amount, notes) + daily reconciliation runs

Revision ID: 002
Revises: 001
Create Date: 2026-11-27
"""
from alembic import op
import sqlalchemy as sa

revision = "002"
down_revision = "001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("payments", sa.Column("idempotency_key", sa.String(64), nullable=True))
    op.add_column("payments", sa.Column("redirect_url", sa.Text(), nullable=False, server_default=""))
    op.add_column("payments", sa.Column("verified_amount_toman", sa.BigInteger(), nullable=True))
    op.add_column("payments", sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("payments", sa.Column("note", sa.String(255), nullable=False, server_default=""))
    op.add_column("payments", sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True))
    # same (order, key) → same attempt, also under concurrent clicks
    op.execute("CREATE UNIQUE INDEX uq_payments_order_idem ON payments (order_id, idempotency_key) WHERE idempotency_key IS NOT NULL")
    op.create_index("ix_payments_authority", "payments", ["authority"])
    op.create_table(
        "reconciliation_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("ok", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("summary_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("run_by", sa.String(64), nullable=False, server_default="system"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True),
        sa.UniqueConstraint("day", name="uq_recon_day"),
    )


def downgrade() -> None:
    op.drop_table("reconciliation_runs")
    op.drop_index("ix_payments_authority", table_name="payments")
    op.execute("DROP INDEX IF EXISTS uq_payments_order_idem")
    for c in ("updated_at", "note", "verified_at", "verified_amount_toman", "redirect_url", "idempotency_key"):
        op.drop_column("payments", c)
