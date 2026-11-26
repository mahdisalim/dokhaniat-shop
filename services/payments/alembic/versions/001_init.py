"""init payments

Revision ID: 001
Revises:
Create Date: 2026-11-05
"""
from alembic import op
import sqlalchemy as sa

revision = "001"
down_revision = None
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.create_table(
        "gateways",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(64), nullable=False, unique=True),
        sa.Column("name_fa", sa.String(255), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("config_json", sa.Text(), nullable=False, server_default="{}"),
    )
    op.create_table(
        "payments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("order_id", sa.Integer(), nullable=False, index=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("amount_toman", sa.BigInteger(), nullable=False),
        sa.Column("gateway_code", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="initiated"),
        sa.Column("authority", sa.String(128), nullable=True),
        sa.Column("ref_id", sa.String(128), nullable=True),
        sa.Column("raw_callback", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    # seed fake gateway row via data migration
    op.execute("INSERT INTO gateways (code, name_fa, is_enabled, config_json) VALUES ('fake', 'درگاه آزمایشی (سندباکس)', true, '{}')")

def downgrade() -> None:
    op.drop_table("payments")
    op.drop_table("gateways")
