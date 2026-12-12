"""Legacy importer for products crawled from the previous smart-building site.

Usage (inside the catalog container):
  python -m app.import_old_site --data-dir /data/import/old-site --stock 15
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.inventory import get_backend
from app.inventory.local import REASON_IMPORT
from app.media import store_original_and_optimized, unlink_media_pair
from app.models import Product, ProductImage, ProductSubcategoryLink, Subcategory

DEFAULT_STOCK = 15
SKU_OVERRIDES = {
    "toilet-key": "TOILET-KEY",
    "electric-curtain-switch": "CURTAIN-SWITCH",
    "smart-villa-door-panel-model-tc-x6da-z-ps": "TC-X6DA-Z-PS",
}

# Hotel-relevant kinds from the approved mapping (switches, panels, thermostat,
# dimmer, curtain, audio, doorbell, toilet/service keys, door/villa panels).
HOTEL_KINDS = {
    "indoor-panel", "door-panel", "thermostat", "relay-key", "command-key",
    "touch-only", "touch-only-intermediate", "dimmer", "doorbell",
    "bathroom-switch", "curtain-switch", "audio-switch",
}


def sku_of(item: dict) -> str:
    slug = (item.get("slug") or "").strip()
    if slug in SKU_OVERRIDES:
        return SKU_OVERRIDES[slug]
    raw = (item.get("proposed_sku") or "").strip()
    if raw:
        return raw.replace("/", "-")
    raise SystemExit(f"no SKU for slug={slug}")


def compose_description(item: dict) -> str:
    short = (item.get("short_description") or "").strip()
    intro = short.split("ویژگی")[0].strip()
    if not intro:
        first = (item.get("description") or "").strip().split("\n")[0].strip()
        intro = first
    parts = [intro] if intro else []
    bullets = [b.strip() for b in (item.get("feature_bullets") or []) if (b or "").strip()]
    if bullets:
        parts.append("ویژگی‌ها:")
        parts.extend(f"• {b}" for b in bullets)
    return "\n".join(parts).strip()


def specs_of(item: dict) -> dict:
    table = item.get("spec_table") or {}
    keys = item.get("key_specs") or {}
    out = dict(table) if isinstance(table, dict) else {}
    if isinstance(keys, dict):
        for k, v in keys.items():
            if k not in out and v:
                out[k] = v
    return out


def secondary_slugs(item: dict, primary_slug: str) -> list[str]:
    slugs: list[str] = []
    shop = item.get("new_shop") or {}
    for s in shop.get("proposed_secondary_subcategories") or []:
        slug = (s.get("slug") if isinstance(s, dict) else None) or ""
        if slug:
            slugs.append(slug)
    kind = item.get("product_kind") or ""
    if "smart-home" not in slugs:
        slugs.append("smart-home")
    if kind in HOTEL_KINDS and "hotel-grms" not in slugs:
        slugs.append("hotel-grms")
    # Unique, never equal to the primary aisle.
    seen = set()
    out = []
    for s in slugs:
        if s and s != primary_slug and s not in seen:
            seen.add(s)
            out.append(s)
    return out


def _sub_by_slug(db: Session, slug: str) -> Subcategory:
    row = db.query(Subcategory).filter(Subcategory.slug == slug).first()
    if not row:
        raise SystemExit(f"subcategory slug {slug!r} is missing in the live catalog")
    return row


def _clear_images(db: Session, product: Product) -> None:
    rows = db.query(ProductImage).filter(ProductImage.product_id == product.id).all()
    paths = [(r.path, getattr(r, "original_path", None)) for r in rows]
    if product.image_path:
        paths.append((product.image_path, None))
    db.query(ProductImage).filter(ProductImage.product_id == product.id).delete(synchronize_session=False)
    for path, orig in paths:
        unlink_media_pair(path, orig)


def _attach_images(db: Session, product: Product, item: dict, data_dir: Path) -> int:
    images = item.get("images") or []
    count = 0
    first_path = None
    sku = product.sku
    for i, img in enumerate(images, start=1):
        if not img.get("download_ok"):
            continue
        raw = img.get("local_path") or ""
        src = Path(raw)
        if not src.is_file():
            # path recorded on the crawl machine; resolve under --data-dir
            alt = data_dir / "images" / (item.get("slug") or "") / src.name
            src = alt if alt.is_file() else src
        if not src.is_file():
            print(f"  ! missing image {raw}", file=sys.stderr)
            continue
        data = src.read_bytes()
        ext = src.suffix.lower() or ".jpg"
        if ext not in {".jpg", ".jpeg", ".png", ".webp", ".gif"}:
            ext = ".jpg"
        stem = f"{sku.lower().replace(' ', '-')}-{i:02d}"
        path, original = store_original_and_optimized(data, stem, ext)
        db.add(ProductImage(
            product_id=product.id,
            path=path,
            original_path=original,
            sort_order=i - 1,
            alt_fa=product.name_fa,
        ))
        if first_path is None:
            first_path = path
        count += 1
    if first_path:
        product.image_path = first_path
    return count


def import_products(db: Session, data_dir: Path, stock: int) -> dict:
    payload = json.loads((data_dir / "products.json").read_text(encoding="utf-8"))
    items = payload["products"] if isinstance(payload, dict) else payload
    created = updated = 0
    report = []
    for item in items:
        sku = sku_of(item)
        shop = item.get("new_shop") or {}
        primary_slug = shop.get("proposed_subcategory_slug") or "switches-panels"
        primary = _sub_by_slug(db, primary_slug)
        extras = [_sub_by_slug(db, s) for s in secondary_slugs(item, primary_slug)]
        name = (item.get("name") or "").strip()
        slug = (item.get("slug") or "").strip() or None
        description = compose_description(item)
        specs = json.dumps(specs_of(item), ensure_ascii=False)
        p = db.query(Product).filter(Product.sku == sku).first()
        is_new = p is None
        if is_new:
            p = Product(
                sku=sku,
                name_fa=name,
                slug=slug,
                description_fa=description,
                specs_json=specs,
                price_toman=0,
                price_on_request=True,
                stock=0,
                reserved=0,
                is_active=True,
                is_demo=False,
                subcategory_id=primary.id,
            )
            db.add(p)
            db.flush()
            get_backend().record_initial(db, p.id, 0, note="واردسازی سایت قبلی")
            created += 1
        else:
            p.name_fa = name
            if slug:
                p.slug = slug
            p.description_fa = description
            p.specs_json = specs
            p.price_toman = 0
            p.price_on_request = True
            p.is_active = True
            p.is_demo = False
            p.subcategory_id = primary.id
            _clear_images(db, p)
            updated += 1
        get_backend().set_on_hand(db, p.id, int(stock), reason=REASON_IMPORT, note="واردسازی سایت قبلی")
        db.query(ProductSubcategoryLink).filter(ProductSubcategoryLink.product_id == p.id).delete(synchronize_session=False)
        for sub in extras:
            db.add(ProductSubcategoryLink(product_id=p.id, subcategory_id=sub.id))
        nimg = _attach_images(db, p, item, data_dir)
        report.append({
            "id": p.id,
            "sku": sku,
            "name_fa": name,
            "primary": primary_slug,
            "secondary": [s.slug for s in extras],
            "images": nimg,
            "action": "created" if is_new else "updated",
        })
        print(f"{'created' if is_new else 'updated'} {sku} primary={primary_slug} secondary={[s.slug for s in extras]} images={nimg}")
    db.commit()
    return {"created": created, "updated": updated, "count": len(report), "products": report}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--stock", type=int, default=DEFAULT_STOCK)
    args = ap.parse_args(argv)
    data_dir = Path(args.data_dir)
    if not (data_dir / "products.json").is_file():
        print(f"missing products.json in {data_dir}", file=sys.stderr)
        return 2
    db = SessionLocal()
    try:
        summary = import_products(db, data_dir, args.stock)
    finally:
        db.close()
    print(json.dumps({k: summary[k] for k in ("created", "updated", "count")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
