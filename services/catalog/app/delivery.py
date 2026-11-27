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

Phase 2b.1 (§13.11): vendor_direct carries 1–4 store-level shipping methods (e.g. پیک، پست پیشتاز،
تیپاکس). Each method has ONE pricing rule — a flat fee per sub-order, or weight bands on the whole
package (sum of weight_grams × qty) — plus free_over_toman, ETA and coverage (vendor's city only or
nationwide). Legacy single-rate terms (rate_toman / free_over_toman / ETA) read as one default method.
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


# ---------------------------------------------------------------- shipping methods (Phase 2b.1)
PRICING = ("flat", "weight")
COVERAGE = ("vendor_city", "nationwide")
MAX_METHODS = 4
MAX_BANDS = 10
LEGACY_METHOD_ID = "default"


def legacy_method(vd: dict) -> dict | None:
    """Phase 2b single-rate terms -> one flat method (so nothing is lost)."""
    if not isinstance(vd, dict) or vd.get("rate_toman") is None:
        return None
    return norm_method({"id": LEGACY_METHOD_ID, "name_fa": "ارسال توسط فروشنده", "pricing": "flat",
                        "flat_toman": vd["rate_toman"], "free_over_toman": vd.get("free_over_toman"),
                        "eta_days_min": vd.get("eta_days_min"), "eta_days_max": vd.get("eta_days_max"),
                        "coverage": "nationwide"})


def _norm_bands(raw: Any) -> list[dict] | None:
    """Ascending, contiguous (each band covers (previous max, max]], last band open-ended. None = invalid."""
    if not isinstance(raw, list) or not raw or len(raw) > MAX_BANDS:
        return None
    out, prev = [], 0
    for i, b in enumerate(raw):
        if not isinstance(b, dict):
            return None
        last = i == len(raw) - 1
        mx = b.get("max_grams")
        try:
            fee = int(b.get("fee_toman"))
            mx = None if mx in (None, "") else int(mx)
        except (TypeError, ValueError):
            return None
        if fee < 0 or (last and mx is not None) or (not last and (mx is None or mx <= prev)):
            return None
        out.append({"max_grams": mx, "fee_toman": fee})
        prev = mx or prev
    return out


def norm_method(m: Any) -> dict | None:
    """Lenient normaliser for the catalog snapshot (the vendor service validates with user messages)."""
    if not isinstance(m, dict):
        return None
    name = _txt(m.get("name_fa"), 40)
    mid = re.sub(r"[^a-z0-9_-]", "", str(m.get("id") or "").lower())[:32]
    pricing = m.get("pricing") if m.get("pricing") in PRICING else None
    if not name or not mid or not pricing:
        return None
    try:
        d = {"id": mid, "name_fa": name, "pricing": pricing,
             "flat_toman": _int(m.get("flat_toman"), 0, 1_000_000_000),
             "bands": [],
             "free_over_toman": _int(m.get("free_over_toman"), 0, 100_000_000_000),
             "eta_days_min": _int(m.get("eta_days_min"), 0, 90), "eta_days_max": _int(m.get("eta_days_max"), 0, 90),
             "coverage": m.get("coverage") if m.get("coverage") in COVERAGE else "nationwide"}
    except HTTPException:
        return None
    if pricing == "flat" and d["flat_toman"] is None:
        return None
    if pricing == "weight":
        bands = _norm_bands(m.get("bands"))
        if bands is None:
            return None
        d["bands"], d["flat_toman"] = bands, None
    return d


def methods_of(vd: dict | None) -> list[dict]:
    vd = vd if isinstance(vd, dict) else {}
    out, seen = [], set()
    for raw in vd.get("methods") or []:
        m = norm_method(raw)
        if m and m["id"] not in seen:
            seen.add(m["id"])
            out.append(m)
    if not out:
        lm = legacy_method(vd)
        if lm:
            out.append(lm)
    return out[:MAX_METHODS]


