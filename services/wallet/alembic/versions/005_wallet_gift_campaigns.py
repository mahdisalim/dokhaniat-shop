"""Add campaign-backed wallet gifts and expiry tracking.

Revision ID: 005_wallet_gift_campaigns
Revises: 004_wallet_sync_failures
Create Date: 2026-12-11
"""
import os
import re

import sqlalchemy as sa
from alembic import op


revision = "005_wallet_gift_campaigns"
down_revision = "004_wallet_sync_failures"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "wallet_gift_campaigns",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name_fa", sa.String(160), nullable=False),
        sa.Column("holder_types", sa.JSON(), nullable=False),
        sa.Column("trigger", sa.String(24), nullable=False),
        sa.Column("bonus_bp", sa.Integer()),
        sa.Column("fixed_amount", sa.BigInteger()),
        sa.Column("min_topup_toman", sa.BigInteger()),
        sa.Column("max_bonus_per_txn", sa.BigInteger()),
        sa.Column("max_bonus_per_holder", sa.BigInteger()),
        sa.Column("total_budget_toman", sa.BigInteger()),
        sa.Column("spent_toman", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("gift_valid_days", sa.Integer()),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_by", sa.String(128), nullable=False),
        sa.Column("approved_by", sa.String(128)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("trigger IN ('topup_bonus','manual_grant','offer_bonus')", name="ck_wallet_gift_campaign_trigger"),
        sa.CheckConstraint("spent_toman >= 0", name="ck_wallet_gift_campaign_spent_nonnegative"),
        sa.CheckConstraint("bonus_bp IS NULL OR bonus_bp > 0", name="ck_wallet_gift_campaign_bonus_bp_positive"),
        sa.CheckConstraint("fixed_amount IS NULL OR fixed_amount > 0", name="ck_wallet_gift_campaign_fixed_positive"),
    )
    op.create_index("ix_wallet_gift_campaign_active_window", "wallet_gift_campaigns", ["active", "starts_at", "ends_at"])

    op.create_foreign_key(
        "fk_wallet_gift_lots_campaign_id_wallet_gift_campaigns",
        "wallet_gift_lots", "wallet_gift_campaigns", ["campaign_id"], ["id"], ondelete="RESTRICT",
    )

    op.create_table(
        "wallet_gift_grants",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("campaign_id", sa.Integer(), sa.ForeignKey("wallet_gift_campaigns.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("holder_type", sa.String(24), nullable=False),
        sa.Column("holder_id", sa.String(128), nullable=False),
        sa.Column("source_type", sa.String(24), nullable=False),
        sa.Column("source_ref", sa.String(128), nullable=False),
        sa.Column("amount_toman", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="proposed"),
        sa.Column("idempotency_key", sa.String(200), nullable=False, unique=True),
        sa.Column("transaction_id", sa.Integer(), sa.ForeignKey("wallet_transactions.id", ondelete="RESTRICT")),
        sa.Column("lot_id", sa.Integer(), sa.ForeignKey("wallet_gift_lots.id", ondelete="RESTRICT")),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
        sa.Column("requested_by", sa.String(128), nullable=False),
        sa.Column("approved_by", sa.String(128)),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("holder_type IN ('customer','vendor','creator')", name="ck_wallet_gift_grant_holder_type"),
        sa.CheckConstraint("status IN ('proposed','credited','rejected')", name="ck_wallet_gift_grant_status"),
        sa.CheckConstraint("amount_toman > 0", name="ck_wallet_gift_grant_amount_positive"),
        sa.UniqueConstraint("campaign_id", "source_type", "source_ref", name="uq_wallet_gift_grant_source"),
    )
    op.create_index("ix_wallet_gift_grants_status_created", "wallet_gift_grants", ["status", "created_at"])
    op.create_index("ix_wallet_gift_grants_holder", "wallet_gift_grants", ["holder_type", "holder_id", "campaign_id", "status"])

    op.create_table(
        "wallet_gift_events",
        sa.Column("event_key", sa.String(200), primary_key=True),
        sa.Column("holder_type", sa.String(24), nullable=False),
        sa.Column("holder_id", sa.String(128), nullable=False),
        sa.Column("amount_toman", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("transaction_id", sa.Integer(), sa.ForeignKey("wallet_transactions.id", ondelete="RESTRICT")),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )

    if op.get_bind().dialect.name == "postgresql":
        runtime_user = os.getenv("WALLET_RUNTIME_USER", "wallet_app")
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", runtime_user):
            raise RuntimeError("WALLET_RUNTIME_USER must be a simple PostgreSQL role name")
        exists = op.get_bind().execute(
            sa.text("SELECT 1 FROM pg_roles WHERE rolname = :role"), {"role": runtime_user}
        ).scalar()
        if exists:
            role = f'"{runtime_user}"'
            op.execute(f"GRANT SELECT, INSERT, UPDATE ON wallet_gift_campaigns, wallet_gift_grants TO {role}")
            op.execute(f"GRANT SELECT, INSERT ON wallet_gift_events TO {role}")
            op.execute(
                f'GRANT USAGE ON SEQUENCE "wallet_gift_campaigns_id_seq", "wallet_gift_grants_id_seq" TO {role}'
            )


def downgrade():
    op.drop_table("wallet_gift_events")
    op.drop_index("ix_wallet_gift_grants_holder", table_name="wallet_gift_grants")
    op.drop_index("ix_wallet_gift_grants_status_created", table_name="wallet_gift_grants")
    op.drop_table("wallet_gift_grants")
    op.drop_constraint("fk_wallet_gift_lots_campaign_id_wallet_gift_campaigns", "wallet_gift_lots", type_="foreignkey")
    op.drop_index("ix_wallet_gift_campaign_active_window", table_name="wallet_gift_campaigns")
    op.drop_table("wallet_gift_campaigns")
