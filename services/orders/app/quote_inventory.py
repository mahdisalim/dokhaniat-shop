"""Quote inventory reservation (default off). Holds run through the catalog ledger."""
from __future__ import annotations

import logging
from datetime import datetime, timezone

import httpx
from fastapi import HTTPException
from sqlalchemy.orm import Session, joinedload

from app.catalog_client import available_of, fetch_products
from app.config import settings
from app.internal_auth import internal_headers
from app.models import Quote, QuoteLine
from app.quotes import expire_if_needed, now_utc, _aware

log = logging.getLogger(__name__)

HOLDABLE_STATUSES = {"sent", "changes_requested", "accepted"}
RELEASE_STATUSES = {"expired", "superseded", "rejected", "cancelled", "draft"}


def _product_lines(quote: Quote) -> list[dict]:
    items = []
    for ln in quote.lines or []:
        if (ln.kind or "product") != "product":
            continue
        pid = int(ln.product_id or 0)
        qty = int(ln.qty or 0)
        if pid and qty > 0:
            items.append({"product_id": pid, "qty": qty})
    # merge dupes
    merged: dict[int, int] = {}
    for it in items:
        merged[it["product_id"]] = merged.get(it["product_id"], 0) + it["qty"]
    return [{"product_id": k, "qty": v} for k, v in merged.items()]


def quote_inventory_call(action: str, quote_id: int, items=None, order_id=None) -> dict:
    payload = {"quote_id": int(quote_id)}
    if items is not None:
        payload["items"] = items
    if order_id is not None:
        payload["order_id"] = int(order_id)
    with httpx.Client(timeout=10.0) as client:
        if action == "quote-state":
            r = client.get(f"{settings.catalog_service_url}/internal/inventory/quote-state/{int(quote_id)}", headers=internal_headers())
        else:
            r = client.post(f"{settings.catalog_service_url}/internal/inventory/{action}", json=payload, headers=internal_headers())
        if r.status_code != 200:
            detail = None
            try:
                detail = r.json()
            except Exception:
                detail = None
            if isinstance(detail, dict) and (detail.get("message_fa") or detail.get("message") or detail.get("detail")):
                inner = detail.get("detail") if isinstance(detail.get("detail"), dict) else detail
                msg = inner.get("message_fa") or inner.get("message") or "خطای رزرو موجودی"
                raise HTTPException(r.status_code if r.status_code in (400, 409) else 400, detail={
                    "message_fa": msg,
                    "code": inner.get("code") or "quote_hold_failed",
                    "items": inner.get("items"),
                })
            raise HTTPException(
                r.status_code if r.status_code in (400, 409) else 400,
                detail={"message_fa": "خطای رزرو موجودی پیش‌فاکتور", "code": "quote_hold_failed", "raw": r.text[:300]},
            )
        return r.json() if r.content else {"ok": True}


def hold_state(quote_id: int) -> dict:
    try:
        return quote_inventory_call("quote-state", quote_id)
    except Exception:
        log.exception("quote-state failed for %s", quote_id)
        return {"state": "unknown", "items": []}


def apply_hold(quote: Quote) -> dict:
    items = _product_lines(quote)
    if not items:
        return quote_inventory_call("quote-release", quote.id)
    return quote_inventory_call("quote-hold", quote.id, items=items)


def release_hold(quote: Quote) -> dict:
    return quote_inventory_call("quote-release", quote.id)


def transfer_hold_to_order(quote: Quote, order_id: int) -> dict:
    return quote_inventory_call("quote-transfer", quote.id, order_id=order_id)


def _still_valid(quote: Quote) -> bool:
    until = _aware(quote.valid_until)
    if not until:
        return quote.status in HOLDABLE_STATUSES
    return until > now_utc()


def sync_quote_hold(quote: Quote) -> None:
    """Lazy expiry / status-driven hold sync. Never raises past catalog errors into a read... actually send/toggle should raise; reads should be soft."""
    expire_if_needed(quote)
    if not getattr(quote, "reserve_inventory", False):
        # If a leftover hold exists (toggle was on before), release.
        try:
            st = hold_state(quote.id)
            if st.get("state") == "held":
                release_hold(quote)
        except Exception:
            log.exception("release leftover hold failed for quote %s", quote.id)
        return
    if quote.status in RELEASE_STATUSES or not _still_valid(quote):
        try:
            release_hold(quote)
        except Exception:
            log.exception("release hold failed for quote %s", quote.id)
        return
    if quote.status in HOLDABLE_STATUSES and _still_valid(quote):
        try:
            apply_hold(quote)
        except HTTPException:
            raise
        except Exception:
            log.exception("apply hold failed for quote %s", quote.id)


