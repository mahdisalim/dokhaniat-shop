"""Support tickets and threaded replies.

Revision ID: 011_support_tickets
"""
from alembic import op
import sqlalchemy as sa

revision = "011_support_tickets"
down_revision = "010_order_tax_shipping"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "support_tickets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False, index=True),
        sa.Column("subject", sa.String(200), nullable=False),
        sa.Column("category", sa.String(32), nullable=False, server_default="other"),
        sa.Column("status", sa.String(16), nullable=False, server_default="open"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_support_tickets_status_updated", "support_tickets", ["status", "updated_at"])
    op.create_table(
        "support_ticket_messages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("ticket_id", sa.Integer(), sa.ForeignKey("support_tickets.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("author_user_id", sa.Integer(), nullable=False),
        sa.Column("author_role", sa.String(16), nullable=False, server_default="customer"),
        sa.Column("body", sa.Text(), nullable=False, server_default=""),
        sa.Column("attachment_path", sa.String(512), nullable=True),
        sa.Column("attachment_name", sa.String(255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade():
    op.drop_table("support_ticket_messages")
    op.drop_index("ix_support_tickets_status_updated", table_name="support_tickets")
    op.drop_table("support_tickets")
