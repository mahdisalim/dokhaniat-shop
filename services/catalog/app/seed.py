"""Seed categories/products/site content from content/site.yaml (or baked copy)."""
from app.branding import BRAND_FA
import json
import os
from pathlib import Path
from app.db import SessionLocal
from app.models import Category, Subcategory, Product, SiteContent
from app.site_content import normalize_site_payload

def _candidates():
    paths = [
        Path(os.environ.get("SITE_CONTENT_PATH", "")),
        Path("/content/site.yaml"),
        Path("/app/content/site.yaml"),
    ]
    here = Path(__file__).resolve()
    for i in range(1, min(5, len(here.parents))):
        paths.append(here.parents[i] / "content" / "site.yaml")
    return paths

def _load_yaml():
    try:
        import yaml
    except ImportError:
        return None
    for p in _candidates():
        if p and p.is_file():
            return yaml.safe_load(p.read_text(encoding="utf-8"))
    return None

_CONTENT_FIELDS = ("tagline_fa", "icon", "consult_type")
_SUB_FIELDS = ("tagline_fa", "icon", "consult_type", "description_fa", "page_kind")
_BUILDER_KEYS = {
    "enabled": ("builder_enabled", bool), "needs": ("builder_needs_json", "json"),
    "rooms": ("builder_rooms_json", "json"), "qty_rule": ("builder_qty_rule", str),
    "prereq_skus": ("builder_prereq_skus_json", "json"), "supports_wired": ("builder_supports_wired", bool),
    "supports_wireless": ("builder_supports_wireless", bool), "tier": ("builder_tier", str),
    "alt_skus": ("builder_alt_skus_json", "json"), "why_template_fa": ("builder_why_template_fa", str),
    "priority_tags": ("builder_priority_tags_json", "json"),
}


def _apply_builder(p, builder: dict | None) -> None:
    for key, val in (builder or {}).items():
        spec = _BUILDER_KEYS.get(key)
        if not spec:
            continue
        attr, kind = spec
        if kind == "json":
            val = json.dumps(list(val or []), ensure_ascii=False)
        elif kind is bool:
            val = bool(val)
        else:
            val = str(val or "")
        setattr(p, attr, val)


