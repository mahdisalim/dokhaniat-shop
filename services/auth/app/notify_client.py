"""Hand OTP codes to the notifications service for delivery.

Codes are still generated, hashed and verified here in auth; notifications only
delivers them. If NOTIFICATIONS_SERVICE_URL is unset or the service is down, the
legacy in-process provider (devlog unless configured) is used so signup never breaks.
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
    """True when notifications accepted the message; False means: use the local fallback."""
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
    return True
