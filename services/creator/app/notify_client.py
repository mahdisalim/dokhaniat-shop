"""Fire-and-forget email notices to the internal notifications service."""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

import httpx

from app.config import settings

log = logging.getLogger("creator.notifications")
_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="creator-notif")
recorders: list[Callable[[dict], None]] = []


def send(payload: dict) -> None:
    for callback in list(recorders):
        try:
            callback(payload)
        except Exception:  # noqa: BLE001 - recorders are test-only observers
            log.exception("creator notification recorder failed")
    base = (settings.notifications_service_url or "").strip().rstrip("/")
    if recorders or not base or not settings.internal_api_token:
        return
    try:
        _pool.submit(_post, base, payload)
    except RuntimeError:  # interpreter shutting down
        return


def _post(base: str, payload: dict) -> None:
    try:
        response = httpx.post(f"{base}/internal/send", json=payload,
                              headers={"X-Internal-Token": settings.internal_api_token}, timeout=3.0)
        if response.status_code not in (200, 201, 202):
            log.warning("creator notification returned HTTP %s", response.status_code)
    except httpx.HTTPError as exc:
        log.warning("creator notification unavailable: %s", type(exc).__name__)


def review_status(*, user_id: int, item_fa: str, status_fa: str, reason: str, key: str) -> None:
    send({"event": "creator_review_status", "user_id": int(user_id), "user_realm": "creator", "channels": ["email"],
          "data": {"item_fa": item_fa, "status_fa": status_fa, "reason": reason},
          "idempotency_key": key[:160]})


def withdrawal_status(*, user_id: int, data: dict, key: str) -> None:
    variant = str(data.get("variant") or "")
    channels = ["email", "sms"] if variant in {"paid", "rejected"} else ["email"]
    send({"event": "withdrawal_status", "user_id": int(user_id), "user_realm": "creator", "channels": channels,
          "data": data, "idempotency_key": key[:160]})
