"""Add source-ledger sync state and controlled payout batches.

Revision ID: 003_wallet_withdrawals_sync
Revises: 002_wallet_ledger_core
Create Date: 2026-12-11
"""
import os
import re

import sqlalchemy as sa
from alembic import op


revision = "003_wallet_withdrawals_sync"
down_revision = "002_wallet_ledger_core"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "ledger_sync_state",
        sa.Column("ref_key", sa.String(200), primary_key=True),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("synced_holder_type", sa.String(24)),
        sa.Column("synced_holder_id", sa.String(128)),
        sa.Column("synced_bucket", sa.String(32)),
        sa.Column("synced_amount", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("synced_status", sa.String(24), nullable=False, server_default=""),
        sa.Column("sync_version", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_ledger_sync_source_updated", "ledger_sync_state", ["source", "updated_at"])
    op.create_table(
        "ledger_sync_cursors",
        sa.Column("source", sa.String(32), primary_key=True),
        sa.Column("updated_at", sa.DateTime(timezone=True)),
        sa.Column("row_id", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_table(
        "withdrawal_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("holder_type", sa.String(24), nullable=False),
        sa.Column("holder_id", sa.String(128), nullable=False),
        sa.Column("amount_toman", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="requested"),
        sa.Column("hold_id", sa.Integer(), sa.ForeignKey("wallet_holds.id", ondelete="RESTRICT"), nullable=False, unique=True),
        sa.Column("iban_snapshot_masked", sa.String(64), nullable=False, server_default=""),
        sa.Column("requested_by", sa.String(128), nullable=False, server_default="system"),
        sa.Column("review_note", sa.Text(), nullable=False, server_default=""),
        sa.Column("reviewed_by", sa.String(128)),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("idempotency_key", sa.String(200), nullable=False, unique=True),
        sa.CheckConstraint("holder_type IN ('vendor','creator')", name="ck_wallet_withdrawal_holder_type"),
        sa.CheckConstraint("amount_toman > 0", name="ck_wallet_withdrawal_amount_positive"),
        sa.CheckConstraint("status IN ('requested','approved','rejected','batched','paid','failed','cancelled','expired')", name="ck_wallet_withdrawal_status"),
    )
    op.create_index("ix_wallet_withdrawal_status_created", "withdrawal_requests", ["status", "created_at"])
    op.create_table(
        "payout_batches",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("source_ref", sa.String(200), nullable=True),
        sa.Column("adapter", sa.String(24), nullable=False, server_default="csv_manual"),
        sa.Column("status", sa.String(24), nullable=False, server_default="draft"),
        sa.Column("created_by", sa.String(128), nullable=False),
        sa.Column("approved_by", sa.String(128)),
        sa.Column("exported_at", sa.DateTime(timezone=True)),
        sa.Column("total_toman", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("items_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("adapter IN ('csv_manual','bank_api')", name="ck_wallet_payout_batch_adapter"),
        sa.CheckConstraint("status IN ('draft','exported','partially_paid','paid','cancelled')", name="ck_wallet_payout_batch_status"),
        sa.UniqueConstraint("source_ref", name="uq_wallet_payout_batch_source_ref"),
    )
    op.create_table(
        "payout_batch_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("batch_id", sa.Integer(), sa.ForeignKey("payout_batches.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("withdrawal_id", sa.Integer(), sa.ForeignKey("withdrawal_requests.id", ondelete="RESTRICT"), nullable=False, unique=True),
        sa.Column("amount_toman", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("bank_reference", sa.String(128), nullable=False, server_default=""),
        sa.Column("failure_reason", sa.Text(), nullable=False, server_default=""),
        sa.Column("paid_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("status IN ('pending','paid','failed','cancelled')", name="ck_wallet_payout_item_status"),
    )
    op.create_index("ix_wallet_payout_items_batch", "payout_batch_items", ["batch_id", "status"])

    if op.get_bind().dialect.name == "postgresql":
        runtime_user = os.getenv("WALLET_RUNTIME_USER", "wallet_app")
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", runtime_user):
            raise RuntimeError("WALLET_RUNTIME_USER must be a simple PostgreSQL role name")
        exists = op.get_bind().execute(
            sa.text("SELECT 1 FROM pg_roles WHERE rolname = :role"), {"role": runtime_user}
        ).scalar()
        if exists:
            role = f'"{runtime_user}"'
            op.execute(f"GRANT SELECT, INSERT, UPDATE ON ledger_sync_state, ledger_sync_cursors, withdrawal_requests, payout_batches, payout_batch_items TO {role}")
            op.execute(f'GRANT USAGE ON SEQUENCE "withdrawal_requests_id_seq", "payout_batches_id_seq", "payout_batch_items_id_seq" TO {role}')


def downgrade():
    bind = op.get_bind()
    for table in ("payout_batch_items", "payout_batches", "withdrawal_requests", "ledger_sync_cursors", "ledger_sync_state"):
        count = bind.execute(sa.text(f'SELECT count(*) FROM "{table}"')).scalar_one()
        if count:
            raise RuntimeError(
                f"Refusing wallet W3 downgrade: {table} contains {count} rows; export or preserve this financial data first."
            )
    op.drop_index("ix_wallet_payout_items_batch", table_name="payout_batch_items")
    op.drop_table("payout_batch_items")
    op.drop_table("payout_batches")
    op.drop_index("ix_wallet_withdrawal_status_created", table_name="withdrawal_requests")
    op.drop_table("withdrawal_requests")
    op.drop_table("ledger_sync_cursors")
    op.drop_index("ix_ledger_sync_source_updated", table_name="ledger_sync_state")
    op.drop_table("ledger_sync_state")