def stock_warnings(quote: Quote) -> list[dict]:
    """For unreserved (or any) quotes: warn when available < quoted qty."""
    lines = _product_lines(quote)
    if not lines:
        return []
    products = fetch_products([i["product_id"] for i in lines])
    held = False
    try:
        held = hold_state(quote.id).get("state") == "held"
    except Exception:
        held = False
    warns = []
    for it in lines:
        p = products.get(it["product_id"])
        avail = available_of(p)
        # If this quote currently holds, available already excludes the hold; add it back
        # so we compare against true warehouse remaining + this quote's own hold.
        if held and p is not None:
            # available is after our reserved qty; sellable for this quote is avail + held qty
            avail = avail + it["qty"]
            # Wait: available_of is on_hand-reserved, reserved includes this quote's qty,
            # so avail+qty is on_hand - (other reserves). That's the amount available to THIS quote.
            # Warning if that < quoted qty means even with our hold, something is wrong,
            # or for unreserved, avail < qty.
            # For unreserved, held is false, avail is true sellable.
        if avail < it["qty"]:
            warns.append({
                "product_id": it["product_id"],
                "qty": it["qty"],
                "available": avail if not held else max(0, avail),  # admin can see exact
                "name_fa": (p or {}).get("name_fa") or "",
                "sku": (p or {}).get("sku") or "",
            })
    return warns


def line_availability(quote: Quote) -> dict[int, int]:
    pids = [int(ln.product_id or 0) for ln in (quote.lines or []) if ln.product_id]
    products = fetch_products(pids)
    held_items = {}
    st = hold_state(quote.id)
    if st.get("state") == "held":
        for it in st.get("items") or []:
            held_items[int(it["product_id"])] = int(it["qty"])
    out = {}
    for pid, p in products.items():
        avail = available_of(p)
        # show sellable including this quote's own hold so admin sees what's free for this quote
        avail = avail + held_items.get(pid, 0)
        out[pid] = avail
    return out


def enrich_quote_out(data: dict, quote: Quote, *, admin: bool = False) -> dict:
    expire_if_needed(quote)
    # lazy release/hold on reads (soft)
    try:
        if getattr(quote, "reserve_inventory", False) and (quote.status in RELEASE_STATUSES or not _still_valid(quote)):
            release_hold(quote)
        elif getattr(quote, "reserve_inventory", False) is False:
            st = hold_state(quote.id)
            if st.get("state") == "held":
                release_hold(quote)
    except Exception:
        log.exception("lazy quote hold sync failed for %s", quote.id)

    st = hold_state(quote.id)
    data["reserve_inventory"] = bool(getattr(quote, "reserve_inventory", False))
    data["inventory_hold_state"] = st.get("state") or "none"
    data["inventory_hold_until"] = data.get("valid_until") if (
        data["reserve_inventory"] and st.get("state") == "held" and data.get("valid_until")
    ) else (data.get("valid_until") if data["reserve_inventory"] and quote.status in HOLDABLE_STATUSES and _still_valid(quote) else None)
    warns = []
    try:
        warns = stock_warnings(quote)
    except Exception:
        log.exception("stock warnings failed for quote %s", quote.id)
    data["stock_warnings"] = warns
    data["stock_warning"] = bool(warns) and not data["reserve_inventory"] and quote.status in ("sent", "changes_requested", "accepted")
    if admin:
        avail_map = {}
        try:
            avail_map = line_availability(quote)
        except Exception:
            log.exception("line availability failed for quote %s", quote.id)
        for ln in data.get("lines") or []:
            pid = ln.get("product_id")
            if pid:
                ln["available_stock"] = avail_map.get(int(pid))
    return data


def sweep_expired_holds(db: Session) -> int:
    rows = (
        db.query(Quote)
        .options(joinedload(Quote.lines))
        .filter(Quote.reserve_inventory.is_(True), Quote.status.in_(list(HOLDABLE_STATUSES) + ["expired", "superseded", "rejected", "cancelled"]))
        .all()
    )
    n = 0
    for q in rows:
        prev = q.status
        expire_if_needed(q)
        try:
            if q.status in RELEASE_STATUSES or not _still_valid(q):
                release_hold(q)
                n += 1
        except Exception:
            log.exception("sweep release failed for quote %s", q.id)
        if q.status != prev:
            db.add(q)
    db.commit()
    return n
