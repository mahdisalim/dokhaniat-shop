"""Channel adapters. Choice via env so providers are swappable:

MAIL_PROVIDER = auto | smtp | devlog | off   (auto: smtp once SMTP is configured, otherwise off)
SMS_PROVIDER  = auto | kavenegar | devlog | off (auto: Kavenegar once a key is set, otherwise off)
"""
from __future__ import annotations

import os

from app.providers.base import DeliveryError, OutMessage, Provider, Result
from app.providers.devlog import DevLogProvider
from app.providers.smtp import SmtpProvider, smtp_configured
from app.providers.kavenegar import KavenegarProvider, kavenegar_configured


class OffProvider(Provider):
    name = "off"

    def send(self, msg: OutMessage) -> Result:
        return Result(ok=True, provider=self.name, ref="", skipped=True)


def _choice(var: str) -> str:
    return (os.environ.get(var) or "auto").strip().lower()


def mail_provider() -> Provider:
    c = _choice("MAIL_PROVIDER")
    if c in ("off", "disabled", "none"):
        return OffProvider()
    if c in ("smtp", "email", "auto") and smtp_configured():
        return SmtpProvider()
    if c == "devlog":
        return DevLogProvider("email")
    return OffProvider()


def sms_provider() -> Provider:
    c = _choice("SMS_PROVIDER")
    if c in ("off", "disabled", "none"):
        return OffProvider()
    if c in ("kavenegar", "kaveh", "auto") and kavenegar_configured():
        return KavenegarProvider()
    if c == "devlog":
        return DevLogProvider("sms")
    return OffProvider()


def provider_for(channel: str) -> Provider:
    return mail_provider() if channel == "email" else sms_provider()


def status() -> dict:
    """Which adapter is active, without any secret values."""
    return {
        "email": {
            "setting": _choice("MAIL_PROVIDER"),
            "active": mail_provider().name,
            "smtp_host": (os.environ.get("SMTP_HOST") or "").strip(),
            "smtp_port": int(os.environ.get("SMTP_PORT") or 587),
            "smtp_user_set": bool((os.environ.get("SMTP_USER") or "").strip()),
            "smtp_password_set": bool((os.environ.get("SMTP_PASSWORD") or "").strip()),
            "mail_from": (os.environ.get("MAIL_FROM") or "").strip(),
        },
        "sms": {
            "setting": _choice("SMS_PROVIDER"),
            "active": sms_provider().name,
            "api_key_set": kavenegar_configured(),
            "sender_set": bool((os.environ.get("KAVENEGAR_SENDER") or "").strip()),
            "otp_template_set": bool((os.environ.get("KAVENEGAR_OTP_TEMPLATE") or "").strip()),
            "event_templates_set": {ev: bool((os.environ.get(var) or "").strip())
                                    for ev, var in __import__("app.providers.kavenegar", fromlist=["x"]).EVENT_TEMPLATE_ENV.items()},
        },
    }


__all__ = ["DeliveryError", "OutMessage", "Provider", "Result", "provider_for", "status"]
