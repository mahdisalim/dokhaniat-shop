"""Phase 3b: seller ledger, payout batches, service state.

Revision ID: 003
Revises: 002
"""
import sqlalchemy as sa
from alembic import op

revision = "003"
down_revision = "002"
branch_labels = None
depends_on = None


def _ts(name, nullable=False, default=True):
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable, server_default=sa.func.now() if default else None)


def upgrade() -> None:
    op.create_table(
        "ledger_entries",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("ref_key", sa.String(96), nullable=False),
        sa.Column("order_id", sa.Integer, nullable=False),
        sa.Column("vendor_order_id", sa.Integer, nullable=True),
        sa.Column("return_id", sa.Integer, nullable=True),
        sa.Column("party", sa.String(16), nullable=False),
        sa.Column("vendor_id", sa.Integer, nullable=True),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("amount_toman", sa.BigInteger, nullable=False, server_default="0"),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("payable_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("payout_id", sa.Integer, nullable=True),
        sa.Column("reference", sa.String(128), nullable=False, server_default=""),
        sa.Column("note_fa", sa.String(255), nullable=False, server_default=""),
        _ts("created_at"), _ts("updated_at", nullable=True),
        sa.UniqueConstraint("ref_key", name="uq_ledger_ref"),
    )
    for col in ("order_id", "vendor_id", "status", "payout_id"):
        op.create_index(f"ix_ledger_entries_{col}", "ledger_entries", [col])
    op.create_table(
        "payouts",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("total_toman", sa.BigInteger, nullable=False, server_default="0"),
        sa.Column("items_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("created_by", sa.String(128), nullable=False, server_default=""),
        sa.Column("note", sa.String(255), nullable=False, server_default=""),
        sa.Column("exported_at", sa.DateTime(timezone=True), nullable=True),
        _ts("created_at"), _ts("updated_at", nullable=True),
    )
    op.create_table(
        "payout_items",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("payout_id", sa.Integer, nullable=False),
        sa.Column("vendor_id", sa.Integer, nullable=False),
        sa.Column("vendor_name_fa", sa.String(255), nullable=False, server_default=""),
        sa.Column("amount_toman", sa.BigInteger, nullable=False, server_default="0"),
        sa.Column("breakdown_json", sa.Text, nullable=False, server_default="{}"),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("bank_reference", sa.String(128), nullable=False, server_default=""),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        _ts("created_at"),
        sa.UniqueConstraint("payout_id", "vendor_id", name="uq_payout_vendor"),
    )
    op.create_index("ix_payout_items_payout_id", "payout_items", ["payout_id"])
    op.create_index("ix_payout_items_vendor_id", "payout_items", ["vendor_id"])
    op.create_table(
        "service_state",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("value", sa.Text, nullable=False, server_default=""),
        _ts("updated_at", nullable=True),
    )


def downgrade() -> None:
    op.drop_table("service_state")
    op.drop_index("ix_payout_items_vendor_id", table_name="payout_items")
    op.drop_index("ix_payout_items_payout_id", table_name="payout_items")
    op.drop_table("payout_items")
    op.drop_table("payouts")
    for col in ("order_id", "vendor_id", "status", "payout_id"):
        op.drop_index(f"ix_ledger_entries_{col}", table_name="ledger_entries")
    op.drop_table("ledger_entries")
