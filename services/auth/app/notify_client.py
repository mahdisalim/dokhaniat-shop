"""Hand OTP codes to the notifications service for delivery.

Codes are still generated, hashed and verified here in auth; notifications only
delivers them. If NOTIFICATIONS_SERVICE_URL is unset or the service is down, delivery
is attempted through an explicitly configured local provider; missing delivery fails closed.
"""
from __future__ import annotations

import logging
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx

from app.config import settings
from app.internal_auth import internal_headers

log = logging.getLogger("marketplace.auth.notify")
_security_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="auth-security-notif")
security_recorders = []
IDENTITY_REALMS = {"customer", "creator", "seller", "admin"}


def _identity_realm() -> str:
    configured = (settings.auth_realm or "").strip().lower()
    return configured if configured in IDENTITY_REALMS else "customer"


def notifications_url() -> str:
    return (os.environ.get("NOTIFICATIONS_SERVICE_URL") or "").strip().rstrip("/")


def send_security_alert(*, user_id: int, action_fa: str) -> bool:
    """Best-effort async notice after a committed account-security change."""
    enabled = (os.environ.get("SECURITY_ALERTS_ENABLED", "true") or "true").strip().lower()
    if enabled not in {"1", "true", "yes", "on"}:
        return False
    user_realm = _identity_realm()
    payload = {
        "event": "account_security",
        "user_id": int(user_id),
        "user_realm": user_realm,
        "channels": ["email", "sms"],
        "data": {"action_fa": action_fa, "time_hm": datetime.now(ZoneInfo("Asia/Tehran")).strftime("%H:%M")},
        "idempotency_key": f"account-security:{user_realm}:{int(user_id)}:{uuid.uuid4().hex}",
    }
    for recorder in list(security_recorders):
        try:
            recorder(payload)
        except Exception:  # noqa: BLE001 - security notices never affect account operations
            log.exception("security notification recorder failed")
    if security_recorders:
        return True
    if not notifications_url():
        return False
    try:
        _security_pool.submit(_post_security_alert, payload)
        return True
    except RuntimeError:  # interpreter shutting down
        return False


def _post_security_alert(payload: dict) -> None:
    base = notifications_url()
    if not base:
        return
    try:
        r = httpx.post(f"{base}/internal/send", json=payload, headers=internal_headers(), timeout=2.0)
        if r.status_code != 200:
            log.warning("account security notification returned HTTP %s", r.status_code)
    except httpx.HTTPError as e:
        log.warning("account security notification unavailable: %s", type(e).__name__)


def send_otp(*, channel: str, target: str, code: str, purpose: str, challenge_id: int | None, ttl_min: int) -> bool:
    """True only when notifications queued or sent at least one requested message."""
    base = notifications_url()
    if not base:
        return False
    realm = _identity_realm()
    # Keep old customer/legacy keys stable. Separate Auth databases can issue the
    # same challenge id at the same time, so other realms need distinct outbox keys.
    idempotency_key = f"otp:{challenge_id}"
    if realm != "customer":
        idempotency_key = f"otp:{realm}:{challenge_id}"
    body = {
        "event": "otp_signup" if purpose == "creator_signup" else f"otp_{purpose}",
        "to": [{"channel": "email" if channel == "email" else "sms", "address": target}],
        "data": {"code": code, "ttl_min": ttl_min},
        "idempotency_key": idempotency_key if challenge_id else None,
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
