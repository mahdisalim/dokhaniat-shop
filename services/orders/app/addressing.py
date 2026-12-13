"""Normalization helpers for customer saved addresses and immutable order snapshots."""
from __future__ import annotations

import re


_DIGIT_TRANSLATION = str.maketrans(
    "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩",
    "01234567890123456789",
)
_POSTAL_SEPARATORS = re.compile(r"[\s\-‐‑‒–—]+")
_MOBILE_SEPARATORS = re.compile(r"[\s()\-‐‑‒–—]+")


def normalize_digits(value: str | None) -> str:
    return str(value or "").translate(_DIGIT_TRANSLATION)


def normalize_postal(value: str | None) -> str:
    return _POSTAL_SEPARATORS.sub("", normalize_digits(value))


def valid_postal(value: str | None) -> bool:
    return bool(re.fullmatch(r"\d{10}", normalize_postal(value)))


def normalize_mobile(value: str | None) -> str:
    return _MOBILE_SEPARATORS.sub("", normalize_digits(value))


def valid_mobile(value: str | None) -> bool:
    return bool(re.fullmatch(r"09\d{9}", normalize_mobile(value)))


def snapshot_fields(address) -> dict[str, object]:
    """Return a stable structured copy, independent of later address edits/deletion."""
    fields = {
        "address_id": int(address.id),
        "ship_name": (address.full_name or "").strip(),
        "ship_phone": normalize_mobile(address.phone),
        "ship_province": (address.province or "").strip(),
        "ship_city": (address.city or "").strip(),
        "ship_line1": (address.line1 or "").strip(),
        "ship_postal_code": normalize_postal(address.postal_code),
    }
    fields["shipping_address"] = " | ".join((
        str(fields["ship_name"]), str(fields["ship_phone"]), str(fields["ship_city"]),
        str(fields["ship_line1"]), str(fields["ship_postal_code"]),
    ))
    return fields
