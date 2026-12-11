"""Store encrypted creator payout accounts.

Revision ID: 003_creator_payout_accounts
Revises: 002
Create Date: 2026-12-11
"""
from alembic import op
import sqlalchemy as sa


revision = "003_creator_payout_accounts"
down_revision = "002"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "creator_payout_accounts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("profile_id", sa.Integer(), sa.ForeignKey("creator_profiles.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("iban_enc", sa.Text(), nullable=False, server_default=""),
        sa.Column("iban_last4", sa.String(4), nullable=False, server_default=""),
        sa.Column("holder_name", sa.String(255), nullable=False, server_default=""),
        sa.Column("bank_name", sa.String(128), nullable=False, server_default=""),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )


def downgrade():
    bind = op.get_bind()
    count = bind.execute(sa.text("SELECT count(*) FROM creator_payout_accounts")).scalar_one()
    if count:
        raise RuntimeError(
            f"Refusing creator payout-account downgrade: table contains {count} encrypted bank records; preserve them first."
        )
    op.drop_table("creator_payout_accounts")
