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


def sync_inventory_after_transition(order, dest: str, prev: str):
    prev_n = normalize(prev)
    if dest == "accepted" and prev_n == "pending":
        inventory_call("commit", order)
    elif dest in {"rejected", "cancelled"} and prev_n == "pending":
        inventory_call("release", order)
    elif dest == "cancelled" and prev_n in {"accepted", "preparing", "packing"}:
        inventory_call("restock", order)
