"""Phase 2b (docs/architecture.md §13.3): four delivery modes, per-vendor delivery terms snapshot
and the shipping quote used by orders at checkout.

Modes (who moves the goods):
  vendor_direct        the vendor ships itself; the vendor writes description / terms / rate / ETA
  in_person_pickup     the customer collects at the vendor's pickup point (address, hours)
  platform_warehouse   the platform ships from its own warehouse (platform vendor only)
  platform_fulfilment  the platform collects from the vendor into its hub, then ships (opt-in per
                       vendor by the platform: ``vendors.platform_fulfilment_allowed``)
Platform-mode shipping fees are store-wide commerce settings (orders service); vendor rates live in
the vendor's snapshot below. Nothing here invents rates: a vendor_direct option without a rate is
reported as unavailable.
"""
from __future__ import annotations

import json
import re
from typing import Any

from fastapi import HTTPException

MODES = ("vendor_direct", "in_person_pickup", "platform_warehouse", "platform_fulfilment")
PLATFORM_MODES = ("platform_warehouse", "platform_fulfilment")
MODE_FA = {
    "vendor_direct": "ارسال توسط فروشنده",
    "in_person_pickup": "تحویل حضوری",
    "platform_warehouse": "ارسال از انبار فروشگاه",
    "platform_fulfilment": "ارسال یکجا توسط فروشگاه",
}


def norm_mode(m: str, vendor_kind: str | None = None) -> str:
    """Map Phase 0/1 names (still sent by old clients) to the Phase 2b modes."""
    m = (m or "").strip()
    if m == "vendor_shipping":
        return "vendor_direct"
    if m == "platform_shipping":
        return "platform_warehouse" if vendor_kind == "platform" else "platform_fulfilment"
    return m


def read_modes(raw: str | None, vendor_kind: str | None = None) -> list[str]:
    try:
        val = json.loads(raw or "[]")
    except (TypeError, ValueError):
        return []
    if not isinstance(val, list):
        return []
    out: list[str] = []
    for m in val:
        n = norm_mode(str(m), vendor_kind)
        if n in MODES and n not in out:
            out.append(n)
    return out


def clean_modes(modes: list[str] | None, vendor=None) -> list[str]:
    """Validate a mode list for a vendor (None = not yet created, treated as third_party)."""
    kind = getattr(vendor, "kind", None) or "third_party"
    allowed_pf = bool(getattr(vendor, "platform_fulfilment_allowed", False))
    out: list[str] = []
    for raw in modes or []:
        m = norm_mode(raw, kind)
        if m not in MODES:
            raise HTTPException(422, detail={"message_fa": f"روش تحویل نامعتبر: {raw}", "code": "bad_fulfillment_mode"})
        if m == "platform_warehouse" and kind != "platform":
            raise HTTPException(422, detail={"message_fa": "ارسال از انبار فروشگاه فقط برای کالاهای خود فروشگاه است", "code": "platform_warehouse_only"})
        if m == "platform_fulfilment" and kind != "platform" and not allowed_pf:
            raise HTTPException(422, detail={"message_fa": "ارسال یکجا توسط فروشگاه برای این فروشنده فعال نشده است", "code": "platform_fulfilment_not_allowed"})
        if m not in out:
            out.append(m)
    return out


# ---------------------------------------------------------------- delivery terms snapshot
_MAX = 2000


def _int(v: Any, lo: int = 0, hi: int = 10**11) -> int | None:
    if v is None or v == "":
        return None
    try:
        n = int(v)
    except (TypeError, ValueError):
        raise HTTPException(422, detail={"message_fa": "مقدار عددی نامعتبر است", "code": "bad_number"})
    if n < lo or n > hi:
        raise HTTPException(422, detail={"message_fa": "مقدار عددی خارج از محدوده است", "code": "bad_number"})
    return n


def _txt(v: Any, n: int = _MAX) -> str:
    return str(v or "").strip()[:n]


