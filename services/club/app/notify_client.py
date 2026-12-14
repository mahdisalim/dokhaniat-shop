"""Best-effort, post-commit email notices sent through the notifications service."""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

import httpx

from app.config import settings

log = logging.getLogger("club.notifications")
_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="club-notif")
recorders: list[Callable[[dict], None]] = []


def _post(payload: dict) -> None:
    base = (settings.notifications_service_url or "").strip().rstrip("/")
    token = (settings.internal_api_token or "").strip()
    if not base or not token:
        return
    try:
        response = httpx.post(
            f"{base}/internal/send",
            json=payload,
            headers={"X-Internal-Token": token},
            timeout=3.0,
        )
        if response.status_code != 200:
            log.warning("club notification %s returned HTTP %s", payload.get("event"), response.status_code)
    except httpx.HTTPError as exc:
        log.warning("club notification %s unavailable: %s", payload.get("event"), type(exc).__name__)


def send(event: str, *, user_id: int, data: dict, idempotency_key: str, user_realm: str = "customer") -> None:
    """Queue one email notice without delaying or breaking the club worker."""
    payload = {
        "event": event,
        "user_id": int(user_id),
        "user_realm": user_realm,
        "channels": ["email"],
        "data": dict(data),
        "idempotency_key": idempotency_key[:160],
    }
    for callback in list(recorders):
        try:
            callback(payload)
        except Exception:  # noqa: BLE001 - test recorders must not change worker behavior
            log.exception("club notification recorder failed")
    if recorders or not settings.notifications_service_url or not settings.internal_api_token:
        return
    try:
        _pool.submit(_post, payload)
    except RuntimeError:  # interpreter shutting down
        return
