"""Marketplace Phase 0: per-vendor sub-orders.

Adds vendor_orders and order_items.vendor_id / offer_id / vendor_order_id. Existing orders are
backfilled with one sub-order for the platform vendor (#1), carrying the parent's status,
subtotal and shipping, so history stays consistent.

Revision ID: 012_vendor_orders
"""
import os

from alembic import op
import sqlalchemy as sa

revision = "012_vendor_orders"
down_revision = "011_support_tickets"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "vendor_orders",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("order_id", sa.Integer(), sa.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("vendor_id", sa.Integer(), nullable=False, index=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="pending"),
        sa.Column("fulfillment_mode", sa.String(32), nullable=False, server_default="platform_shipping"),
        sa.Column("subtotal_toman", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("shipping_toman", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("commission_toman", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("tracking_code", sa.String(64), nullable=True),
        sa.Column("responsibility_transferred_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("order_id", "vendor_id", name="uq_vendor_order"),
    )
    op.add_column("order_items", sa.Column("vendor_id", sa.Integer(), nullable=True))
    op.add_column("order_items", sa.Column("offer_id", sa.Integer(), nullable=True))
    op.add_column("order_items", sa.Column("vendor_order_id", sa.Integer(), sa.ForeignKey("vendor_orders.id", ondelete="SET NULL"), nullable=True))
    op.create_index("ix_order_items_vendor_id", "order_items", ["vendor_id"])
    op.create_index("ix_order_items_vendor_order_id", "order_items", ["vendor_order_id"])

    vid = int(os.environ.get("PLATFORM_VENDOR_ID") or 1)
    conn = op.get_bind()
    conn.execute(sa.text("UPDATE order_items SET vendor_id = :v WHERE vendor_id IS NULL"), {"v": vid})
    conn.execute(
        sa.text(
            "INSERT INTO vendor_orders (order_id, vendor_id, status, fulfillment_mode, subtotal_toman, shipping_toman, tracking_code, created_at) "
            "SELECT o.id, :v, o.status, 'platform_shipping', "
            "COALESCE((SELECT SUM(i.unit_price_toman * i.qty) FROM order_items i WHERE i.order_id = o.id), 0), "
            "COALESCE(o.shipping_toman, 0), o.tracking_code, o.created_at FROM orders o"
        ),
        {"v": vid},
    )
    conn.execute(
        sa.text(
            "UPDATE order_items SET vendor_order_id = vo.id FROM vendor_orders vo "
            "WHERE vo.order_id = order_items.order_id AND vo.vendor_id = order_items.vendor_id"
        )
    )


def downgrade():
    op.drop_index("ix_order_items_vendor_order_id", table_name="order_items")
    op.drop_index("ix_order_items_vendor_id", table_name="order_items")
    op.drop_column("order_items", "vendor_order_id")
    op.drop_column("order_items", "offer_id")
    op.drop_column("order_items", "vendor_id")
    op.drop_table("vendor_orders")
