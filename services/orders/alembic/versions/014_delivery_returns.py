"""Phase 2b: four delivery modes, fulfilment (collections, hub, consolidated shipments), SLA fields,
liability legs and returns (docs/architecture.md §13.3). Back up the DB first.

Value migration: vendor_orders.fulfillment_mode vendor_shipping -> vendor_direct; platform_shipping ->
platform_warehouse for the platform vendor (PLATFORM_VENDOR_ID, default 1), else platform_fulfilment.

Revision ID: 014_delivery_returns
"""
import os

from alembic import op
import sqlalchemy as sa

revision = "014_delivery_returns"
down_revision = "013_vendor_ecosystem"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)


def upgrade():
    op.create_table(
        "shipments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("order_id", sa.Integer(), sa.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="packed", index=True),
        sa.Column("address", sa.Text(), nullable=False, server_default=""),
        sa.Column("carrier", sa.String(64), nullable=False, server_default=""),
        sa.Column("tracking_code", sa.String(64), nullable=False, server_default=""),
        sa.Column("shipping_toman", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("partial", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("note", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False),
        sa.Column("shipped_at", TS, nullable=True),
        sa.Column("delivered_at", TS, nullable=True),
    )
    op.add_column("orders", sa.Column("platform_shipping_toman", sa.BigInteger(), nullable=False, server_default="0"))
    cols = [
        sa.Column("delivery_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("eta_days_min", sa.Integer(), nullable=True),
        sa.Column("eta_days_max", sa.Integer(), nullable=True),
        sa.Column("sla_kind", sa.String(16), nullable=False, server_default=""),
        sa.Column("sla_due_at", TS, nullable=True),
        sa.Column("handover_due_at", TS, nullable=True),
        sa.Column("accepted_at", TS, nullable=True),
        sa.Column("collected_at", TS, nullable=True),
        sa.Column("at_hub_at", TS, nullable=True),
        sa.Column("delivered_at", TS, nullable=True),
        sa.Column("shipment_id", sa.Integer(), sa.ForeignKey("shipments.id", ondelete="SET NULL"), nullable=True),
        sa.Column("liability_leg", sa.String(16), nullable=False, server_default=""),
        sa.Column("carrier", sa.String(64), nullable=False, server_default=""),
        sa.Column("handover_json", sa.Text(), nullable=False, server_default="{}"),
    ]
    for c in cols:
        op.add_column("vendor_orders", c)
    op.create_index("ix_vendor_orders_shipment_id", "vendor_orders", ["shipment_id"])
    op.add_column("vendor_order_history", sa.Column("liability_leg", sa.String(16), nullable=False, server_default=""))
    op.alter_column("vendor_orders", "fulfillment_mode", server_default="platform_warehouse")

    op.create_table(
        "collections",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("vendor_id", sa.Integer(), nullable=False, index=True),
        sa.Column("vendor_name_fa", sa.String(255), nullable=False, server_default=""),
        sa.Column("scheduled_for", TS, nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="planned", index=True),
        sa.Column("courier", sa.String(128), nullable=False, server_default=""),
        sa.Column("note", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False),
        sa.Column("picked_up_at", TS, nullable=True),
    )
    op.create_table(
        "collection_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("collection_id", sa.Integer(), sa.ForeignKey("collections.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("vendor_order_id", sa.Integer(), sa.ForeignKey("vendor_orders.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("result", sa.String(16), nullable=False, server_default=""),
        sa.Column("note", sa.Text(), nullable=False, server_default=""),
        sa.UniqueConstraint("collection_id", "vendor_order_id", name="uq_collection_item"),
    )
    op.create_table(
        "return_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("order_id", sa.Integer(), sa.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("vendor_order_id", sa.Integer(), sa.ForeignKey("vendor_orders.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("vendor_id", sa.Integer(), nullable=False, index=True),
        sa.Column("shipment_id", sa.Integer(), nullable=True),
        sa.Column("customer_id", sa.Integer(), nullable=False, index=True),
        sa.Column("status", sa.String(24), nullable=False, server_default="requested", index=True),
        sa.Column("reason_code", sa.String(32), nullable=False),
        sa.Column("reason_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("opened", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("decider", sa.String(16), nullable=False, server_default="vendor"),
        sa.Column("resolution", sa.String(16), nullable=False, server_default=""),
        sa.Column("return_tracking", sa.String(64), nullable=False, server_default=""),
        sa.Column("at_fault", sa.String(16), nullable=False, server_default=""),
        sa.Column("cost_bearer", sa.String(16), nullable=False, server_default=""),
        sa.Column("refund_toman", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("refund_status", sa.String(16), nullable=False, server_default="none"),
        sa.Column("refund_reference", sa.String(128), nullable=False, server_default=""),
        sa.Column("decided_by", sa.String(128), nullable=False, server_default=""),
        sa.Column("decision_note", sa.Text(), nullable=False, server_default=""),
        sa.Column("escalated_at", TS, nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", TS, server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "return_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("return_id", sa.Integer(), sa.ForeignKey("return_requests.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("order_item_id", sa.Integer(), nullable=False, index=True),
        sa.Column("name_fa", sa.String(255), nullable=False, server_default=""),
        sa.Column("qty", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("unit_price_toman", sa.BigInteger(), nullable=False, server_default="0"),
    )
    op.create_table(
        "return_history",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("return_id", sa.Integer(), sa.ForeignKey("return_requests.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("from_status", sa.String(24), nullable=False, server_default=""),
        sa.Column("to_status", sa.String(24), nullable=False),
        sa.Column("actor", sa.String(128), nullable=False, server_default=""),
        sa.Column("note", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False),
    )
    pv = int(os.environ.get("PLATFORM_VENDOR_ID", "1") or 1)
    conn = op.get_bind()
    conn.execute(sa.text("UPDATE vendor_orders SET fulfillment_mode='vendor_direct' WHERE fulfillment_mode='vendor_shipping'"))
    conn.execute(sa.text("UPDATE vendor_orders SET fulfillment_mode='platform_warehouse' WHERE fulfillment_mode='platform_shipping' AND vendor_id=:pv"), {"pv": pv})
    conn.execute(sa.text("UPDATE vendor_orders SET fulfillment_mode='platform_fulfilment' WHERE fulfillment_mode='platform_shipping'"))
    # who holds the goods now (best effort for existing rows)
    conn.execute(sa.text("UPDATE vendor_orders SET liability_leg='customer' WHERE status='delivered'"))
    conn.execute(sa.text("UPDATE vendor_orders SET liability_leg='platform' WHERE liability_leg='' AND fulfillment_mode='platform_warehouse'"))
    conn.execute(sa.text("UPDATE vendor_orders SET liability_leg='vendor' WHERE liability_leg=''"))


def downgrade():
    conn = op.get_bind()
    conn.execute(sa.text("UPDATE vendor_orders SET fulfillment_mode='vendor_shipping' WHERE fulfillment_mode='vendor_direct'"))
    conn.execute(sa.text("UPDATE vendor_orders SET fulfillment_mode='platform_shipping' WHERE fulfillment_mode IN ('platform_warehouse','platform_fulfilment')"))
    op.drop_table("return_history")
    op.drop_table("return_items")
    op.drop_table("return_requests")
    op.drop_table("collection_items")
    op.drop_table("collections")
    op.alter_column("vendor_orders", "fulfillment_mode", server_default="platform_shipping")
    op.drop_column("vendor_order_history", "liability_leg")
    op.drop_index("ix_vendor_orders_shipment_id", table_name="vendor_orders")
    for c in ("handover_json", "carrier", "liability_leg", "shipment_id", "delivered_at", "at_hub_at", "collected_at",
              "accepted_at", "handover_due_at", "sla_due_at", "sla_kind", "eta_days_max", "eta_days_min", "delivery_json"):
        op.drop_column("vendor_orders", c)
    op.drop_column("orders", "platform_shipping_toman")
    op.drop_table("shipments")
