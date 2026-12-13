"""HTTP calls to core services (catalog, orders, auth, notifications). Config-driven URLs only."""
from __future__ import annotations

import logging

import httpx
from fastapi import HTTPException

from app.config import settings
from app.internal_auth import internal_headers

log = logging.getLogger("vendor.core")


def request(method: str, base: str, path: str, *, json=None, params=None, files=None, headers=None, timeout=None) -> tuple[int, object]:
    try:
        request_headers = {**(headers or {}), **internal_headers()}
        with httpx.Client(timeout=settings.core_timeout_sec if timeout is None else timeout, headers=request_headers) as client:
            r = client.request(method, f"{base.rstrip('/')}{path}", json=json, params=params, files=files)
    except httpx.HTTPError as exc:
        log.warning("core call failed %s %s: %s", method, path, type(exc).__name__)
        return 503, {"detail": "core_unreachable"}
    try:
        data = r.json()
    except ValueError:
        data = {"detail": r.text[:300]}
    return r.status_code, data


def call(method: str, base: str, path: str, *, json=None, params=None, ok=(200, 201)) -> object:
    """Like request() but turns a core error into the same HTTP error for the caller."""
    code, data = request(method, base, path, json=json, params=params)
    if code not in ok:
        detail = data.get("detail") if isinstance(data, dict) else data
        if code >= 500 or code in (401, 403):
            raise HTTPException(502, detail={"message_fa": "سرویس مرکزی در دسترس نیست؛ کمی بعد دوباره تلاش کنید", "code": "core_error"})
        raise HTTPException(code, detail=detail)
    return data


def catalog(method, path, **kw):
    return call(method, settings.catalog_service_url, path, **kw)


def orders(method, path, **kw):
    return call(method, settings.orders_service_url, path, **kw)


def auth(method, path, **kw):
    return call(method, settings.auth_service_url, path, **kw)


def notify(payload: dict) -> tuple[int, object]:
    """Send a small notification request and return its enqueue/delivery result."""
    code, _ = request("POST", settings.notifications_service_url, "/internal/send", json=payload)
    if code not in (200, 201, 202):
        log.warning("notification not queued: http %s", code)
    return code, _

