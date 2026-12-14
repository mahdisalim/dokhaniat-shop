"""Resolve a shop user's verified email/phone from the auth service (internal route)."""
from __future__ import annotations

import httpx

from app.config import settings
from app.internal_auth import internal_headers


class LookupError_(Exception):
    """Auth unreachable or returned an error: retry later."""


def user_contact(user_id: int, realm: str = "customer") -> dict | None:
    """Return {"email", "phone", "full_name"} (only verified identifiers) or None if no such user."""
    auth_urls = {
        "customer": settings.customer_auth_service_url or settings.auth_service_url,
        "creator": settings.creator_auth_service_url,
        "seller": settings.seller_auth_service_url,
        "admin": settings.admin_auth_service_url,
    }
    base = auth_urls.get(realm)
    if not base:
        raise LookupError_(f"unknown or unconfigured identity realm: {realm}")
    url = f"{base.rstrip('/')}/internal/users/{int(user_id)}/contact"
    try:
        with httpx.Client(timeout=5.0, headers=internal_headers()) as c:
            r = c.get(url)
    except httpx.HTTPError as e:
        raise LookupError_(f"auth unreachable: {type(e).__name__}") from None
    if r.status_code == 404:
        return None
    if r.status_code != 200:
        raise LookupError_(f"auth contact lookup HTTP {r.status_code}")
    d = r.json() or {}
    return {
        "email": (d.get("email") or "") if d.get("email_verified") else "",
        "phone": (d.get("phone") or "") if d.get("phone_verified") else "",
        "full_name": d.get("full_name") or "",
        "is_active": bool(d.get("is_active", True)),
    }
