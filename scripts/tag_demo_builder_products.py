#!/usr/bin/env python3
"""Enable builder tags + ensure demo coverage products (X7). Idempotent.

Round 6: the same demo products and tags now live in content/site.yaml and are applied by
`python -m app.seed` (FORCE_CONTENT_SEED=1). This script stays for old databases and places
the synthetic products in their round-6 subsections.
"""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "services" / "catalog"))
from app.db import SessionLocal
from app.models import Product, Subcategory

EXISTING = {
    "MIRROR-WALL-01": dict(builder_enabled=True, builder_needs_json='["mirror"]', builder_rooms_json='["bathroom"]', builder_qty_rule="per_room", builder_tier="pro", builder_supports_wired=True, builder_supports_wireless=True, builder_why_template_fa="آینه هوشمند برای {room}", builder_priority_tags_json='["comfort","entertainment"]', slug="mirror-wall-01"),
    "MIRROR-VANITY-01": dict(builder_enabled=True, builder_needs_json='["mirror"]', builder_rooms_json='["bathroom"]', builder_qty_rule="per_room", builder_tier="standard", builder_supports_wired=True, builder_supports_wireless=True, builder_priority_tags_json='["comfort"]', slug="mirror-vanity-01"),
    "MIRROR-ACC-01": dict(builder_enabled=True, builder_needs_json='["mirror"]', builder_rooms_json='["bathroom"]', builder_qty_rule="once", builder_tier="economy", builder_supports_wired=True, builder_supports_wireless=True, builder_priority_tags_json='["comfort"]', slug="mirror-acc-01"),
}
SYNTH = [
    ("DEMO-LIGHT-01", "لامپ هوشمند نمونه", 3500000, 40, dict(builder_enabled=True, builder_needs_json='["lighting"]', builder_rooms_json='[]', builder_qty_rule="per_room", builder_tier="economy", builder_supports_wired=True, builder_supports_wireless=True, builder_priority_tags_json='["energy","comfort"]', builder_why_template_fa="روشنایی برای {room}", builder_prereq_skus_json='["DEMO-HUB-01"]', slug="demo-light-01")),
    ("DEMO-CLIM-01", "ترموستات هوشمند نمونه", 7200000, 25, dict(builder_enabled=True, builder_needs_json='["climate"]', builder_rooms_json='[]', builder_qty_rule="per_room", builder_tier="standard", builder_supports_wired=True, builder_supports_wireless=True, builder_priority_tags_json='["comfort","energy"]', slug="demo-clim-01")),
    ("DEMO-CAM-01", "دوربین بی‌سیم نمونه", 8900000, 18, dict(builder_enabled=True, builder_needs_json='["security"]', builder_rooms_json='["living","entrance","yard"]', builder_qty_rule="per_room", builder_tier="standard", builder_supports_wired=False, builder_supports_wireless=True, builder_priority_tags_json='["security"]', slug="demo-cam-01")),
    ("DEMO-HUB-01", "هاب مرکزی نمونه", 15000000, 10, dict(builder_enabled=True, builder_needs_json='[]', builder_rooms_json='[]', builder_qty_rule="once", builder_tier="pro", builder_supports_wired=True, builder_supports_wireless=True, builder_priority_tags_json='["comfort"]', slug="demo-hub-01")),
]

def main():
    db = SessionLocal()
    primary = {"DEMO-LIGHT-01": "control-modules", "DEMO-CLIM-01": "switches-panels",
               "DEMO-CAM-01": "security-access", "DEMO-HUB-01": "control-modules"}
    fallback = db.query(Subcategory).first()

    def sub_id_for(sku):
        s = db.query(Subcategory).filter(Subcategory.slug == primary.get(sku, "")).first() or fallback
        return s.id if s else None
    n = 0
    try:
        for sku, fields in EXISTING.items():
            p = db.query(Product).filter(Product.sku == sku).first()
            if not p:
                print("skip missing", sku); continue
            for k, v in fields.items():
                setattr(p, k, v)
            n += 1
        for sku, name, price, stock, fields in SYNTH:
            p = db.query(Product).filter(Product.sku == sku).first()
            if not p:
                p = Product(sku=sku, name_fa=name, price_toman=price, stock=stock, subcategory_id=sub_id_for(sku), is_active=True, is_demo=True, description_fa="demo builder")
                db.add(p); db.flush()
            for k, v in fields.items():
                setattr(p, k, v)
            n += 1
        db.commit()
        print(json.dumps({"tagged_or_upserted": n}))
    finally:
        db.close()

if __name__ == "__main__":
    main()
