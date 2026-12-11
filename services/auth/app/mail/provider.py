"""Pluggable mail providers. DevLog is available only when explicitly selected."""
from __future__ import annotations
import os
import re
import logging
import smtplib
from abc import ABC, abstractmethod
from email.message import EmailMessage

log = logging.getLogger("marketplace.mail")


class MailProvider(ABC):
    @abstractmethod
    def send(self, to_email: str, subject: str, body: str) -> dict:
        ...


class DevLogProvider(MailProvider):
    def send(self, to_email: str, subject: str, body: str) -> dict:
        safe = re.sub(r"\d{4,8}", "••••••", body or "")  # never put one-time codes in logs
        log.info("MAIL DevLog → %s :: %s :: %s", to_email, subject, safe)
        print(f"[MAIL:DevLog] to={to_email} subject={subject} body={safe}", flush=True)
        return {"ok": True, "provider": "devlog", "to": to_email}


class SmtpProvider(MailProvider):
    def send(self, to_email: str, subject: str, body: str) -> dict:
        host = os.environ.get("SMTP_HOST", "").strip()
        if not host:
            log.warning("SMTP delivery unavailable: SMTP_HOST is unset")
            return {"ok": False, "provider": "smtp"}
        try:
            port = int(os.environ.get("SMTP_PORT") or "587")
        except ValueError:
            log.warning("SMTP delivery unavailable: invalid SMTP_PORT")
            return {"ok": False, "provider": "smtp"}
        user = os.environ.get("SMTP_USER", "")
        password = os.environ.get("SMTP_PASSWORD", "")
        from_addr = os.environ.get("SMTP_FROM") or user or "noreply@example.com"
        starttls = os.environ.get("SMTP_STARTTLS", "1").lower() in ("1", "true", "yes")
        msg = EmailMessage()
        msg["From"] = from_addr
        msg["To"] = to_email
        msg["Subject"] = subject
        msg.set_content(body)
        try:
            with smtplib.SMTP(host, port, timeout=20) as smtp:
                if starttls:
                    smtp.starttls()
                if user:
                    smtp.login(user, password)
                smtp.send_message(msg)
        except (smtplib.SMTPException, OSError) as exc:
            # SMTP exceptions may include server details or credentials; log only the class.
            log.warning("SMTP delivery failed (%s)", type(exc).__name__)
            return {"ok": False, "provider": "smtp"}
        log.info("SMTP sent to %s", to_email)
        return {"ok": True, "provider": "smtp", "to": to_email}


class DisabledProvider(MailProvider):
    def send(self, to_email: str, subject: str, body: str) -> dict:
        log.warning("MAIL_PROVIDER=off; not sending to %s", to_email)
        return {"ok": False, "provider": "off", "to": to_email}


def get_mail_provider() -> MailProvider:
    name = (os.environ.get("MAIL_PROVIDER") or "auto").strip().lower()
    if name == "devlog":
        return DevLogProvider()
    if name in ("smtp", "email"):
        return SmtpProvider()
    if name == "auto":
        return SmtpProvider()
    if name in ("off", "disabled", "none"):
        return DisabledProvider()
    return DisabledProvider()
