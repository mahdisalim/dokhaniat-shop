"""SMTP email (Gmail App Password for now: smtp.gmail.com:587 + STARTTLS).

Env: SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_STARTTLS (1), SMTP_SSL (0),
MAIL_FROM (defaults to SMTP_USER), MAIL_FROM_NAME, MAIL_REPLY_TO.
Secrets are read at send time and never logged.
"""
from __future__ import annotations

import os
import smtplib
import ssl
from email.headerregistry import Address
from email.message import EmailMessage
import re
from email.utils import formataddr, formatdate, make_msgid

from app.providers.base import DeliveryError, OutMessage, Provider, Result


def _env(name: str, default: str = "") -> str:
    return (os.environ.get(name) or default).strip()


def smtp_configured() -> bool:
    return bool(_env("SMTP_HOST") and _env("SMTP_USER") and _env("SMTP_PASSWORD"))


def _truthy(v: str) -> bool:
    return v.lower() in ("1", "true", "yes", "on")


class SmtpProvider(Provider):
    name = "smtp"

    def send(self, msg: OutMessage) -> Result:
        from app.outbox import is_public_email
        if not is_public_email(msg.to):
            # e.g. admin@isense.lan — never hand it to Gmail (it would bounce with NXDOMAIN)
            raise DeliveryError("invalid recipient: non-public email domain", permanent=True)
        host = _env("SMTP_HOST")
        port = int(_env("SMTP_PORT", "587") or 587)
        user = _env("SMTP_USER")
        password = os.environ.get("SMTP_PASSWORD") or ""
        from_addr = _env("MAIL_FROM") or user
        from_name = _env("MAIL_FROM_NAME", "آی‌سنس")
        reply_to = _env("MAIL_REPLY_TO", "support.isense@gmail.com")
        use_ssl = _truthy(_env("SMTP_SSL", "0"))
        starttls = _truthy(_env("SMTP_STARTTLS", "1"))

        em = EmailMessage()
        em["From"] = formataddr((from_name, from_addr)) if from_name else from_addr
        em["To"] = msg.to
        em["Subject"] = msg.subject or from_name
        domain = from_addr.split("@")[-1] if "@" in from_addr else None
        em["Date"] = formatdate(localtime=False, usegmt=True)
        em["Message-ID"] = make_msgid(domain=domain)
        if reply_to:
            em["Reply-To"] = reply_to
        em["Content-Language"] = "fa"
        em["Auto-Submitted"] = "auto-generated"
        text = (msg.text or "").strip()
        if not text and msg.html:  # always ship a real text/plain part
            text = re.sub(r"\s+\n", "\n", re.sub(r"<[^>]+>", " ", re.sub(r"<br\s*/?>|</p>", "\n", msg.html))).strip()
        em.set_content(text or (msg.subject or from_name), charset="utf-8")
        if msg.html:
            em.add_alternative(msg.html, subtype="html", charset="utf-8")

        ctx = ssl.create_default_context()
        try:
            if use_ssl:
                server = smtplib.SMTP_SSL(host, port, timeout=20, context=ctx)
            else:
                server = smtplib.SMTP(host, port, timeout=20)
            with server as smtp:
                smtp.ehlo()
                if starttls and not use_ssl:
                    smtp.starttls(context=ctx)
                    smtp.ehlo()
                if user:
                    smtp.login(user, password)
                refused = smtp.send_message(em)
        except smtplib.SMTPAuthenticationError as e:
            raise DeliveryError(f"SMTP auth failed ({e.smtp_code})", permanent=False) from None
        except smtplib.SMTPRecipientsRefused:
            raise DeliveryError("recipient refused by SMTP server", permanent=True) from None
        except (smtplib.SMTPException, OSError) as e:
            raise DeliveryError(f"SMTP error: {type(e).__name__}: {str(e)[:200]}") from None
        if refused:
            raise DeliveryError("recipient refused by SMTP server", permanent=True)
        return Result(ok=True, provider=self.name, ref=str(em["Message-ID"])[:128])
