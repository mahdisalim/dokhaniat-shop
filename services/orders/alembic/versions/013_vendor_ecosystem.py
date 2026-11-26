"""Phase 1 vendor ecosystem: cart lines bound to offers, sub-order lifecycle fields + history,
transactional event outbox. Legacy sub-orders keep their status (pending is treated as new).

Revision ID: 013_vendor_ecosystem
"""
from alembic import op
import sqlalchemy as sa

revision = "013_vendor_ecosystem"
down_revision = "012_vendor_orders"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("cart_items", sa.Column("offer_id", sa.Integer(), nullable=True))
    op.add_column("guest_cart_items", sa.Column("offer_id", sa.Integer(), nullable=True))
    op.add_column("vendor_orders", sa.Column("vendor_name_fa", sa.String(255), nullable=False, server_default=""))
    op.add_column("vendor_orders", sa.Column("status_note", sa.Text(), nullable=False, server_default=""))
    op.add_column("vendor_orders", sa.Column("version", sa.Integer(), nullable=False, server_default="0"))
    op.create_table(
        "vendor_order_history",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("vendor_order_id", sa.Integer(), sa.ForeignKey("vendor_orders.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("from_status", sa.String(32), nullable=False, server_default=""),
        sa.Column("to_status", sa.String(32), nullable=False),
        sa.Column("note", sa.Text(), nullable=False, server_default=""),
        sa.Column("actor", sa.String(128), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "event_outbox",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("event_id", sa.String(36), nullable=False, unique=True),
        sa.Column("event_type", sa.String(64), nullable=False, index=True),
        sa.Column("aggregate_id", sa.Integer(), nullable=False, index=True),
        sa.Column("payload_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending", index=True),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.String(255), nullable=False, server_default=""),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade():
    op.drop_table("event_outbox")
    op.drop_table("vendor_order_history")
    for c in ("version", "status_note", "vendor_name_fa"):
        op.drop_column("vendor_orders", c)
    op.drop_column("guest_cart_items", "offer_id")
    op.drop_column("cart_items", "offer_id")
