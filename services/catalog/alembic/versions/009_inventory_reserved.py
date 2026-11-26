"""Inventory: reserved qty, ledger, per-order state.

Product.stock remains on-hand. available = on_hand - reserved, exposed as
stock/availability on the public API.

Paid-but-not-accepted orders were already decremented at payment under the old
reserve-stock path. This migration only adds reserved=0 and an 'initial' ledger
snapshot. A one-time adopt-legacy-reserves call (orders -> catalog) then does
on_hand += qty, reserved += qty for those orders so available stays the same
and is not double-decremented. Historical cancelled/rejected paid orders are
NOT auto-restocked (an admin may already have adjusted by hand).
"""
from alembic import op
import sqlalchemy as sa

revision = "009_inventory_reserved"
down_revision = "008_product_deleted_at"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "products",
        sa.Column("reserved", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_table(
        "inventory_ledger",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="CASCADE"), nullable=False),
        sa.Column("delta_on_hand", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("delta_reserved", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("reason", sa.String(length=32), nullable=False),
        sa.Column("order_id", sa.Integer(), nullable=True),
        sa.Column("actor_user_id", sa.Integer(), nullable=True),
        sa.Column("note", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_inventory_ledger_product_id", "inventory_ledger", ["product_id"])
    op.create_index("ix_inventory_ledger_reason", "inventory_ledger", ["reason"])
    op.create_index("ix_inventory_ledger_order_id", "inventory_ledger", ["order_id"])
    op.create_table(
        "inventory_order_state",
        sa.Column("order_id", sa.Integer(), primary_key=True),
        sa.Column("state", sa.String(length=16), nullable=False, server_default="none"),
        sa.Column("items_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    # Snapshot current on-hand as an initial ledger row (reserved starts at 0).
    op.execute(
        sa.text(
            "INSERT INTO inventory_ledger (product_id, delta_on_hand, delta_reserved, reason, note) "
            "SELECT id, stock, 0, 'initial', 'موجودی اولیه در زمان راه‌اندازی انبار' FROM products"
        )
    )


def downgrade():
    op.drop_table("inventory_order_state")
    op.drop_index("ix_inventory_ledger_order_id", table_name="inventory_ledger")
    op.drop_index("ix_inventory_ledger_reason", table_name="inventory_ledger")
    op.drop_index("ix_inventory_ledger_product_id", table_name="inventory_ledger")
    op.drop_table("inventory_ledger")
    op.drop_column("products", "reserved")