def clean_delivery(data: dict | None) -> dict:
    """Normalise the vendor-service snapshot: {"vendor_direct": {...}, "in_person_pickup": {...}}."""
    data = data if isinstance(data, dict) else {}
    out: dict[str, dict] = {}
    vd = data.get("vendor_direct")
    if isinstance(vd, dict):
        d = {
            "description_fa": _txt(vd.get("description_fa")),
            "terms_fa": _txt(vd.get("terms_fa")),
            "handling_days": _int(vd.get("handling_days"), 0, 60),
            "rate_toman": _int(vd.get("rate_toman"), 0, 1_000_000_000),
            "free_over_toman": _int(vd.get("free_over_toman"), 0, 100_000_000_000),
            "eta_days_min": _int(vd.get("eta_days_min"), 0, 90),
            "eta_days_max": _int(vd.get("eta_days_max"), 0, 90),
            "coverage_cities": [_txt(c, 128) for c in (vd.get("coverage_cities") or []) if _txt(c, 128)][:300],
        }
        if d["eta_days_min"] is not None and d["eta_days_max"] is not None and d["eta_days_max"] < d["eta_days_min"]:
            raise HTTPException(422, detail={"message_fa": "حداکثر زمان تحویل نباید از حداقل کمتر باشد", "code": "bad_eta"})
        out["vendor_direct"] = d
    pk = data.get("in_person_pickup")
    if isinstance(pk, dict):
        url = _txt(pk.get("map_url"), 500)
        if url and not re.match(r"^https://", url):
            raise HTTPException(422, detail={"message_fa": "پیوند نقشه باید با https:// شروع شود", "code": "bad_map_url"})
        out["in_person_pickup"] = {
            "address": _txt(pk.get("address")), "hours_fa": _txt(pk.get("hours_fa"), 300), "map_url": url,
            "handling_days": _int(pk.get("handling_days"), 0, 60),
            "description_fa": _txt(pk.get("description_fa")),
        }
    pf = data.get("platform_fulfilment")
    if isinstance(pf, dict):
        out["platform_fulfilment"] = {"handover_note_fa": _txt(pf.get("handover_note_fa"), 500)}
    return out


def read_delivery(raw: str | None) -> dict:
    try:
        d = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def public_delivery(v) -> dict:
    """What the storefront may show per enabled mode (no internal fields)."""
    modes = read_modes(v.fulfillment_modes_json, v.kind)
    snap = read_delivery(getattr(v, "delivery_json", "{}"))
    out: dict[str, dict] = {}
    for m in modes:
        d = dict(snap.get(m) or {})
        if m == "vendor_direct":
            d.pop("coverage_cities", None)
        d["label_fa"] = MODE_FA[m]
        out[m] = d
    return out


# ---------------------------------------------------------------- quote
_FA = str.maketrans({"ي": "ی", "ك": "ک", "\u200c": " "})


def _city(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").translate(_FA)).strip()


def _cities_of(v, snap: dict) -> list[str]:
    cities = (snap.get("vendor_direct") or {}).get("coverage_cities") or []
    return [_city(c) for c in cities if _city(c)]


def quote_option(v, mode: str, subtotal: int, city: str) -> dict:
    snap = read_delivery(getattr(v, "delivery_json", "{}"))
    opt: dict[str, Any] = {"mode": mode, "label_fa": MODE_FA.get(mode, mode), "available": True, "reason_fa": "",
                           "fee_toman": None, "eta_days_min": None, "eta_days_max": None, "handling_days": None,
                           "description_fa": "", "terms_fa": "", "pickup": None,
                           "platform": mode in PLATFORM_MODES}
    if mode == "vendor_direct":
        d = snap.get("vendor_direct") or {}
        opt.update({k: d.get(k) for k in ("eta_days_min", "eta_days_max", "handling_days")})
        opt["description_fa"], opt["terms_fa"] = d.get("description_fa") or "", d.get("terms_fa") or ""
        cities = _cities_of(v, snap)
        if d.get("rate_toman") is None:
            opt.update(available=False, reason_fa="فروشنده هنوز هزینهٔ ارسال را ثبت نکرده است")
        elif city and cities and _city(city) not in cities:
            opt.update(available=False, reason_fa="فروشنده به این شهر ارسال نمی‌کند")
        else:
            fee = int(d["rate_toman"])
            if d.get("free_over_toman") is not None and subtotal >= int(d["free_over_toman"]):
                fee = 0
            opt["fee_toman"] = fee
            opt["free_over_toman"] = d.get("free_over_toman")
    elif mode == "in_person_pickup":
        d = snap.get("in_person_pickup") or {}
        try:
            contact = json.loads(v.contact_json or "{}")
        except ValueError:
            contact = {}
        addr = d.get("address") or str(contact.get("pickup_address") or "")
        if not addr:
            opt.update(available=False, reason_fa="نشانی محل تحویل ثبت نشده است")
        opt["fee_toman"] = 0
        opt["handling_days"] = d.get("handling_days")
        opt["description_fa"] = d.get("description_fa") or ""
        opt["pickup"] = {"address": addr, "hours_fa": d.get("hours_fa") or "", "map_url": d.get("map_url") or "",
                         "city": str(contact.get("city") or "")}
    return opt
