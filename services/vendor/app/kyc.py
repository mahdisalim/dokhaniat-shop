"""Onboarding / KYC helpers: validation of Iranian identifiers, at-rest encryption, masking.

National IDs and IBANs are encrypted with a key derived from VENDOR_DATA_KEY (Fernet: AES-128-CBC +
HMAC-SHA256). This is vendor-data encryption only; it has nothing to do with auth / JWT signing.
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
from datetime import date

from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException

from app.config import DEFAULT_LICENSE_TYPES, settings

_FA_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
MOBILE = re.compile(r"^09\d{9}$")
LANDLINE = re.compile(r"^0\d{10}$")
POSTAL = re.compile(r"^\d{10}$")


def digits(s: str | None) -> str:
    """Persian/Arabic digits -> ASCII, drop spaces and dashes."""
    return re.sub(r"[\s\-]", "", (s or "").translate(_FA_DIGITS))


def valid_national_id(code: str) -> bool:
    """Iranian national code (کد ملی): 10 digits with a mod-11 check digit."""
    if not re.fullmatch(r"\d{10}", code or "") or len(set(code)) == 1:
        return False
    check = int(code[9])
    r = sum(int(code[i]) * (10 - i) for i in range(9)) % 11
    return check == r if r < 2 else check == 11 - r


def valid_company_id(code: str) -> bool:
    """National ID of a legal entity (شناسه ملی): 11 digits."""
    return bool(re.fullmatch(r"\d{11}", code or ""))


def normalize_iban(raw: str | None) -> str:
    s = digits(raw).upper()
    if s and not s.startswith("IR"):
        s = "IR" + s
    return s


def valid_iban(iban: str) -> bool:
    """IR + 24 digits with the ISO 13616 mod-97 check."""
    if not re.fullmatch(r"IR\d{24}", iban or ""):
        return False
    moved = iban[4:] + iban[:4]
    num = "".join(str(int(c, 36)) for c in moved)
    return int(num) % 97 == 1


def _fernet() -> Fernet:
    secret = (settings.vendor_data_key or "").strip()
    if len(secret) < 16:
        raise HTTPException(503, detail={"message_fa": "ذخیرهٔ اطلاعات هویتی/مالی فعلاً ممکن نیست؛ با پشتیبانی تماس بگیرید",
                                         "code": "vendor_data_key_missing"})
    key = base64.urlsafe_b64encode(hashlib.sha256(b"vendor-kyc-v1:" + secret.encode()).digest())
    return Fernet(key)


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(token: str) -> str:
    if not token:
        return ""
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken:
        return ""


def mask_tail(value_last4: str, total: int) -> str:
    return ("•" * max(0, total - len(value_last4))) + value_last4 if value_last4 else ""


def mask_iban(last4: str) -> str:
    return f"IR•• •••• •••• •••• •••• {last4}" if last4 else ""


def license_types() -> list[dict]:
    try:
        rows = json.loads((settings.license_types_json or "").strip() or DEFAULT_LICENSE_TYPES)
    except ValueError:
        rows = []
    out = []
    for r in rows if isinstance(rows, list) else []:
        if isinstance(r, dict) and re.fullmatch(r"[a-z0-9_]{2,32}", str(r.get("key") or "")):
            out.append({"key": r["key"], "label_fa": str(r.get("label_fa") or r["key"]), "required": bool(r.get("required"))})
    return out


def required_license_types() -> list[str]:
    return [t["key"] for t in license_types() if t["required"]]


def reminder_days() -> list[int]:
    out = []
    for part in (settings.license_reminder_days or "").split(","):
        part = part.strip()
        if part.isdigit():
            out.append(int(part))
    return sorted(set(out), reverse=True)


def today() -> date:
    return date.today()