def _sync_catalog(db, data, *, prune: bool = False) -> None:
    """Insert or update sections/subsections/products by slug/sku (idempotent).

    prune=True (FORCE_CONTENT_SEED=1, development): categories/subcategories missing from
    YAML are deleted (their products lose the subsection; YAML products are re-linked).
    """
    from app.models import ProductSubcategoryLink

    yaml_cat_slugs = [c["slug"] for c in (data.get("categories") or [])]
    yaml_sub_slugs = [s["slug"] for c in (data.get("categories") or []) for s in (c.get("subcategories") or [])]
    if prune:
        for old in db.query(Subcategory).filter(~Subcategory.slug.in_(yaml_sub_slugs or ["-"])).all():
            db.delete(old)
        for old in db.query(Category).filter(~Category.slug.in_(yaml_cat_slugs or ["-"])).all():
            db.delete(old)
        db.flush()

    for i, cat in enumerate(data.get("categories") or [], start=1):
        c = db.query(Category).filter(Category.slug == cat["slug"]).first()
        if not c:
            c = Category(slug=cat["slug"], name_fa=cat["name_fa"], sort_order=i, is_demo=False)
            db.add(c)
        c.name_fa = cat["name_fa"]
        c.description_fa = cat.get("description_fa") or c.description_fa or ""
        if cat.get("image"):
            c.image_path = cat["image"]
        c.sort_order = i
        for f in _CONTENT_FIELDS:
            if cat.get(f) is not None:
                setattr(c, f, cat[f])
        c.applications_json = json.dumps(cat.get("applications") or [], ensure_ascii=False)
        c.benefits_json = json.dumps(cat.get("benefits") or [], ensure_ascii=False)
        c.is_active = bool(cat.get("is_active", True))
        db.flush()

        for j, sub in enumerate(cat.get("subcategories") or [], start=1):
            s = db.query(Subcategory).filter(Subcategory.slug == sub["slug"]).first()
            if not s:
                s = Subcategory(category_id=c.id, slug=sub["slug"], name_fa=sub["name_fa"], sort_order=j, is_demo=False)
                db.add(s)
            s.category_id = c.id
            s.name_fa = sub["name_fa"]
            s.sort_order = j
            for f in _SUB_FIELDS:
                if sub.get(f) is not None:
                    setattr(s, f, sub[f])
            if sub.get("image"):
                s.image_path = sub["image"]
            s.applications_json = json.dumps(sub.get("applications") or [], ensure_ascii=False)
            s.benefits_json = json.dumps(sub.get("benefits") or [], ensure_ascii=False)
            s.show_builder = bool(sub.get("show_builder", False))
            s.is_default = bool(sub.get("is_default", False))
            s.is_active = bool(sub.get("is_active", True))
        db.flush()

    for prod in data.get("products") or []:
        sub = (
            db.query(Subcategory)
            .filter(Subcategory.slug == prod.get("subcategory_slug"))
            .first()
        )
        p = db.query(Product).filter(Product.sku == prod["sku"]).first()
        if not p:
            p = Product(
                subcategory_id=sub.id if sub else None,
                sku=prod["sku"],
                name_fa=prod["name_fa"],
                description_fa=prod.get("description_fa") or "",
                specs_json=json.dumps(prod.get("specs") or {}, ensure_ascii=False),
                price_toman=int(prod.get("price_toman") or 0),
                stock=int(prod.get("stock") or 0),
                image_path=prod.get("image"),
                is_active=True,
                is_demo=True,
            )
            db.add(p)
            db.flush()
            try:
                from app.inventory import get_backend
                get_backend().record_initial(db, p.id, int(p.stock or 0), note="ایجاد از seed")
            except Exception:
                pass
        else:
            p.subcategory_id = sub.id if sub else p.subcategory_id
            p.name_fa = prod["name_fa"]
            p.description_fa = prod.get("description_fa") or p.description_fa or ""
            p.specs_json = json.dumps(prod.get("specs") or {}, ensure_ascii=False)
            p.price_toman = int(prod.get("price_toman") or p.price_toman or 0)
            # Do not overwrite on-hand/reserved; inventory (admin) is the source of truth.
            if prod.get("image"):
                p.image_path = prod["image"]
            p.is_active = True
        if prod.get("slug"):
            clash = db.query(Product).filter(Product.slug == prod["slug"], Product.sku != prod["sku"]).first()
            if not clash:
                p.slug = prod["slug"]
        _apply_builder(p, prod.get("builder"))
        db.flush()
        extra = prod.get("extra_subcategory_slugs")
        if extra is not None:
            ids = [x.id for x in db.query(Subcategory).filter(Subcategory.slug.in_(list(extra) or ["-"])).all()
                   if x.id != p.subcategory_id]
            db.query(ProductSubcategoryLink).filter(ProductSubcategoryLink.product_id == p.id).delete()
            for sid in sorted(set(ids)):
                db.add(ProductSubcategoryLink(product_id=p.id, subcategory_id=sid))
    db.flush()


def _maybe_seed_builder(db, force: bool) -> None:
    """Seed builder rules from builder-rules.yaml on empty DB or FORCE_CONTENT_SEED=1."""
    from app.models import BuilderRoom
    try:
        if force or db.query(BuilderRoom).count() == 0:
            from app.builder.seed import seed_builder_rules
            seed_builder_rules(db)
    except FileNotFoundError:
        pass


def _plan_seed(db) -> None:
    """Typed schema / requires / kits / blog drafts (013). Marker-guarded: admin edits are never reverted;
    new types / fields from product-schema.yaml are added on every run (insert-missing only)."""
    try:
        from app import plan_seed
        report = plan_seed.run(db)
        if report.get("skipped"):
            plan_seed.seed_schema(db)
            db.commit()
        print("plan_seed:", json.dumps(report, ensure_ascii=False)[:2000])
    except Exception as e:  # never block startup on optional content
        db.rollback()
        print("plan_seed failed:", type(e).__name__, str(e)[:300])


