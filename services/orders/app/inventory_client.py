"""HTTP client for the catalog inventory service."""
from __future__ import annotations

import httpx
from fastapi import HTTPException

from app.config import settings
from app.internal_auth import internal_headers
from app.lifecycle import normalize


def inventory_call(action: str, order, items=None):
    payload = {"order_id": order.id}
    if items is None:
        items = [{"product_id": i.product_id, "qty": i.qty, "offer_id": getattr(i, "offer_id", None)} for i in (order.items or []) if getattr(i, "product_id", 0)]
    payload["items"] = items
    with httpx.Client(timeout=10.0) as client:
        r = client.post(f"{settings.catalog_service_url}/internal/inventory/{action}", json=payload, headers=internal_headers())
        if r.status_code != 200:
            raise HTTPException(
                r.status_code if r.status_code in (400, 409) else 400,
                f"خطای انبار ({action}): {r.text[:300]}",
            )
        return r.json()


def _line(i) -> dict:
    return {"product_id": i.product_id, "qty": i.qty, "offer_id": getattr(i, "offer_id", None)}


def platform_items(order) -> list[dict]:
    """Lines fulfilled by the platform vendor: they follow the parent order's admin lifecycle.
    Lines sold by other vendors follow their own sub-order (vendor_orders.sync_suborder_inventory)."""
    pid = int(settings.platform_vendor_id)
    return [_line(i) for i in (order.items or []) if getattr(i, "product_id", 0)
            and int(getattr(i, "vendor_id", None) or pid) == pid]


def sync_inventory_after_transition(order, dest: str, prev: str):
    prev_n = normalize(prev)
    items = platform_items(order)
    if not items:
        return
    if dest == "accepted" and prev_n == "pending":
        inventory_call("commit", order, items)
    elif dest in {"rejected", "cancelled"} and prev_n == "pending":
        inventory_call("release", order, items)
    elif dest == "cancelled" and prev_n in {"accepted", "preparing", "packing"}:
        inventory_call("restock", order, items)


def sync_suborder_inventory(vo, dest: str, prev: str):
    """A vendor sub-order moves its own lines: accept commits the reservation, reject/cancel before
    acceptance releases it, cancel after acceptance puts the stock back on the offer."""
    items = [_line(i) for i in (vo.items or []) if getattr(i, "product_id", 0)]
    if not items or vo.order is None:
        return
    if dest == "accepted" and prev == "new":
        inventory_call("commit", vo.order, items)
    elif dest in {"rejected", "cancelled"} and prev == "new":
        inventory_call("release", vo.order, items)
    elif dest == "cancelled" and prev in {"accepted", "preparing", "ready_for_pickup", "awaiting_collection", "handover_failed", "packed"}:
        inventory_call("restock", vo.order, items)
