"""Client for the internal notifications service.

Fire-and-forget: the HTTP call runs on a small background pool so a slow mail
server never slows an order or ticket request. Every call carries an idempotency
key, so a repeated call never sends twice. No-op when NOTIFICATIONS_SERVICE_URL
is unset (tests, local dev).
"""
from __future__ import annotations

import logging
import os
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

import httpx
from sqlalchemy import event as sqlalchemy_event

from app.internal_auth import internal_headers

log = logging.getLogger("marketplace.orders.notif")
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="notif")
# Test hook: callables receiving each payload before it is sent.
recorders: list[Callable[[dict], None]] = []
_AFTER_COMMIT_KEY = "_orders_notification_after_commit"


def after_commit(db, callback: Callable[[], None]) -> None:
    """Run a notification callback only after this DB transaction commits.

    Payloads are captured before commit, while ORM objects are still attached. A rollback
    clears them, so an uncommitted order/return transition can never notify a customer.
    """
    callbacks = db.info.setdefault(_AFTER_COMMIT_KEY, [])
    callbacks.append(callback)
    if db.info.get(_AFTER_COMMIT_KEY + "_listening"):
        return

    def committed(session) -> None:
        sqlalchemy_event.remove(session, "after_rollback", rolled_back)
        session.info.pop(_AFTER_COMMIT_KEY + "_listening", None)
        pending = session.info.pop(_AFTER_COMMIT_KEY, [])
        for fn in pending:
            try:
                fn()
            except Exception:  # noqa: BLE001 - notifications must not affect committed business work
                log.exception("post-commit notification callback failed")

    def rolled_back(session) -> None:
        sqlalchemy_event.remove(session, "after_commit", committed)
        session.info.pop(_AFTER_COMMIT_KEY + "_listening", None)
        session.info.pop(_AFTER_COMMIT_KEY, None)

    db.info[_AFTER_COMMIT_KEY + "_listening"] = True
    sqlalchemy_event.listen(db, "after_commit", committed, once=True)
    sqlalchemy_event.listen(db, "after_rollback", rolled_back, once=True)


def base_url() -> str:
    return (os.environ.get("NOTIFICATIONS_SERVICE_URL") or "").strip().rstrip("/")


def public_url(path: str) -> str:
    base = (os.environ.get("PUBLIC_BASE_URL") or "http://shop.local").rstrip("/")
    return f"{base}{path}"


def admin_url(path: str) -> str:
    base = (os.environ.get("ADMIN_BASE_URL") or "http://admin.shop.local").rstrip("/")
    return f"{base}{path}"


def _post(payload: dict) -> None:
    url = base_url()
    try:
        r = httpx.post(f"{url}/internal/send", json=payload, headers=internal_headers(), timeout=5.0)
        if r.status_code != 200:
            log.warning("notifications %s -> HTTP %s", payload.get("event"), r.status_code)
    except httpx.HTTPError as e:
        log.warning("notifications %s unreachable: %s", payload.get("event"), type(e).__name__)


def send(event: str, *, data: dict, idempotency_key: str, to: list[tuple[str, str]] | None = None,
         user_id: int | None = None, staff: bool = False, extra_staff_phones: list[str] | None = None,
         channels: list[str] | None = None) -> None:
    payload = {
        "event": event,
        "data": data,
        "idempotency_key": idempotency_key[:160],
        "to": [{"channel": c, "address": a} for c, a in (to or []) if a],
        "user_id": int(user_id) if user_id else None,
        "staff": staff,
        "extra_staff_phones": list(extra_staff_phones or []),
    }
    if channels:
        payload["channels"] = channels
    for fn in list(recorders):
        try:
            fn(payload)
        except Exception:
            log.exception("notif recorder failed")
    if not base_url():
        return
    try:
        _pool.submit(_post, payload)
    except RuntimeError:  # interpreter shutting down
        _post(payload)


def admin_call(method: str, path: str, *, json: dict | None = None, params: dict | None = None) -> httpx.Response:
    """Synchronous call for the admin proxy (orders checks the admin JWT first)."""
    url = base_url()
    if not url:
        raise RuntimeError("NOTIFICATIONS_SERVICE_URL is not set")
    return httpx.request(method, f"{url}/internal/admin{path}", json=json, params=params,
                         headers=internal_headers(), timeout=30.0)
