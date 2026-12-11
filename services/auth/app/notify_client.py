"""Hand OTP codes to the notifications service for delivery.

Codes are still generated, hashed and verified here in auth; notifications only
delivers them. If NOTIFICATIONS_SERVICE_URL is unset or the service is down, delivery
is attempted through an explicitly configured local provider; missing delivery fails closed.
"""
from __future__ import annotations

import logging
import os

import httpx

from app.internal_auth import internal_headers

log = logging.getLogger("marketplace.auth.notify")


def notifications_url() -> str:
    return (os.environ.get("NOTIFICATIONS_SERVICE_URL") or "").strip().rstrip("/")


def send_otp(*, channel: str, target: str, code: str, purpose: str, challenge_id: int | None, ttl_min: int) -> bool:
    """True only when notifications queued or sent at least one requested message."""
    base = notifications_url()
    if not base:
        return False
    body = {
        "event": "otp_signup" if purpose == "creator_signup" else f"otp_{purpose}",
        "to": [{"channel": "email" if channel == "email" else "sms", "address": target}],
        "data": {"code": code, "ttl_min": ttl_min},
        "idempotency_key": f"otp:{challenge_id}" if challenge_id else None,
        "priority": 1,
        "expires_in_sec": max(60, ttl_min * 60),
        "sensitive": True,
    }
    try:
        r = httpx.post(f"{base}/internal/send", json=body, headers=internal_headers(), timeout=4.0)
    except httpx.HTTPError as e:
        log.warning("notifications unreachable (%s); using local OTP fallback", type(e).__name__)
        return False
    if r.status_code != 200:
        log.warning("notifications returned HTTP %s; using local OTP fallback", r.status_code)
        return False
    try:
        response = r.json()
    except (ValueError, AttributeError):
        log.warning("notifications returned an unreadable OTP response; using local fallback")
        return False
    messages = response.get("messages") if isinstance(response, dict) else None
    if not isinstance(messages, list) or not messages:
        log.warning("notifications did not queue an OTP message; using local fallback")
        return False
    statuses = [item.get("status") for item in messages if isinstance(item, dict)]
    if any(status in ("queued", "sent") for status in statuses):
        return True
    log.warning("notifications skipped all OTP messages; using local fallback")
    return False
