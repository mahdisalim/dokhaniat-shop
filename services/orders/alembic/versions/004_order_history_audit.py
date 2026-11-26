"""order status history + audit_logs"""
from alembic import op
import sqlalchemy as sa

revision = "004_order_history_audit"
down_revision = "003_guest_packages_consult"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "order_status_history",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("order_id", sa.Integer(), sa.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("from_status", sa.String(32), server_default="", nullable=False),
        sa.Column("to_status", sa.String(32), nullable=False),
        sa.Column("note", sa.Text(), server_default="", nullable=False),
        sa.Column("actor_user_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("actor_user_id", sa.Integer(), nullable=True),
        sa.Column("actor_email", sa.String(255), server_default="", nullable=False),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("entity_type", sa.String(64), nullable=False),
        sa.Column("entity_id", sa.String(64), server_default="", nullable=False),
        sa.Column("before_json", sa.Text(), server_default="{}", nullable=False),
        sa.Column("after_json", sa.Text(), server_default="{}", nullable=False),
        sa.Column("ip", sa.String(64), server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_orders_audit_created", "audit_logs", ["created_at"])


def downgrade():
    op.drop_index("ix_orders_audit_created", table_name="audit_logs")
    op.drop_table("audit_logs")
    op.drop_table("order_status_history")
