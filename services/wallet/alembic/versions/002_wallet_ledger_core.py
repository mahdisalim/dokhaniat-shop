"""Create the immutable double-entry ledger and hold primitives.

Revision ID: 002_wallet_ledger_core
Revises: 001_wallet_skeleton
Create Date: 2026-12-11
"""
import os
import re

import sqlalchemy as sa
from alembic import op


revision = "002_wallet_ledger_core"
down_revision = "001_wallet_skeleton"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "wallet_accounts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("holder_type", sa.String(24), nullable=False),
        sa.Column("holder_id", sa.String(128), nullable=False),
        sa.Column("bucket", sa.String(32), nullable=False),
        sa.Column("currency", sa.String(8), nullable=False, server_default="IRT"),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("allow_negative", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("holder_type", "holder_id", "bucket", name="uq_wallet_account_holder_bucket"),
        sa.CheckConstraint("holder_type IN ('customer','vendor','creator','system')", name="ck_wallet_account_holder_type"),
        sa.CheckConstraint("status IN ('active','frozen')", name="ck_wallet_account_status"),
    )
    op.create_table(
        "wallet_balances",
        sa.Column("account_id", sa.Integer(), sa.ForeignKey("wallet_accounts.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("balance_toman", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="0"),
        sa.CheckConstraint("version >= 0", name="ck_wallet_balance_version_nonnegative"),
    )
    op.create_table(
        "wallet_transactions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("kind", sa.String(48), nullable=False),
        sa.Column("idempotency_key", sa.String(200), nullable=False, unique=True),
        sa.Column("ref_type", sa.String(48)),
        sa.Column("ref_id", sa.String(128)),
        sa.Column("holder_type", sa.String(24)),
        sa.Column("holder_id", sa.String(128)),
        sa.Column("status", sa.String(16), nullable=False, server_default="posted"),
        sa.Column("reverses_txn_id", sa.Integer(), sa.ForeignKey("wallet_transactions.id", ondelete="RESTRICT")),
        sa.Column("actor", sa.String(160), nullable=False, server_default="system"),
        sa.Column("note_fa", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("status = 'posted'", name="ck_wallet_transaction_posted"),
    )
    op.create_index("ix_wallet_transactions_ref", "wallet_transactions", ["ref_type", "ref_id"])
    op.create_table(
        "wallet_gift_lots",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("account_id", sa.Integer(), sa.ForeignKey("wallet_accounts.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("campaign_id", sa.Integer()),
        sa.Column("amount_toman", sa.BigInteger(), nullable=False),
        sa.Column("remaining_toman", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("amount_toman > 0", name="ck_wallet_gift_lot_amount_positive"),
        sa.CheckConstraint("remaining_toman >= 0 AND remaining_toman <= amount_toman", name="ck_wallet_gift_lot_remaining_range"),
    )
    op.create_index("ix_wallet_gift_lots_spend_order", "wallet_gift_lots", ["account_id", "expires_at", "id"])
    op.create_table(
        "wallet_postings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("txn_id", sa.Integer(), sa.ForeignKey("wallet_transactions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("account_id", sa.Integer(), sa.ForeignKey("wallet_accounts.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("amount_toman", sa.BigInteger(), nullable=False),
        sa.Column("lot_id", sa.Integer(), sa.ForeignKey("wallet_gift_lots.id", ondelete="RESTRICT")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("amount_toman <> 0", name="ck_wallet_posting_nonzero"),
    )
    op.create_index("ix_wallet_postings_account", "wallet_postings", ["account_id"])
    op.create_table(
        "wallet_holds",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("holder_type", sa.String(24), nullable=False),
        sa.Column("holder_id", sa.String(128), nullable=False),
        sa.Column("purpose", sa.String(24), nullable=False),
        sa.Column("ref_id", sa.String(128)),
        sa.Column("amount_toman", sa.BigInteger(), nullable=False),
        sa.Column("allocation_json", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("idempotency_key", sa.String(200), nullable=False, unique=True),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("purpose IN ('order','offer','withdrawal','mixed_order')", name="ck_wallet_hold_purpose"),
        sa.CheckConstraint("amount_toman > 0", name="ck_wallet_hold_amount_positive"),
        sa.CheckConstraint("status IN ('active','captured','released','expired')", name="ck_wallet_hold_status"),
    )
    op.create_index("ix_wallet_holds_expiry", "wallet_holds", ["status", "expires_at"])
    op.create_table(
        "wallet_audit_log",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("actor_type", sa.String(24), nullable=False),
        sa.Column("actor_id", sa.String(128)),
        sa.Column("action", sa.String(48), nullable=False),
        sa.Column("entity", sa.String(48), nullable=False),
        sa.Column("entity_id", sa.String(128)),
        sa.Column("before_json", sa.JSON()),
        sa.Column("after_json", sa.JSON()),
        sa.Column("ip_hash", sa.String(64)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_wallet_audit_entity", "wallet_audit_log", ["entity", "entity_id", "created_at"])
    op.create_table(
        "manual_adjustments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("holder_type", sa.String(24), nullable=False),
        sa.Column("holder_id", sa.String(128), nullable=False),
        sa.Column("bucket", sa.String(32), nullable=False),
        sa.Column("amount_toman", sa.BigInteger(), nullable=False),
        sa.Column("reason_fa", sa.Text(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="proposed"),
        sa.Column("proposed_by", sa.String(128), nullable=False),
        sa.Column("approved_by", sa.String(128)),
        sa.Column("txn_id", sa.Integer(), sa.ForeignKey("wallet_transactions.id", ondelete="RESTRICT")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("amount_toman <> 0", name="ck_wallet_manual_adjustment_nonzero"),
        sa.CheckConstraint("status IN ('proposed','approved','rejected')", name="ck_wallet_manual_adjustment_status"),
    )
    op.create_table(
        "idempotency_keys",
        sa.Column("key", sa.String(200), primary_key=True),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("response_json", sa.JSON()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "wallet_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("settings_json", sa.JSON(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("updated_by", sa.String(128)),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("id = 1", name="ck_wallet_settings_singleton"),
    )

    if op.get_bind().dialect.name == "postgresql":
        op.execute("""
        CREATE FUNCTION wallet_reject_ledger_mutation() RETURNS trigger AS $$
        BEGIN
          RAISE EXCEPTION 'wallet ledger rows are immutable' USING ERRCODE = '55000';
        END;
        $$ LANGUAGE plpgsql
        """)
        for table in ("wallet_transactions", "wallet_postings", "wallet_audit_log"):
            op.execute(f"""
            CREATE TRIGGER {table}_immutable
            BEFORE UPDATE OR DELETE ON {table}
            FOR EACH ROW EXECUTE FUNCTION wallet_reject_ledger_mutation()
            """)
        op.execute("""
        CREATE FUNCTION wallet_assert_txn_balanced() RETURNS trigger AS $$
        DECLARE
          transaction_id integer;
          posting_count bigint;
          posting_total numeric;
        BEGIN
          IF TG_TABLE_NAME = 'wallet_transactions' THEN
            transaction_id := NEW.id;
          ELSE
            transaction_id := NEW.txn_id;
          END IF;
          SELECT count(*), coalesce(sum(amount_toman), 0)
            INTO posting_count, posting_total
            FROM wallet_postings WHERE txn_id = transaction_id;
          IF posting_count < 2 OR posting_total <> 0 THEN
            RAISE EXCEPTION 'wallet transaction % is not balanced', transaction_id
              USING ERRCODE = '23514';
          END IF;
          RETURN NULL;
        END;
        $$ LANGUAGE plpgsql
        """)
        op.execute("""
        CREATE CONSTRAINT TRIGGER wallet_transaction_balanced
        AFTER INSERT ON wallet_transactions DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW EXECUTE FUNCTION wallet_assert_txn_balanced()
        """)
        op.execute("""
        CREATE CONSTRAINT TRIGGER wallet_posting_balanced
        AFTER INSERT ON wallet_postings DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW EXECUTE FUNCTION wallet_assert_txn_balanced()
        """)

        runtime_user = os.getenv("WALLET_RUNTIME_USER", "wallet_app")
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", runtime_user):
            raise RuntimeError("WALLET_RUNTIME_USER must be a simple PostgreSQL role name")
        role_exists = op.get_bind().execute(
            sa.text("SELECT 1 FROM pg_roles WHERE rolname = :role"), {"role": runtime_user}
        ).scalar()
        if role_exists:
            role = f'"{runtime_user}"'
            op.execute(f"GRANT SELECT, INSERT ON wallet_transactions, wallet_postings TO {role}")
            op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON wallet_accounts, wallet_balances, wallet_gift_lots, wallet_holds, manual_adjustments, idempotency_keys, wallet_settings TO {role}")
            op.execute(f"GRANT SELECT, INSERT ON wallet_audit_log TO {role}")
            sequences = (
                "wallet_accounts_id_seq", "wallet_transactions_id_seq", "wallet_gift_lots_id_seq",
                "wallet_postings_id_seq", "wallet_holds_id_seq", "wallet_audit_log_id_seq",
                "manual_adjustments_id_seq", "wallet_settings_id_seq",
            )
            quoted_sequences = ", ".join(f'"{sequence}"' for sequence in sequences)
            op.execute(f"GRANT USAGE ON SEQUENCE {quoted_sequences} TO {role}")


def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS wallet_posting_balanced ON wallet_postings")
        op.execute("DROP TRIGGER IF EXISTS wallet_transaction_balanced ON wallet_transactions")
        op.execute("DROP FUNCTION IF EXISTS wallet_assert_txn_balanced()")
        for table in ("wallet_transactions", "wallet_postings", "wallet_audit_log"):
            op.execute(f"DROP TRIGGER IF EXISTS {table}_immutable ON {table}")
        op.execute("DROP FUNCTION IF EXISTS wallet_reject_ledger_mutation()")
    op.drop_table("wallet_settings")
    op.drop_table("idempotency_keys")
    op.drop_table("manual_adjustments")
    op.drop_index("ix_wallet_audit_entity", table_name="wallet_audit_log")
    op.drop_table("wallet_audit_log")
    op.drop_index("ix_wallet_holds_expiry", table_name="wallet_holds")
    op.drop_table("wallet_holds")
    op.drop_index("ix_wallet_postings_account", table_name="wallet_postings")
    op.drop_table("wallet_postings")
    op.drop_index("ix_wallet_gift_lots_spend_order", table_name="wallet_gift_lots")
    op.drop_table("wallet_gift_lots")
    op.drop_index("ix_wallet_transactions_ref", table_name="wallet_transactions")
    op.drop_table("wallet_transactions")
    op.drop_table("wallet_balances")
    op.drop_table("wallet_accounts")
