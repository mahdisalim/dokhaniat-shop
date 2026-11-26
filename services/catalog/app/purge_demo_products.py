"""Hard-delete is_demo=true catalog products after a DB backup.

Does not touch categories. Cascades images, reviews, links, stock alerts,
inventory ledger rows. Also unlinks media files.

Usage (inside the catalog container):
  python -m app.purge_demo_products --yes
"""
from __future__ import annotations

import argparse
import json
import sys

from app.db import SessionLocal
from app.media import unlink_media_pair
from app.models import Product, ProductImage


def purge(yes: bool) -> dict:
    db = SessionLocal()
    try:
        rows = db.query(Product).filter(Product.is_demo.is_(True)).all()
        items = [{"id": p.id, "sku": p.sku, "name_fa": p.name_fa} for p in rows]
        if not yes:
            print(json.dumps({"dry_run": True, "count": len(items), "products": items}, ensure_ascii=False))
            return {"dry_run": True, "products": items}
        paths = []
        for p in rows:
            for img in db.query(ProductImage).filter(ProductImage.product_id == p.id).all():
                paths.append((img.path, getattr(img, "original_path", None)))
            if p.image_path:
                paths.append((p.image_path, None))
            db.delete(p)
        db.commit()
        for path, orig in paths:
            unlink_media_pair(path, orig)
        print(json.dumps({"deleted": len(items), "products": items}, ensure_ascii=False))
        return {"deleted": len(items), "products": items}
    finally:
        db.close()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--yes", action="store_true", help="actually delete (otherwise dry-run)")
    args = ap.parse_args(argv)
    purge(yes=args.yes)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
