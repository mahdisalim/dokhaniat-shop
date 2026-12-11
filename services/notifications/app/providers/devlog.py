"""Fallback adapter: writes the message to the container log instead of sending it."""
from __future__ import annotations

import logging

from app.providers.base import OutMessage, Provider, Result

log = logging.getLogger("marketplace.notifications.devlog")


class DevLogProvider(Provider):
    name = "devlog"

    def __init__(self, channel: str = ""):
        self.channel = channel

    def send(self, msg: OutMessage) -> Result:
        text = msg.text or ""
        sensitive_code = msg.sensitive_code or msg.otp_code
        if sensitive_code:
            text = text.replace(sensitive_code, "••••••")
        if msg.channel == "email":
            print(f"[MAIL:DevLog] to={msg.to} subject={msg.subject} body={text}", flush=True)
        else:
            print(f"[SMS:DevLog] to={msg.to} msg={text}", flush=True)
        return Result(ok=True, provider=self.name, ref="devlog")