def method_fee(m: dict, subtotal: int, weight_g: int | None) -> tuple[int | None, str]:
    """(fee, reason_fa). fee None = method not usable for this basket."""
    if m["pricing"] == "weight":
        if weight_g is None:
            return None, "وزن برخی کالاهای این فروشنده ثبت نشده است؛ این روش ارسال برای این سفارش در دسترس نیست"
        fee = next((b["fee_toman"] for b in m["bands"] if b["max_grams"] is None or weight_g <= b["max_grams"]), None)
        if fee is None:
            return None, "وزن بسته بیشتر از سقف این روش ارسال است"
    else:
        fee = int(m["flat_toman"] or 0)
    if m.get("free_over_toman") is not None and subtotal >= int(m["free_over_toman"]):
        fee = 0
    return int(fee), ""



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
            "origin_city": _txt(vd.get("origin_city"), 128),
            "coverage_cities": [_txt(c, 128) for c in (vd.get("coverage_cities") or []) if _txt(c, 128)][:300],
        }
        legacy = {k: vd.get(k) for k in ("rate_toman", "free_over_toman", "eta_days_min", "eta_days_max")}
        if legacy["rate_toman"] is not None:
            legacy["rate_toman"] = _int(legacy["rate_toman"], 0, 1_000_000_000)
        lmin, lmax = _int(legacy["eta_days_min"], 0, 90), _int(legacy["eta_days_max"], 0, 90)
        if lmin is not None and lmax is not None and lmax < lmin:
            raise HTTPException(422, detail={"message_fa": "حداکثر زمان تحویل نباید از حداقل کمتر باشد", "code": "bad_eta"})
        d["methods"] = methods_of({"methods": vd.get("methods") or [], **legacy})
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
            d["methods"] = methods_of(d)
            for k in ("rate_toman", "free_over_toman", "eta_days_min", "eta_days_max"):
                d.pop(k, None)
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


def _base_option(mode: str) -> dict[str, Any]:
    return {"mode": mode, "key": mode, "label_fa": MODE_FA.get(mode, mode), "available": True, "reason_fa": "",
            "fee_toman": None, "eta_days_min": None, "eta_days_max": None, "handling_days": None,
            "description_fa": "", "terms_fa": "", "pickup": None, "platform": mode in PLATFORM_MODES}


def vendor_city(v, snap: dict) -> str:
    c = (snap.get("vendor_direct") or {}).get("origin_city") or ""
    if not c:
        try:
            c = str(json.loads(v.contact_json or "{}").get("city") or "")
        except (TypeError, ValueError):
            c = ""
    return c


def quote_options(v, mode: str, subtotal: int, city: str, weight_g: int | None = None) -> list[dict]:
    """vendor_direct -> one option per shipping method (key ``vendor_direct:<id>``); others -> one option."""
    if mode != "vendor_direct":
        return [quote_option(v, mode, subtotal, city)]
    snap = read_delivery(getattr(v, "delivery_json", "{}"))
    d = snap.get("vendor_direct") or {}
    methods = methods_of(d)
    if not methods:
        o = _base_option(mode)
        o.update(available=False, reason_fa="فروشنده هنوز روش ارسال ثبت نکرده است")
        return [o]
    cities = _cities_of(v, snap)
    origin = vendor_city(v, snap)
    out = []
    for m in methods:
        o = _base_option(mode)
        o.update(key=f"vendor_direct:{m['id']}", method_id=m["id"], method_name_fa=m["name_fa"], label_fa=m["name_fa"],
                 pricing=m["pricing"], eta_days_min=m.get("eta_days_min"), eta_days_max=m.get("eta_days_max"),
                 handling_days=d.get("handling_days"), description_fa=d.get("description_fa") or "",
                 terms_fa=d.get("terms_fa") or "", free_over_toman=m.get("free_over_toman"),
                 coverage=m["coverage"], origin_city=origin, weight_grams=weight_g)
        if m["pricing"] == "weight":
            o["bands"] = m["bands"]
        if city and cities and _city(city) not in cities:
            o.update(available=False, reason_fa="فروشنده به این شهر ارسال نمی‌کند")
        elif m["coverage"] == "vendor_city" and city and (not origin or _city(city) != _city(origin)):
            o.update(available=False, reason_fa=f"این روش فقط داخل شهر {origin or 'فروشنده'} ارسال می‌شود")
        else:
            fee, why = method_fee(m, subtotal, weight_g)
            if fee is None:
                o.update(available=False, reason_fa=why)
            else:
                o["fee_toman"] = fee
        out.append(o)
    return out


def quote_option(v, mode: str, subtotal: int, city: str) -> dict:
    snap = read_delivery(getattr(v, "delivery_json", "{}"))
    opt = _base_option(mode)
    if mode == "vendor_direct":
        return quote_options(v, mode, subtotal, city)[0]
    if mode == "in_person_pickup":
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
