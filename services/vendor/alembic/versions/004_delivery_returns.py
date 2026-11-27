"""Phase 2b: four delivery modes (vendor side), delivery terms per vendor, returns projection.

Value migration (back up first): vendor_shipping -> vendor_direct, platform_shipping -> platform_fulfilment
in vendor_profiles.delivery_modes_json and suborders.fulfillment_mode.

Revision ID: 004_delivery_returns
"""
import json

from alembic import op
import sqlalchemy as sa

revision = "004_delivery_returns"
down_revision = "003_vendor_notifications"
branch_labels = None
depends_on = None

FWD = {"vendor_shipping": "vendor_direct", "platform_shipping": "platform_fulfilment"}
BACK = {"vendor_direct": "vendor_shipping", "platform_fulfilment": "platform_shipping", "platform_warehouse": "platform_shipping"}


def _modes(mapping):
    conn = op.get_bind()
    for pid, raw in conn.execute(sa.text("SELECT id, delivery_modes_json FROM vendor_profiles")).fetchall():
        try:
            vals = json.loads(raw or "[]")
        except ValueError:
            continue
        new = []
        for m in vals if isinstance(vals, list) else []:
            m = mapping.get(m, m)
            if m not in new:
                new.append(m)
        conn.execute(sa.text("UPDATE vendor_profiles SET delivery_modes_json=:m WHERE id=:id"), {"m": json.dumps(new), "id": pid})
    for old, new in mapping.items():
        conn.execute(sa.text("UPDATE suborders SET fulfillment_mode=:n WHERE fulfillment_mode=:o"), {"n": new, "o": old})


def upgrade():
    op.add_column("vendor_profiles", sa.Column("delivery_terms_json", sa.Text(), nullable=False, server_default="{}"))
    op.alter_column("vendor_profiles", "delivery_modes_json", server_default='["vendor_direct"]')
    op.alter_column("suborders", "fulfillment_mode", server_default="vendor_direct")
    op.create_table(
        "vendor_returns",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("catalog_vendor_id", sa.Integer(), nullable=False, index=True),
        sa.Column("order_id", sa.Integer(), nullable=False, index=True),
        sa.Column("vendor_order_id", sa.Integer(), nullable=False, index=True),
        sa.Column("status", sa.String(24), nullable=False, index=True),
        sa.Column("decider", sa.String(16), nullable=False, server_default="vendor"),
        sa.Column("payload_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    _modes(FWD)


def downgrade():
    _modes(BACK)
    op.drop_table("vendor_returns")
    op.alter_column("suborders", "fulfillment_mode", server_default="vendor_shipping")
    op.alter_column("vendor_profiles", "delivery_modes_json", server_default='["vendor_shipping"]')
    op.drop_column("vendor_profiles", "delivery_terms_json")
