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
Only OTP may use the existing normal-SMS fallback when no OTP template is configured.
Non-OTP notices always require an event-specific Verify Lookup template; they never use sms/send.
The API key is part of the URL, so URLs and raw errors are never logged.
"""
from __future__ import annotations

import os
import json
import re

import httpx

from app.providers.base import DeliveryError, OutMessage, Provider, Result
from app.messages import sms_mapping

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


def event_templates() -> dict:
    try:
        value = json.loads(_env("KAVENEGAR_EVENT_TEMPLATES_JSON") or "{}")
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def event_template(event: str, data: dict | None = None) -> dict | None:
    data = data or {}
    # Configuration may override the Kavenegar template name, but it may not
    # introduce an unreviewed event or variant into the SMS surface.
    if sms_mapping(event, data) is None:
        return None
    configured = _env("KAVENEGAR_EVENT_TEMPLATES_JSON")
    mapping = event_templates()
    variant = str(data.get("variant") or "").strip()
    if not variant and event == "order_status":
        status = str(data.get("status") or "").strip().lower()
        variant = "cancelled" if status == "canceled" else status if status in {"cancelled", "rejected"} else ""
    spec = mapping.get(f"{event}:{variant}") if variant else mapping.get(event)
    if configured and variant and spec is None:
        # An explicit mapping is authoritative; never use a generic event
        # mapping for a variant that has no approved Kavenegar template.
        return None
    # A configured mapping is authoritative: a missing event/variant must skip.
    # With no env override, use the same in-code catalog as the email copy.
    if not configured:
        spec = sms_mapping(event, data)
    if not isinstance(spec, dict) or not str(spec.get("template") or "").strip():
        return None
    tokens = spec.get("tokens") or {}
    if not isinstance(tokens, dict):
        return None
    return {"template": str(spec["template"]).strip(), "tokens": tokens}


def _token_value(token: str, value: object) -> str:
    text = ("" if value is None else str(value)).replace("\r", " ").replace("\n", " ")
    if token in {"token", "token2", "token3"}:
        text = re.sub(r"[\s_]+", "-", text)
    elif token in {"token10", "token20"}:
        max_spaces = 5 if token == "token10" else 8
        text = re.sub(r"\s+", " ", text)
        count = 0
        normalized = []
        for char in text:
            if char == " ":
                count += 1
                normalized.append(" " if count <= max_spaces else "\u200c")
            else:
                normalized.append(char)
        text = "".join(normalized)
    if len(text) > 100:
        text = text[:99] + "…"
    return text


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
        if msg.otp_code:
            if template:
                data = {"receptor": to, "token": msg.otp_code, "template": template}
                ttl = str((msg.meta or {}).get("ttl_min") or "")
                if _env("KAVENEGAR_SEND_TTL_TOKEN") == "1" and ttl.isdigit():
                    data["token2"] = ttl
                entry = self._post("verify/lookup.json", data)
            else:
                # Preserve the existing OTP fallback exactly; the no-free-form rule
                # below applies only to non-OTP notifications.
                data = {"receptor": to, "message": msg.text}
                sender = _env("KAVENEGAR_SENDER")
                if sender:
                    data["sender"] = sender
                entry = self._post("sms/send.json", data)
        else:
            spec = event_template(msg.event, (msg.meta or {}).get("data") or {})
            if not spec:
                return Result(ok=True, provider=self.name, skipped=True, skip_reason="no sms template")
            data = {"receptor": to, "template": spec["template"]}
            source = (msg.meta or {}).get("data") or {}
            for token, key in spec["tokens"].items():
                token = str(token).strip()
                if token not in {"token", "token2", "token3", "token10", "token20"}:
                    continue
                data[token] = _token_value(token, source.get(str(key), ""))
            entry = self._post("verify/lookup.json", data)
        return Result(ok=True, provider=self.name, ref=str(entry.get("messageid") or "")[:128])
