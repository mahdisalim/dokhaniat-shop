"""Remove cart / guest-cart / wishlist lines for deleted demo product ids.

Quote lines keep their snapshot and have product_id set to NULL.
Order history (order_items) is left untouched.

Usage (inside the orders container):
  python -m app.purge_demo_refs --ids 1,2,3 --yes
"""
from __future__ import annotations

import argparse
import json
import sys

from app.db import SessionLocal
from app.models import CartItem, GuestCartItem, QuoteLine, WishlistItem


def purge(ids: list[int], yes: bool) -> dict:
    if not ids:
        print(json.dumps({"ok": True, "ids": [], "note": "no ids"}))
        return {"ok": True}
    db = SessionLocal()
    try:
        carts = db.query(CartItem).filter(CartItem.product_id.in_(ids)).count()
        guests = db.query(GuestCartItem).filter(GuestCartItem.product_id.in_(ids)).count()
        wishes = db.query(WishlistItem).filter(WishlistItem.product_id.in_(ids)).count()
        quotes = db.query(QuoteLine).filter(QuoteLine.product_id.in_(ids)).count()
        summary = {
            "ids": ids,
            "cart_items": carts,
            "guest_cart_items": guests,
            "wishlist_items": wishes,
            "quote_lines_to_null": quotes,
        }
        if not yes:
            summary["dry_run"] = True
            print(json.dumps(summary, ensure_ascii=False))
            return summary
        db.query(CartItem).filter(CartItem.product_id.in_(ids)).delete(synchronize_session=False)
        db.query(GuestCartItem).filter(GuestCartItem.product_id.in_(ids)).delete(synchronize_session=False)
        db.query(WishlistItem).filter(WishlistItem.product_id.in_(ids)).delete(synchronize_session=False)
        db.query(QuoteLine).filter(QuoteLine.product_id.in_(ids)).update(
            {QuoteLine.product_id: None}, synchronize_session=False
        )
        db.commit()
        summary["ok"] = True
        print(json.dumps(summary, ensure_ascii=False))
        return summary
    finally:
        db.close()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", required=True, help="comma-separated catalog product ids")
    ap.add_argument("--yes", action="store_true")
    args = ap.parse_args(argv)
    ids = [int(x) for x in args.ids.split(",") if x.strip()]
    purge(ids, yes=args.yes)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
