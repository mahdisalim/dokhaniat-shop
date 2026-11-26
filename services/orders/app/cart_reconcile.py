"""Reconcile cart lines with current catalog price and available stock."""
from __future__ import annotations

import json

from fastapi import HTTPException

from app.catalog_client import available_of, fetch_products

MSG_PRICE = "قیمت این کالا تغییر کرد"
MSG_STOCK = "موجودی این کالا در این لحظه {n} عدد است"
MSG_UNAVAILABLE = "ناموجود شد"
MSG_ONLY_N = "فقط {n} عدد موجود است"
MSG_CALL = "این کالا با «تماس بگیرید» عرضه می‌شود و از سبد خرید و پرداخت آنلاین خارج است"


def stock_error(available: int, status: int = 400) -> HTTPException:
    n = max(0, int(available))
    return HTTPException(
        status_code=status,
        detail={"message_fa": MSG_ONLY_N.format(n=n), "code": "insufficient_stock", "available": n},
    )


def _notices_of(item) -> list[dict]:
    raw = getattr(item, "notice_json", None) or ""
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return []
    return data if isinstance(data, list) else []


def _set_notices(item, notices: list[dict]) -> None:
    item.notice_json = json.dumps(notices, ensure_ascii=False) if notices else ""


def _is_sellable(product: dict | None) -> bool:
    if not product or product.get("deleted_at") or not product.get("is_active", True):
        return False
    if product.get("price_on_request"):
        return False
    return available_of(product) > 0


def is_call_for_price(product: dict | None) -> bool:
    return bool(product) and bool(product.get("price_on_request"))


def reject_if_call_for_price(product: dict | None) -> None:
    if is_call_for_price(product):
        raise HTTPException(
            400,
            detail={"message_fa": MSG_CALL, "code": "price_on_request"},
        )


def _append(notices: list[dict], code: str, message_fa: str, **extra) -> list[dict]:
    notices = [n for n in notices if n.get("code") != code]
    row = {"code": code, "message_fa": message_fa}
    row.update(extra)
    notices.append(row)
    return notices


def reconcile_items(items: list, *, price_locked: bool = False) -> list[dict]:
    """Mutate items in place. Returns change records for the current pass (for the banner).

    Does not acknowledge/clear notices. GET /cart should call this; POST /cart/ack clears.
    """
    if not items:
        return []
    products = fetch_products([getattr(i, "product_id", 0) for i in items])
    # Phase 1: lines bound to a vendor offer use that offer's price / stock.
    from app.offers import fetch_offers, overlay
    offer_ids = [getattr(i, "offer_id", None) for i in items]
    offers = fetch_offers(offer_ids) if any(offer_ids) else {}
    products = {
        int(i.product_id): overlay(products[int(i.product_id)], getattr(i, "offer_id", None), offers)
        for i in items if int(i.product_id) in products
    }
    changes: list[dict] = []
    for item in items:
        pid = int(item.product_id)
        product = products.get(pid)
        notices = _notices_of(item)
        seen_price = getattr(item, "seen_price_toman", None)
        if seen_price is None:
            seen_price = int(item.unit_price_toman or 0)
            item.seen_price_toman = seen_price

        if not _is_sellable(product):
            call = is_call_for_price(product)
            code = "price_on_request" if call else "unavailable"
            msg = MSG_CALL if call else MSG_UNAVAILABLE
            if not item.unavailable:
                changes.append({"product_id": pid, "sku": item.sku, "name_fa": item.name_fa, "code": code, "message_fa": msg})
            item.unavailable = True
            item._available = 0
            notices = _append(notices, code, msg)
            _set_notices(item, notices)
            continue

        item.unavailable = False
        item._vendor_id = product.get("vendor_id")
        item._vendor_name_fa = product.get("vendor_name_fa") or ""
        notices = [n for n in notices if n.get("code") != "unavailable"]
        avail = available_of(product)
        item._available = avail
        name = product.get("name_fa") or item.name_fa
        sku = product.get("sku") or item.sku
        item.name_fa = name
        item.sku = sku

        if int(item.qty or 0) > avail:
            item.qty = avail
            msg = MSG_STOCK.format(n=avail)
            notices = _append(notices, "stock_clamped", msg, available=avail)
            changes.append({"product_id": pid, "sku": sku, "name_fa": name, "code": "stock_clamped", "message_fa": msg, "available": avail})

        locked = price_locked or bool(getattr(item, "price_locked", False))
        current = int(product.get("price_toman") or 0)
        old = int(item.unit_price_toman or 0)
        if not locked and current and current != old:
            item.unit_price_toman = current
            if int(item.seen_price_toman or 0) != current:
                notices = _append(notices, "price_changed", MSG_PRICE, old_price_toman=int(item.seen_price_toman or old), new_price_toman=current)
                changes.append({
                    "product_id": pid, "sku": sku, "name_fa": name, "code": "price_changed",
                    "message_fa": MSG_PRICE, "old_price_toman": int(item.seen_price_toman or old),
                    "new_price_toman": current,
                })
        _set_notices(item, notices)
    return changes


def acknowledge_items(items: list) -> None:
    for item in items:
        item.seen_price_toman = int(item.unit_price_toman or 0)
        item.notice_json = ""
        # unavailable stays until the customer removes the line


def line_out(item) -> dict:
    notices = _notices_of(item)
    old_price = None
    for n in notices:
        if n.get("code") == "price_changed":
            old_price = n.get("old_price_toman")
    return {
        "id": item.id,
        "product_id": item.product_id,
        "sku": item.sku,
        "name_fa": item.name_fa,
        "unit_price_toman": int(item.unit_price_toman or 0),
        "qty": int(item.qty or 0),
        "unavailable": bool(getattr(item, "unavailable", False)),
        "notices": notices,
        "old_price_toman": old_price,
        "price_locked": bool(getattr(item, "price_locked", False)),
        "available": getattr(item, "_available", None),
        "offer_id": getattr(item, "offer_id", None),
        "vendor_id": getattr(item, "_vendor_id", None),
        "vendor_name_fa": getattr(item, "_vendor_name_fa", "") or "",
    }


def cart_payload(cart, changes: list[dict] | None = None, *, extra: dict | None = None) -> dict:
    items = list(cart.items or [])
    item_outs = [line_out(i) for i in items]
    blocked = any(i["unavailable"] for i in item_outs)
    # banners: current notices still on lines (so a later GET still shows until ACK)
    summary = []
    seen = set()
    for i in item_outs:
        for n in i["notices"]:
            key = (i["product_id"], n.get("code"))
            if key in seen:
                continue
            seen.add(key)
            summary.append({
                "product_id": i["product_id"],
                "sku": i["sku"],
                "name_fa": i["name_fa"],
                "code": n.get("code"),
                "message_fa": n.get("message_fa"),
                "old_price_toman": n.get("old_price_toman"),
                "new_price_toman": n.get("new_price_toman"),
                "available": n.get("available"),
            })
    total = sum(int(i.unit_price_toman or 0) * int(i.qty or 0) for i in items if not getattr(i, "unavailable", False))
    out = {
        "id": cart.id,
        "user_id": getattr(cart, "user_id", None),
        "items": item_outs,
        "total_toman": total,
        "item_count": sum(int(i.qty or 0) for i in items if not getattr(i, "unavailable", False)),
        "changes": changes or [],
        "changes_summary": summary,
        "checkout_blocked": blocked,
        "has_changes": bool(summary),
    }
    if extra:
        out.update(extra)
    return out
