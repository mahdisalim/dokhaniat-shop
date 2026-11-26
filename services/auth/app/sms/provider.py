"""Pluggable SMS providers. Default: DevLog. Stubs: Kavenegar, SMS.ir via SMS_PROVIDER env."""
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


class KavenegarStub(SmsProvider):
    def send(self, phone: str, message: str) -> dict:
        api_key = os.environ.get("KAVENEGAR_API_KEY", "")
        if not api_key:
            log.warning("Kavenegar stub: KAVENEGAR_API_KEY unset; falling back to DevLog")
            return DevLogProvider().send(phone, message)
        # Real HTTP call intentionally not implemented yet
        log.info("Kavenegar stub would send to %s (key present)", phone)
        return {"ok": True, "provider": "kavenegar_stub", "phone": phone}


class SmsIrStub(SmsProvider):
    def send(self, phone: str, message: str) -> dict:
        api_key = os.environ.get("SMSIR_API_KEY", "")
        if not api_key:
            log.warning("SMS.ir stub: SMSIR_API_KEY unset; falling back to DevLog")
            return DevLogProvider().send(phone, message)
        log.info("SMS.ir stub would send to %s (key present)", phone)
        return {"ok": True, "provider": "smsir_stub", "phone": phone}


class OffProvider(SmsProvider):
    def send(self, phone: str, message: str) -> dict:
        log.warning("SMS_PROVIDER=off; not sending SMS")
        return {"ok": False, "provider": "off"}


def get_sms_provider() -> SmsProvider:
    name = (os.environ.get("SMS_PROVIDER") or "devlog").strip().lower()
    if name in ("off", "disabled", "none"):
        return OffProvider()
    if name in ("kavenegar", "kaveh"):
        return KavenegarStub()
    if name in ("smsir", "sms.ir", "sms_ir"):
        return SmsIrStub()
    return DevLogProvider()