def main() -> None:
    data = _load_yaml()
    db = SessionLocal()
    try:
        # Marketplace Phase 0: Vendor #1 (platform warehouse) + a mirroring offer per product.
        from app.marketplace import ensure_platform_offers
        ensure_platform_offers(db)
        db.commit()
        if data:
            site_blob = {
                "site": data.get("site") or {},
                "home": data.get("home") or {},
                "support": data.get("support") or {},
                "faq": data.get("faq") or {},
            }
            row = db.query(SiteContent).order_by(SiteContent.id).first()
            if not row:
                db.add(SiteContent(payload_json=json.dumps(site_blob, ensure_ascii=False)))
            else:
                if os.environ.get("FORCE_CONTENT_SEED") == "1":
                    row.payload_json = json.dumps(site_blob, ensure_ascii=False)
                else:
                    try:
                        current = json.loads(row.payload_json or "{}")
                    except json.JSONDecodeError:
                        current = {}
                    patched, changed = normalize_site_payload(current, faq_default=data.get("faq") or None)
                    if changed:
                        row.payload_json = json.dumps(patched, ensure_ascii=False)

            force = os.environ.get("FORCE_CONTENT_SEED") == "1"
            empty = db.query(Category).count() == 0
            if empty or force:
                _sync_catalog(db, data, prune=force)
            db.commit()
            _maybe_seed_builder(db, force)
            _plan_seed(db)
            from app.hookah_builder.seed import seed_hookah_builder
            hookah_report = seed_hookah_builder(db)
            db.commit()
            print("hookah_builder_seed:", json.dumps(hookah_report, ensure_ascii=False))
            from app.taste.seed import seed_taste_data
            taste_report = seed_taste_data(db)
            db.commit()
            print("taste_seed:", json.dumps(taste_report, ensure_ascii=False))
            from app.taste.seed import seed_taste_tests
            taste_test_report = seed_taste_tests(db)
            db.commit()
            print("taste_test_seed:", json.dumps(taste_test_report, ensure_ascii=False))
            return

        # Fallback without YAML
        if db.query(Category).count() == 0:
            for i in range(1, 6):
                cat = Category(
                    slug=f"category-{i}",
                    name_fa=f"دسته نمونه {i}",
                    description_fa="",
                    sort_order=i,
                    image_path=f"/images/placeholders/cat-{i}.png",
                )
                db.add(cat)
                db.flush()
                db.add(Subcategory(category_id=cat.id, slug=f"sub-{i}a", name_fa=f"زیردسته {i}الف", sort_order=1))
                db.add(Subcategory(category_id=cat.id, slug=f"sub-{i}b", name_fa=f"زیردسته {i}ب", sort_order=2))
            db.flush()
            first_sub = db.query(Subcategory).order_by(Subcategory.id).first()
            db.add(Product(
                subcategory_id=first_sub.id if first_sub else None,
                sku="DEMO-001",
                name_fa="محصول نمونه " + BRAND_FA,
                description_fa="محصول نمونه",
                specs_json='{"گارانتی": "قابل تنظیم"}',
                price_toman=100000,
                stock=50,
                image_path="/images/placeholders/product-demo.png",
            ))
            db.commit()
        if not db.query(SiteContent).first():
            db.add(SiteContent(payload_json="{}"))
            db.commit()
        from app.hookah_builder.seed import seed_hookah_builder
        hookah_report = seed_hookah_builder(db)
        db.commit()
        print("hookah_builder_seed:", json.dumps(hookah_report, ensure_ascii=False))
        from app.taste.seed import seed_taste_data
        taste_report = seed_taste_data(db)
        db.commit()
        print("taste_seed:", json.dumps(taste_report, ensure_ascii=False))
        from app.taste.seed import seed_taste_tests
        taste_test_report = seed_taste_tests(db)
        db.commit()
        print("taste_test_seed:", json.dumps(taste_test_report, ensure_ascii=False))
    finally:
        db.close()

if __name__ == "__main__":
    main()
