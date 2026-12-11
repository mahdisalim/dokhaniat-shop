"""Phase 2b checkout: one card per seller, delivery mode per seller, fees per sub-order (vendor_direct)
or one platform parcel fee per order (platform modes). Phase 2b.1: vendor_direct comes back as one
option per vendor shipping method; the customer's pick is sent as ``vendor_direct:<method id>``. Used by POST /checkout and by
POST /checkout/delivery-options so the page shows exactly what the order will charge.
"""
from __future__ import annotations

from typing import Any

import httpx
from fastapi import HTTPException

from app.config import settings
from app.fulfilment import MODE_FA, MODES, PLATFORM_MODES, VENDOR_MODES, norm_mode
from app.internal_auth import internal_headers


def reject_disabled_pickup(wanted: dict | None) -> None:
    """Reject explicit seller-pickup choices while W0 is disabled."""
    if settings.vendor_pickup_enabled:
        return
    if any(norm_mode(mode) == "in_person_pickup" for mode in (wanted or {}).values()):
        raise HTTPException(422, detail={
            "code": "vendor_pickup_disabled",
            "message_fa": "تحویل حضوری فروشنده برای سفارش جدید غیرفعال است.",
        })


def fetch_quote(city: str, groups: list[dict]) -> dict[int, list[dict]]:
    """Catalog: vendor-rate options per seller (POST /internal/shipping/quote)."""
    with httpx.Client(timeout=10.0, headers=internal_headers()) as client:
        r = client.post(f"{settings.catalog_service_url}/internal/shipping/quote", json={"city": city, "groups": groups})
    if r.status_code != 200:
        raise HTTPException(502, "خطا در محاسبهٔ هزینهٔ ارسال")
    data = r.json() or {}
    if "groups" not in data:
        raise HTTPException(502, "خطا در محاسبهٔ هزینهٔ ارسال")
    return {int(g["vendor_id"]): list(g.get("options") or []) for g in data["groups"]}


def _platform_option(mode: str) -> dict:
    eta_min, eta_max = settings.platform_eta_days_min, settings.platform_eta_days_max
    if mode == "platform_fulfilment" and eta_min is not None:
        extra = -(-(settings.sla_handover_hours + settings.hub_processing_hours) // 24)  # ceil days
        eta_min, eta_max = eta_min + extra, (eta_max + extra) if eta_max is not None else None
    return {"mode": mode, "label_fa": MODE_FA[mode], "available": True, "reason_fa": "", "fee_toman": None,
            "eta_days_min": eta_min, "eta_days_max": eta_max, "handling_days": None, "description_fa": "",
            "terms_fa": "", "pickup": None, "platform": True}


def plan(groups: dict[int, dict], city: str, wanted: dict[int, str]) -> dict[str, Any]:
    """groups: {vendor_id: {"name": str, "modes": [..], "subtotal": int, "items": [...]}}.
    Returns chosen mode, vendor fee and snapshot per vendor, plus whether a platform parcel is needed."""
    need_quote = []
    for vid, g in groups.items():
        g["modes"] = [m for m in dict.fromkeys(norm_mode(m, vid) for m in g["modes"]) if m in MODES]
        if not g["modes"]:
            g["modes"] = ["platform_warehouse" if vid == settings.platform_vendor_id else "vendor_direct"]
        if not settings.vendor_pickup_enabled:
            g["modes"] = [m for m in g["modes"] if m != "in_person_pickup"]
        vm = [m for m in g["modes"] if m in VENDOR_MODES]
        if vm:
            need_quote.append({"vendor_id": vid, "subtotal_toman": int(g["subtotal"]), "modes": vm,
                               "items": [{"product_id": int(i["product_id"]), "offer_id": i.get("offer_id"), "qty": max(1, int(i.get("qty") or 1)),
                                          **({"channel": "wholesale"} if i.get("channel") == "wholesale" else {})}
                                         for i in (g.get("items") or []) if i.get("product_id") is not None]})
    quoted = fetch_quote(city, need_quote) if need_quote else {}
    out_groups, chosen, fees, snaps = [], {}, {}, {}
    platform_vendors = []
    for vid, g in groups.items():
        q: dict[str, list[dict]] = {}
        for o in quoted.get(vid, []):
            q.setdefault(o.get("mode"), []).append(o)
        options = []
        for m in g["modes"]:
            if m in PLATFORM_MODES:
                options.append(_platform_option(m))
            elif m in q:
                options.extend(q[m])  # vendor_direct: one option per vendor shipping method (Phase 2b.1)
            else:
                options.append({"mode": m, "label_fa": MODE_FA[m], "available": False,
                                "reason_fa": "این روش برای این فروشنده در دسترس نیست", "fee_toman": None, "platform": False})
        for o in options:
            o.setdefault("key", o["mode"])
        avail = [o for o in options if o.get("available")]
        raw = (wanted.get(vid) or "").strip()
        want_key = (raw if ":" in raw else norm_mode(raw, vid)) if raw else ""
        pick = (next((o for o in avail if o["key"] == want_key), None)
                or next((o for o in avail if ":" not in raw and o["mode"] == want_key), None)  # old clients send the mode only
                or min(avail, key=lambda option: option.get("fee_toman") or 0, default=None))
        out_groups.append({"vendor_id": vid, "vendor_name_fa": g.get("name") or "", "items": g.get("items") or [],
                           "subtotal_toman": int(g["subtotal"]), "options": options,
                           "weight_grams": next((o.get("weight_grams") for o in options if o.get("weight_grams") is not None), None),
                           "chosen": pick["key"] if pick else None, "chosen_mode": pick["mode"] if pick else None})
        if pick is None:
            continue
        chosen[vid] = pick["mode"]
        fees[vid] = int(pick.get("fee_toman") or 0) if not pick.get("platform") else 0
        snaps[vid] = {k: pick.get(k) for k in ("label_fa", "description_fa", "terms_fa", "eta_days_min", "eta_days_max",
                                                "handling_days", "pickup", "fee_toman", "method_id", "method_name_fa",
                                                "pricing", "weight_grams", "free_over_toman", "coverage")
                      if pick.get(k) not in (None, "")}
        if pick.get("platform"):
            platform_vendors.append(g.get("name") or "")
    return {
        "groups": out_groups, "chosen": chosen, "fees": fees, "snapshots": snaps,
        "platform_parcel": bool(platform_vendors), "platform_vendors": platform_vendors,
        "vendor_shipping_toman": sum(fees.values()),
        "unavailable": [g["vendor_name_fa"] or str(g["vendor_id"]) for g in out_groups if g["chosen"] is None],
    }


def require_complete(p: dict) -> None:
    if p["unavailable"]:
        raise HTTPException(409, detail={"code": "delivery_unavailable",
                                         "message_fa": "برای این فروشنده(ها) روش تحویلی در دسترس نیست: " + "، ".join(p["unavailable"])})
