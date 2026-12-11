"""Quarantine failed source-ledger rows for isolated retry.

Revision ID: 004_wallet_sync_failures
Revises: 003_wallet_withdrawals_sync
Create Date: 2026-12-11
"""
import os
import re

import sqlalchemy as sa
from alembic import op


revision = "004_wallet_sync_failures"
down_revision = "003_wallet_withdrawals_sync"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "ledger_sync_failures",
        sa.Column("ref_key", sa.String(200), primary_key=True),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("last_attempt_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_ledger_sync_failures_retry", "ledger_sync_failures", ["source", "resolved_at", "last_attempt_at"])

    if op.get_bind().dialect.name == "postgresql":
        runtime_user = os.getenv("WALLET_RUNTIME_USER", "wallet_app")
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", runtime_user):
            raise RuntimeError("WALLET_RUNTIME_USER must be a simple PostgreSQL role name")
        exists = op.get_bind().execute(
            sa.text("SELECT 1 FROM pg_roles WHERE rolname = :role"), {"role": runtime_user}
        ).scalar()
        if exists:
            op.execute(f'GRANT SELECT, INSERT, UPDATE ON ledger_sync_failures TO "{runtime_user}"')


def downgrade():
    bind = op.get_bind()
    count = bind.execute(sa.text("SELECT count(*) FROM ledger_sync_failures")).scalar_one()
    if count:
        raise RuntimeError(
            f"Refusing wallet sync-failure downgrade: ledger_sync_failures contains {count} rows; export or preserve the quarantine history first."
        )
    op.drop_index("ix_ledger_sync_failures_retry", table_name="ledger_sync_failures")
    op.drop_table("ledger_sync_failures")
