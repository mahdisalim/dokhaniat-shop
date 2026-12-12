from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


class DeliveryError(Exception):
    """A send failed. permanent=True means retrying will not help (bad address, auth refused)."""

    def __init__(self, message: str, permanent: bool = False):
        super().__init__(message)
        self.permanent = permanent


@dataclass
class OutMessage:
    channel: str
    to: str
    subject: str = ""
    text: str = ""
    html: str = ""
    event: str = ""
    # OTP fast path for SMS (Kavenegar Verify Lookup): the bare code, when present.
    otp_code: str = ""
    # Sensitive event codes (including non-OTP verification/reward codes) for safe DevLog output.
    sensitive_code: str = ""
    meta: dict = field(default_factory=dict)


@dataclass
class Result:
    ok: bool
    provider: str
    ref: str = ""
    skipped: bool = False
    skip_reason: str = ""


class Provider(ABC):
    name = "base"

    @abstractmethod
    def send(self, msg: OutMessage) -> Result:
        ...
