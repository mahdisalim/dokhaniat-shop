"""Re-encode stored webp variants from the saved originals at current quality settings.

Usage (inside the catalog container):
    python -m app.reencode_images
    python -m app.reencode_images --dry-run
    python -m app.reencode_images --imported-only
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from sqlalchemy.orm import Session

from app.config import settings
from app.db import SessionLocal
from app.media import media_path, reencode_webp_from_original
from app.models import Product, ProductImage
from app.product_query import not_deleted


def _fs(url_path: str | None) -> Path | None:
    if not url_path or not url_path.startswith("/media/"):
        return None
    name = Path(url_path).name
    if not name or name in {".", ".."}:
        return None
    return media_path(name)


def reencode_product_images(db: Session, *, dry_run: bool = False, imported_only: bool = False) -> dict:
    """Rewrite webp variants for ProductImage rows that still have an original file."""
    rows = (
        db.query(ProductImage, Product)
        .join(Product, Product.id == ProductImage.product_id)
        .filter(not_deleted())
        .order_by(ProductImage.product_id, ProductImage.sort_order, ProductImage.id)
        .all()
    )
    seen_products: set[int] = set()
    written = skipped = missing = failed = 0
    details = []
    for img, product in rows:
        orig_url = getattr(img, "original_path", None)
        webp_url = img.path
        if imported_only:
            stem = Path(webp_url or "").name
            if stem.startswith("product-"):
                skipped += 1
                continue
        orig_fs = _fs(orig_url)
        dest_fs = _fs(webp_url)
        if not orig_fs or not orig_fs.is_file():
            missing += 1
            details.append({"sku": product.sku, "id": img.id, "status": "missing-original", "original": orig_url})
            continue
        if not dest_fs:
            missing += 1
            details.append({"sku": product.sku, "id": img.id, "status": "missing-dest", "path": webp_url})
            continue
        seen_products.add(product.id)
        if dry_run:
            written += 1
            details.append({"sku": product.sku, "id": img.id, "status": "would-write", "path": webp_url})
            continue
        try:
            ok = reencode_webp_from_original(orig_fs.read_bytes(), dest_fs)
        except OSError as exc:
            failed += 1
            details.append({"sku": product.sku, "id": img.id, "status": "error", "error": str(exc)})
            continue
        if ok:
            written += 1
            details.append({"sku": product.sku, "id": img.id, "status": "ok", "path": webp_url, "bytes": dest_fs.stat().st_size})
        else:
            failed += 1
            details.append({"sku": product.sku, "id": img.id, "status": "encode-failed", "path": webp_url})
    return {
        "products": len(seen_products),
        "written": written,
        "missing_original": missing,
        "failed": failed,
        "skipped": skipped,
        "dry_run": dry_run,
        "media_root": str(Path(settings.media_root)),
        "items": details,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Re-encode product webp variants from originals")
    parser.add_argument("--dry-run", action="store_true", help="List work without writing files")
    parser.add_argument("--imported-only", action="store_true", help="Skip admin uploads whose stems start with product-")
    args = parser.parse_args(argv)
    db = SessionLocal()
    try:
        report = reencode_product_images(db, dry_run=args.dry_run, imported_only=args.imported_only)
    finally:
        db.close()
    print(
        f"products={report['products']} written={report['written']} "
        f"missing_original={report['missing_original']} failed={report['failed']} "
        f"skipped={report['skipped']} dry_run={report['dry_run']}",
        file=sys.stderr,
    )
    for item in report["items"]:
        print(f"  {item['status']:16} sku={item.get('sku')} path={item.get('path') or item.get('original')}", file=sys.stderr)
    return 1 if report["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
