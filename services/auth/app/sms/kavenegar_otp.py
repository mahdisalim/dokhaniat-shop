"""Send one-time SMS codes from the owning Auth realm to the SMS provider."""
from __future__ import annotations

import logging
import os

import httpx

from app.sms.provider import DevLogProvider

log = logging.getLogger("marketplace.sms.otp")
BASE = "https://api.kavenegar.com/v1"

_TEMPLATE_ENV = {
    "signup": "KAVENEGAR_SIGNUP_TEMPLATE",
    "creator_signup": "KAVENEGAR_SIGNUP_TEMPLATE",
    "login": "KAVENEGAR_LOGIN_TEMPLATE",
    "reset": "KAVENEGAR_RESET_TEMPLATE",
    "add_identifier": "KAVENEGAR_VERIFY_TEMPLATE",
}


def _env(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def _receptor(phone: str) -> str:
    value = (phone or "").strip()
    return "0" + value[3:] if value.startswith("+98") else value


def _template_for(purpose: str) -> str:
    specific = _TEMPLATE_ENV.get(purpose)
    return (_env(specific) if specific else "") or _env("KAVENEGAR_OTP_TEMPLATE")


def send_otp(phone: str, code: str, purpose: str, ttl_min: int, fallback_text: str) -> bool:
    """Use the shared provider credential without routing OTP through shared storage."""
    provider = (_env("SMS_PROVIDER") or "auto").lower()
    if provider == "devlog":
        return DevLogProvider().send(phone, fallback_text).get("ok") is True
    if provider in {"off", "disabled", "none", "smsir", "sms.ir", "sms_ir"}:
        return False
    if provider not in {"auto", "kavenegar", "kaveh"}:
        return False

    key = _env("KAVENEGAR_API_KEY")
    if not key:
        return False

    receptor = _receptor(phone)
    template = _template_for(purpose)
    if template:
        path = "verify/lookup.json"
        data = {"receptor": receptor, "token": code, "template": template}
        ttl = str(ttl_min)
        if _env("KAVENEGAR_SEND_TTL_TOKEN") == "1" and ttl.isdigit():
            data["token2"] = ttl
    else:
        # Keep the existing OTP free-form fallback when the provider has no
        # Verify Lookup template configured. This path is only for OTP.
        path = "sms/send.json"
        data = {"receptor": receptor, "message": fallback_text}
        sender = _env("KAVENEGAR_SENDER")
        if sender:
            data["sender"] = sender

    try:
        response = httpx.post(f"{BASE}/{key}/{path}", data=data, timeout=15)
        try:
            payload = response.json()
        except (ValueError, AttributeError):
            payload = {}
        result = (payload or {}).get("return") or {}
        status = int(result.get("status") or response.status_code)
        if status != 200:
            log.warning("Kavenegar OTP delivery failed with status %s", status)
            return False
        return True
    except httpx.HTTPError as exc:
        # The API key is part of the request URL. Log only the exception class.
        log.warning("Kavenegar OTP delivery failed (%s)", type(exc).__name__)
        return False
