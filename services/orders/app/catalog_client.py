"""Internal catalog product fetches (full stock). Public /products hides exact counts."""
from __future__ import annotations

import httpx
from fastapi import HTTPException

from app.config import settings
from app.internal_auth import internal_headers


def _client():
    return httpx.Client(timeout=10.0, headers=internal_headers())


def fetch_product(product_id: int) -> dict | None:
    with _client() as client:
        r = client.get(f"{settings.catalog_service_url}/internal/products/{int(product_id)}")
        if r.status_code == 404:
            return None
        if r.status_code != 200:
            raise HTTPException(502, "خطا در دریافت اطلاعات محصول")
        return r.json()


def fetch_products(ids: list[int]) -> dict[int, dict]:
    ids = [int(i) for i in ids if i]
    if not ids:
        return {}
    uniq = sorted(set(ids))
    qs = ",".join(str(i) for i in uniq)
    with _client() as client:
        r = client.get(f"{settings.catalog_service_url}/internal/products", params={"ids": qs})
        if r.status_code != 200:
            raise HTTPException(502, "خطا در دریافت اطلاعات محصول")
        rows = r.json() or []
    out = {}
    if isinstance(rows, list):
        for row in rows:
            try:
                out[int(row["id"])] = row
            except (KeyError, TypeError, ValueError):
                continue
    return out


def require_product(product_id: int) -> dict:
    p = fetch_product(product_id)
    if not p:
        raise HTTPException(400, detail={"message_fa": "محصول پیدا نشد", "code": "product_not_found"})
    return p


def available_of(product: dict | None) -> int:
    if not product:
        return 0
    if product.get("deleted_at") or not product.get("is_active", True):
        return 0
    try:
        return max(0, int(product.get("stock") or 0))
    except (TypeError, ValueError):
        return 0
