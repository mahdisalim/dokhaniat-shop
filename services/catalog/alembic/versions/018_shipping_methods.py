"""Phase 2b.1: vendor shipping methods + optional package weights (docs/architecture.md §13.11).

- products.weight_grams, offers.weight_grams (nullable; weight-band methods need them)
- vendors.delivery_json: the Phase 2b single rate (vendor_direct.rate_toman / free_over_toman /
  eta_days_min / eta_days_max) becomes one flat "default" method, so nothing is lost. Downgrade
  writes the first flat method back as the single rate. Back up the DB first.

Revision ID: 018_shipping_methods
"""
import json

from alembic import op
import sqlalchemy as sa

revision = "018_shipping_methods"
down_revision = "017_delivery_modes"
branch_labels = None
depends_on = None

LEGACY = ("rate_toman", "free_over_toman", "eta_days_min", "eta_days_max")


def _load(raw):
    try:
        d = json.loads(raw or "{}")
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


def upgrade() -> None:
    op.add_column("products", sa.Column("weight_grams", sa.Integer(), nullable=True))
    op.add_column("offers", sa.Column("weight_grams", sa.Integer(), nullable=True))
    conn = op.get_bind()
    for vid, raw in conn.execute(sa.text("SELECT id, delivery_json FROM vendors")).fetchall():
        d = _load(raw)
        vd = (d or {}).get("vendor_direct")
        if not isinstance(vd, dict) or vd.get("methods"):
            continue
        if vd.get("rate_toman") is not None:
            vd["methods"] = [{"id": "default", "name_fa": "ارسال توسط فروشنده", "pricing": "flat",
                              "flat_toman": int(vd["rate_toman"]), "bands": [],
                              "free_over_toman": vd.get("free_over_toman"), "eta_days_min": vd.get("eta_days_min"),
                              "eta_days_max": vd.get("eta_days_max"), "coverage": "nationwide"}]
        else:
            vd["methods"] = []
        for k in LEGACY:
            vd.pop(k, None)
        conn.execute(sa.text("UPDATE vendors SET delivery_json = :j WHERE id = :i"),
                     {"j": json.dumps(d, ensure_ascii=False), "i": vid})


def downgrade() -> None:
    conn = op.get_bind()
    for vid, raw in conn.execute(sa.text("SELECT id, delivery_json FROM vendors")).fetchall():
        d = _load(raw)
        vd = (d or {}).get("vendor_direct")
        if not isinstance(vd, dict) or "methods" not in vd:
            continue
        flat = next((m for m in vd.get("methods") or [] if m.get("pricing") == "flat"), None)
        if flat:
            vd.update({"rate_toman": flat.get("flat_toman"), "free_over_toman": flat.get("free_over_toman"),
                       "eta_days_min": flat.get("eta_days_min"), "eta_days_max": flat.get("eta_days_max")})
        vd.pop("methods", None)
        conn.execute(sa.text("UPDATE vendors SET delivery_json = :j WHERE id = :i"),
                     {"j": json.dumps(d, ensure_ascii=False), "i": vid})
    op.drop_column("offers", "weight_grams")
    op.drop_column("products", "weight_grams")
