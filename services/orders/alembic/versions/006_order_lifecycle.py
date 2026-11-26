"""Map orders to fulfillment lifecycle + admin notifications + settings."""
from alembic import op
import sqlalchemy as sa

revision = "006_order_lifecycle"
down_revision = "005_consult_project_type"
branch_labels = None
depends_on = None

# Legacy fulfillment/payment statuses -> new fulfillment status.
# paid/pending_payment become pending (awaiting acceptance); payment is paid_at.
STATUS_MAP = {
    "pending_payment": "pending",
    "paid": "pending",
    "processing": "preparing",
    "completed": "delivered",
    "refunded": "cancelled",
    "failed": "cancelled",
}


def upgrade():
    op.add_column(
        "order_status_history",
        sa.Column("actor_name", sa.String(length=128), server_default="", nullable=False),
    )
    orders = sa.table("orders", sa.column("id", sa.Integer), sa.column("status", sa.String), sa.column("paid_at", sa.DateTime))
    bind = op.get_bind()
    rows = bind.execute(sa.select(orders.c.id, orders.c.status, orders.c.paid_at)).fetchall()
    for oid, status, paid_at in rows:
        new = STATUS_MAP.get(status, status or "pending")
        # If the order was marked paid via status but paid_at is empty, stamp paid_at from now-ish later in app; keep status pending.
        if status == "paid" and paid_at is None:
            bind.execute(sa.text("UPDATE orders SET paid_at = COALESCE(paid_at, created_at) WHERE id = :id"), {"id": oid})
        if new != status:
            bind.execute(sa.text("UPDATE orders SET status = :s WHERE id = :id"), {"s": new, "id": oid})

    op.create_table(
        "admin_notifications",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("kind", sa.String(length=32), nullable=False, server_default="new_order"),
        sa.Column("title", sa.String(length=255), nullable=False, server_default=""),
        sa.Column("body", sa.Text(), nullable=False, server_default=""),
        sa.Column("entity_type", sa.String(length=64), nullable=False, server_default="order"),
        sa.Column("entity_id", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_admin_notifications_kind", "admin_notifications", ["kind"])
    op.create_index("ix_admin_notifications_created", "admin_notifications", ["created_at"])
    op.create_table(
        "admin_notification_reads",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("notification_id", sa.Integer(), sa.ForeignKey("admin_notifications.id", ondelete="CASCADE"), nullable=False),
        sa.Column("admin_user_id", sa.Integer(), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("notification_id", "admin_user_id", name="uq_notif_read"),
    )
    op.create_index("ix_admin_notification_reads_admin", "admin_notification_reads", ["admin_user_id"])
    op.create_table(
        "shop_settings",
        sa.Column("key", sa.String(length=64), primary_key=True),
        sa.Column("value", sa.Text(), nullable=False, server_default=""),
    )


def downgrade():
    op.drop_table("shop_settings")
    op.drop_index("ix_admin_notification_reads_admin", table_name="admin_notification_reads")
    op.drop_table("admin_notification_reads")
    op.drop_index("ix_admin_notifications_created", table_name="admin_notifications")
    op.drop_index("ix_admin_notifications_kind", table_name="admin_notifications")
    op.drop_table("admin_notifications")
    op.drop_column("order_status_history", "actor_name")
