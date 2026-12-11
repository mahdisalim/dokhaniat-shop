"""Kavenegar SMS (REST). Inactive until KAVENEGAR_API_KEY is set; devlog is used meanwhile.

Env:
  KAVENEGAR_API_KEY          — turns SMS on (SMS_PROVIDER=auto) and phone signup (auth PHONE_SIGNUP_MODE=auto)
  KAVENEGAR_SENDER           — sender line number for normal SMS (optional; account default otherwise)
  KAVENEGAR_OTP_TEMPLATE     — default Verify Lookup template for every OTP
  KAVENEGAR_SIGNUP_TEMPLATE  — otp_signup          (falls back to KAVENEGAR_OTP_TEMPLATE)
  KAVENEGAR_LOGIN_TEMPLATE   — otp_login           (falls back to KAVENEGAR_OTP_TEMPLATE)
  KAVENEGAR_RESET_TEMPLATE   — otp_reset           (falls back to KAVENEGAR_OTP_TEMPLATE)
  KAVENEGAR_VERIFY_TEMPLATE  — otp_add_identifier  (falls back to KAVENEGAR_OTP_TEMPLATE)
Token mapping for every Verify Lookup template: %token% = the code (digits only);
%token2% = validity in minutes (sent only when KAVENEGAR_SEND_TTL_TOKEN=1).
Without any template, OTP and staff notices go as a normal SMS (sms/send) with the Persian text.
The API key is part of the URL, so URLs and raw errors are never logged.
"""
from __future__ import annotations

import os

import httpx

from app.providers.base import DeliveryError, OutMessage, Provider, Result

BASE = "https://api.kavenegar.com/v1"


def _env(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def kavenegar_configured() -> bool:
    return bool(_env("KAVENEGAR_API_KEY"))


def _receptor(phone: str) -> str:
    p = phone.strip()
    if p.startswith("+98"):
        return "0" + p[3:]
    return p


EVENT_TEMPLATE_ENV = {
    "otp_signup": "KAVENEGAR_SIGNUP_TEMPLATE",
    "otp_login": "KAVENEGAR_LOGIN_TEMPLATE",
    "otp_reset": "KAVENEGAR_RESET_TEMPLATE",
    "otp_add_identifier": "KAVENEGAR_VERIFY_TEMPLATE",
}


def template_for(event: str) -> str:
    specific = EVENT_TEMPLATE_ENV.get(event or "")
    return (_env(specific) if specific else "") or _env("KAVENEGAR_OTP_TEMPLATE")


class KavenegarProvider(Provider):
    name = "kavenegar"

    def __init__(self, client: httpx.Client | None = None):
        self._client = client

    def _post(self, path: str, data: dict) -> dict:
        key = _env("KAVENEGAR_API_KEY")
        url = f"{BASE}/{key}/{path}"
        try:
            if self._client is not None:
                r = self._client.post(url, data=data, timeout=15)
            else:
                with httpx.Client(timeout=15) as c:
                    r = c.post(url, data=data)
        except httpx.HTTPError as e:
            raise DeliveryError(f"Kavenegar network error: {type(e).__name__}") from None
        try:
            body = r.json()
        except ValueError:
            body = {}
        ret = (body or {}).get("return") or {}
        status = int(ret.get("status") or r.status_code)
        if status != 200:
            # Kavenegar 4xx responses are request/configuration failures (including credit,
            # sender, template and IP restrictions). Retrying those cannot help; leave timeout,
            # too-early and rate-limit responses retryable.
            permanent = 400 <= status < 500 and status not in (408, 425, 429)
            raise DeliveryError(f"Kavenegar status {status}: {str(ret.get('message') or '')[:160]}", permanent=permanent)
        entries = (body or {}).get("entries") or []
        return entries[0] if entries else {}

    def send(self, msg: OutMessage) -> Result:
        to = _receptor(msg.to)
        template = template_for(getattr(msg, "event", "") or "")
        if msg.otp_code and template:
            data = {"receptor": to, "token": msg.otp_code, "template": template}
            ttl = str((msg.meta or {}).get("ttl_min") or "")
            if _env("KAVENEGAR_SEND_TTL_TOKEN") == "1" and ttl.isdigit():
                data["token2"] = ttl
            entry = self._post("verify/lookup.json", data)
        else:
            data = {"receptor": to, "message": msg.text}
            sender = _env("KAVENEGAR_SENDER")
            if sender:
                data["sender"] = sender
            entry = self._post("sms/send.json", data)
        return Result(ok=True, provider=self.name, ref=str(entry.get("messageid") or "")[:128])
