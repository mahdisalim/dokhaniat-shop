"""Pluggable SMS providers. DevLog is available only when explicitly selected."""
from __future__ import annotations
import os
import logging
from abc import ABC, abstractmethod

log = logging.getLogger("marketplace.sms")


class SmsProvider(ABC):
    @abstractmethod
    def send(self, phone: str, message: str) -> dict:
        ...


class DevLogProvider(SmsProvider):
    def send(self, phone: str, message: str) -> dict:
        import re
        safe = re.sub(r"\d{4,8}", "••••••", message or "")  # never put one-time codes in logs
        log.info("SMS DevLog → %s :: %s", phone, safe)
        print(f"[SMS:DevLog] to={phone} msg={safe}", flush=True)
        return {"ok": True, "provider": "devlog", "phone": phone}


class UnavailableProvider(SmsProvider):
    def __init__(self, provider: str):
        self.provider = provider

    def send(self, phone: str, message: str) -> dict:
        log.warning("SMS delivery unavailable for provider %s", self.provider)
        return {"ok": False, "provider": self.provider}


class OffProvider(SmsProvider):
    def send(self, phone: str, message: str) -> dict:
        log.warning("SMS_PROVIDER=off; not sending SMS")
        return {"ok": False, "provider": "off"}


def get_sms_provider() -> SmsProvider:
    name = (os.environ.get("SMS_PROVIDER") or "auto").strip().lower()
    if name == "devlog":
        return DevLogProvider()
    if name in ("off", "disabled", "none"):
        return OffProvider()
    if name in ("kavenegar", "kaveh", "auto"):
        return UnavailableProvider("kavenegar")
    if name in ("smsir", "sms.ir", "sms_ir"):
        return UnavailableProvider("smsir")
    return UnavailableProvider("unknown")
