"""Fail-open bridge to optional subscription benefits; never blocks normal checkout on outage."""
from __future__ import annotations

import httpx
from fastapi import HTTPException

from app.config import settings
from app.internal_auth import internal_headers


def _base() -> str:
    return (settings.club_service_url or "").strip().rstrip("/")


def _neutral(unavailable: bool = False) -> dict:
    return {"enabled": False, "member": False, "member_discount_toman": 0,
            "platform_shipping_discount_toman": 0, "points_estimate": 0,
            "point_multiplier_percent": 100, "cashback_percent": 0, "cashback_cap_per_order": 0,
            "cashback_cap_per_month": 0, "reservations": [], "snapshot": {}, "unavailable": unavailable}


def quote(*, user_id: int, channel: str, checkout_token: str, subtotal_toman: int,
          platform_shipping_toman: int, groups: list[dict], items: list[dict]) -> dict:
    base = _base()
    if not base:
        return _neutral()
    try:
        response = httpx.post(f"{base}/internal/club/checkout-quote", headers=internal_headers(), timeout=2.0,
            json={"user_id": int(user_id), "channel": channel, "checkout_token": checkout_token,
                  "subtotal_toman": int(subtotal_toman), "platform_shipping_toman": int(platform_shipping_toman),
                  "groups": groups, "items": items})
        if response.status_code == 409 and (response.json().get("detail") or {}).get("code") == "early_access_not_started":
            raise HTTPException(status_code=409, detail=response.json()["detail"])
        response.raise_for_status()
        out = response.json()
        out.setdefault("unavailable", False)
        return out
    except HTTPException:
        raise
    except Exception:
        return _neutral(unavailable=True)


def reserve(*, checkout_token: str, user_id: int, reservations: list[dict]) -> bool:
    if not reservations:
        return True
    base = _base()
    if not base:
        return False
    try:
        response = httpx.post(f"{base}/internal/club/perk-reservations", headers=internal_headers(), timeout=2.0,
            json={"checkout_token": checkout_token, "user_id": int(user_id), "reservations": reservations})
        response.raise_for_status()
        return bool(response.json().get("reserved"))
    except Exception:
        return False


def bind(*, checkout_token: str, order_id: int, vendor_order_ids: dict[str, int]) -> None:
    base = _base()
    if not base:
        return
    try:
        httpx.post(f"{base}/internal/club/perk-reservations/{checkout_token}/bind", headers=internal_headers(), timeout=2.0,
                   json={"order_id": int(order_id), "vendor_order_ids": vendor_order_ids}).raise_for_status()
    except Exception:
        return


def release(checkout_token: str) -> None:
    base = _base()
    if not base:
        return
    try:
        httpx.delete(f"{base}/internal/club/perk-reservations/{checkout_token}", headers=internal_headers(), timeout=2.0).raise_for_status()
    except Exception:
        return


def resolve_affiliate(visitor_cookie: str | None, user_id: int) -> str | None:
    if not visitor_cookie or not _base():
        return None
    try:
        response = httpx.get(f"{_base()}/internal/club/affiliate/resolve", headers=internal_headers(), timeout=2.0,
            params={"visitor": visitor_cookie, "user_id": int(user_id)})
        response.raise_for_status()
        return response.json().get("affiliate_code")
    except Exception:
        return None
