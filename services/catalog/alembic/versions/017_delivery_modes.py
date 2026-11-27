"""Phase 2b: four delivery modes + vendor delivery terms snapshot (docs/architecture.md §13.3).

Value migration (back up the DB first): vendor_shipping -> vendor_direct; platform_shipping ->
platform_warehouse on the platform vendor, platform_fulfilment on third-party vendors (which then
also get platform_fulfilment_allowed = true so their existing offers keep working).

Revision ID: 017_delivery_modes
"""
import json

from alembic import op
import sqlalchemy as sa

revision = "017_delivery_modes"
down_revision = "016_authors"
branch_labels = None
depends_on = None


def _map(raw, kind, forward=True):
    try:
        vals = json.loads(raw or "[]")
    except ValueError:
        return raw, False
    if not isinstance(vals, list):
        return raw, False
    out, uses_pf = [], False
    for m in vals:
        if forward:
            if m == "vendor_shipping":
                m = "vendor_direct"
            elif m == "platform_shipping":
                m = "platform_warehouse" if kind == "platform" else "platform_fulfilment"
        else:
            if m == "vendor_direct":
                m = "vendor_shipping"
            elif m in ("platform_warehouse", "platform_fulfilment"):
                m = "platform_shipping"
        uses_pf = uses_pf or m == "platform_fulfilment"
        if m not in out:
            out.append(m)
    return json.dumps(out), uses_pf


def _migrate(forward: bool):
    conn = op.get_bind()
    kinds = {}
    for vid, kind, raw in conn.execute(sa.text("SELECT id, kind, fulfillment_modes_json FROM vendors")).fetchall():
        kinds[vid] = kind
        new, uses_pf = _map(raw, kind, forward)
        params = {"m": new, "id": vid}
        if forward and uses_pf and kind != "platform":
            conn.execute(sa.text("UPDATE vendors SET fulfillment_modes_json=:m, platform_fulfilment_allowed=true WHERE id=:id"), params)
        else:
            conn.execute(sa.text("UPDATE vendors SET fulfillment_modes_json=:m WHERE id=:id"), params)
    for oid, vid, raw in conn.execute(sa.text("SELECT id, vendor_id, fulfillment_modes_json FROM offers")).fetchall():
        new, _ = _map(raw, kinds.get(vid), forward)
        if new != raw:
            conn.execute(sa.text("UPDATE offers SET fulfillment_modes_json=:m WHERE id=:id"), {"m": new, "id": oid})


def upgrade():
    op.add_column("vendors", sa.Column("delivery_json", sa.Text(), nullable=False, server_default="{}"))
    op.add_column("vendors", sa.Column("platform_fulfilment_allowed", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.alter_column("vendors", "fulfillment_modes_json", server_default='["vendor_direct"]')
    _migrate(True)


def downgrade():
    _migrate(False)
    op.alter_column("vendors", "fulfillment_modes_json", server_default='["platform_shipping"]')
    op.drop_column("vendors", "platform_fulfilment_allowed")
    op.drop_column("vendors", "delivery_json")
