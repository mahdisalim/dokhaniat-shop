"""Phase 2b.1: vendor shipping methods. The Phase 2b single rate in delivery_terms_json
(vendor_direct.rate_toman / free_over_toman / eta_days_min / eta_days_max) becomes one flat
"default" method so nothing is lost. Downgrade writes the first flat method back. Back up first.

Revision ID: 005_shipping_methods
"""
import json

from alembic import op
import sqlalchemy as sa

revision = "005_shipping_methods"
down_revision = "004_delivery_returns"
branch_labels = None
depends_on = None

LEGACY = ("rate_toman", "free_over_toman", "eta_days_min", "eta_days_max")


def _rows(conn):
    for pid, raw in conn.execute(sa.text("SELECT id, delivery_terms_json FROM vendor_profiles")).fetchall():
        try:
            d = json.loads(raw or "{}")
        except ValueError:
            continue
        if isinstance(d, dict) and isinstance(d.get("vendor_direct"), dict):
            yield pid, d


def upgrade() -> None:
    conn = op.get_bind()
    for pid, d in list(_rows(conn)):
        vd = d["vendor_direct"]
        if vd.get("methods"):
            continue
        vd["methods"] = ([{"id": "default", "name_fa": "ارسال توسط فروشنده", "pricing": "flat", "flat_toman": int(vd["rate_toman"]),
                           "bands": [], "free_over_toman": vd.get("free_over_toman"), "eta_days_min": vd.get("eta_days_min"),
                           "eta_days_max": vd.get("eta_days_max"), "coverage": "nationwide"}]
                         if vd.get("rate_toman") is not None else [])
        for k in LEGACY:
            vd.pop(k, None)
        conn.execute(sa.text("UPDATE vendor_profiles SET delivery_terms_json = :j WHERE id = :i"),
                     {"j": json.dumps(d, ensure_ascii=False), "i": pid})


def downgrade() -> None:
    conn = op.get_bind()
    for pid, d in list(_rows(conn)):
        vd = d["vendor_direct"]
        if "methods" not in vd:
            continue
        flat = next((m for m in vd.get("methods") or [] if m.get("pricing") == "flat"), None)
        if flat:
            vd.update({"rate_toman": flat.get("flat_toman"), "free_over_toman": flat.get("free_over_toman"),
                       "eta_days_min": flat.get("eta_days_min"), "eta_days_max": flat.get("eta_days_max")})
        vd.pop("methods", None)
        conn.execute(sa.text("UPDATE vendor_profiles SET delivery_terms_json = :j WHERE id = :i"),
                     {"j": json.dumps(d, ensure_ascii=False), "i": pid})
