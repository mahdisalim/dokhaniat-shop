"""Phase 2b (vendor side): delivery terms per mode, platform-fulfilment opt-in, fulfilment notices and
the returns inbox (projection of the orders service; decisions go back through its internal API)."""
from __future__ import annotations

import json
import logging
import re
import secrets

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import core
from app.config import settings
from app.db import get_db
from app.models import DELIVERY_MODES, LEGACY_MODES, SubOrder, VendorProfile, VendorReturn
from app.security import get_auth_payload

log = logging.getLogger("vendor.delivery")
router = APIRouter()

MODE_INFO = {
    "vendor_direct": {"label_fa": "ارسال توسط خودم", "hint_fa": "خودتان (پیک یا پست) ارسال می‌کنید؛ توضیحات، شرایط، هزینه و زمان تحویل را خودتان می‌نویسید. تا تحویل به مشتری مسئولیت کالا با شماست."},
    "in_person_pickup": {"label_fa": "تحویل حضوری", "hint_fa": "مشتری کالا را از محل شما تحویل می‌گیرد. هنگام تحویل، بررسی کالا توسط مشتری و هر ایراد ظاهری ثبت می‌شود."},
    "platform_fulfilment": {"label_fa": "ارسال یکجا توسط فروشگاه", "hint_fa": "کالا را آماده و بسته‌بندی می‌کنید؛ مأمور فروشگاه آن را از شما تحویل می‌گیرد و همراه بقیهٔ سفارش مشتری ارسال می‌کند. تا تحویل به مأمور، مسئولیت کالا و اصالت آن با شماست."},
}


def _terms(p: VendorProfile) -> dict:
    try:
        d = json.loads(p.delivery_terms_json or "{}")
    except ValueError:
        d = {}
    return d if isinstance(d, dict) else {}


def _modes(p: VendorProfile) -> list[str]:
    from app.main import _modes as m
    return m(p.delivery_modes_json)


def _cities(p: VendorProfile) -> list[str]:
    try:
        v = json.loads(p.coverage_cities_json or "[]")
    except ValueError:
        v = []
    return [str(c) for c in v if str(c).strip()][:200]


# ---------------------------------------------------------------- shipping methods (Phase 2b.1)
PRICING = ("flat", "weight")
COVERAGE = ("vendor_city", "nationwide")
MAX_METHODS = 4
MAX_BANDS = 10


def legacy_method(vd: dict) -> dict | None:
    """Phase 2b single rate -> one flat default method (same rule as the catalog)."""
    if not isinstance(vd, dict) or vd.get("rate_toman") is None:
        return None
    return {"id": "default", "name_fa": "ارسال توسط فروشنده", "pricing": "flat", "flat_toman": int(vd["rate_toman"]),
            "bands": [], "free_over_toman": vd.get("free_over_toman"), "eta_days_min": vd.get("eta_days_min"),
            "eta_days_max": vd.get("eta_days_max"), "coverage": "nationwide"}


def methods_of(vd: dict) -> list[dict]:
    ms = [m for m in (vd.get("methods") or []) if isinstance(m, dict)] if isinstance(vd, dict) else []
    if not ms:
        lm = legacy_method(vd)
        ms = [lm] if lm else []
    return ms


def pf_allowed(p: VendorProfile) -> bool:
    if not p.catalog_vendor_id:
        return False
    code, data = core.request("GET", settings.catalog_service_url, f"/internal/vendors/{p.catalog_vendor_id}")
    return bool(code == 200 and isinstance(data, dict) and data.get("platform_fulfilment_allowed"))


def catalog_delivery(p: VendorProfile) -> dict:
    """Snapshot pushed to the catalog (the storefront and checkout read it there)."""
    t = _terms(p)
    vd = dict(t.get("vendor_direct") or {})
    vd["coverage_cities"] = _cities(p)
    vd["origin_city"] = (p.city or "").strip()
    vd["methods"] = methods_of(vd)
    for k in ("rate_toman", "free_over_toman", "eta_days_min", "eta_days_max"):
        vd.pop(k, None)
    if not vd.get("description_fa") and p.shipping_note_fa:
        vd["description_fa"] = p.shipping_note_fa
    pk = dict(t.get("in_person_pickup") or {})
    pk["address"] = p.pickup_address or pk.get("address") or ""
    out = {"vendor_direct": vd, "in_person_pickup": pk}
    if t.get("platform_fulfilment"):
        out["platform_fulfilment"] = t["platform_fulfilment"]
    return out


def delivery_out(p: VendorProfile, allowed: bool | None = None) -> dict:
    allowed = pf_allowed(p) if allowed is None else allowed
    t = _terms(p)
    vd = dict(t.get("vendor_direct") or {})
    vd["coverage_cities"] = _cities(p)
    vd["methods"] = methods_of(vd)
    for k in ("rate_toman", "free_over_toman", "eta_days_min", "eta_days_max"):
        vd.pop(k, None)
    pk = dict(t.get("in_person_pickup") or {})
    pk["address"] = p.pickup_address or ""
    from app.pickup_capability import pickup_available
    pickup_enabled = pickup_available()
    # The flag controls new vendor settings; old order snapshots keep their lifecycle.
    modes = [m for m in _modes(p) if pickup_enabled or m != "in_person_pickup"]
    missing = []
    if "vendor_direct" in modes and not vd["methods"]:
        missing.append("روش‌های ارسال توسط خودم")
    return {
        "modes": modes,
        "available_modes": [{"value": m, **MODE_INFO[m], "allowed": m != "platform_fulfilment" or allowed}
                            for m in DELIVERY_MODES if pickup_enabled or m != "in_person_pickup"],
        "platform_fulfilment_allowed": allowed,
        "vendor_direct": vd, "in_person_pickup": pk,
        "platform_fulfilment": t.get("platform_fulfilment") or {"handover_note_fa": ""},
        "missing": missing,
        "vendor_city": (p.city or "").strip(),
        "limits": {"max_methods": MAX_METHODS, "max_bands": MAX_BANDS},
        "liability_fa": "مسئولیت تأخیر، آسیب یا گم‌شدن با کسی است که آن مرحله از ارسال را انجام می‌دهد (⚖ در انتظار بررسی حقوقی).",
    }


def require_profile(payload: dict = Depends(get_auth_payload), db: Session = Depends(get_db)) -> VendorProfile:
    from app.main import require_profile as rp
    return rp(payload, db)


def require_approved(p: VendorProfile = Depends(require_profile)) -> VendorProfile:
    from app.main import require_approved as ra
    return ra(p)


class BandIn(BaseModel):
    max_grams: int | None = Field(None, ge=1, le=1_000_000)  # None = "and above" (last band only)
    fee_toman: int = Field(ge=0, le=1_000_000_000)


class MethodIn(BaseModel):
    id: str = Field("", max_length=32)
    name_fa: str = Field("", max_length=40)
    pricing: str = "flat"
    flat_toman: int | None = Field(None, ge=0, le=1_000_000_000)
    bands: list[BandIn] = Field(default_factory=list, max_length=MAX_BANDS)
    free_over_toman: int | None = Field(None, ge=0, le=100_000_000_000)
    eta_days_min: int | None = Field(None, ge=0, le=90)
    eta_days_max: int | None = Field(None, ge=0, le=90)
    coverage: str = "nationwide"


class VendorDirectIn(BaseModel):
    description_fa: str = Field("", max_length=2000)
    terms_fa: str = Field("", max_length=2000)
    handling_days: int | None = Field(None, ge=0, le=60)
    methods: list[MethodIn] = Field(default_factory=list, max_length=10)
    # Phase 2b single rate (old clients): read as one default method when ``methods`` is empty
    rate_toman: int | None = Field(None, ge=0, le=1_000_000_000)
    free_over_toman: int | None = Field(None, ge=0, le=100_000_000_000)
    eta_days_min: int | None = Field(None, ge=0, le=90)
    eta_days_max: int | None = Field(None, ge=0, le=90)
    coverage_cities: list[str] = Field(default_factory=list, max_length=200)


class PickupIn(BaseModel):
    address: str = Field("", max_length=2000)
    hours_fa: str = Field("", max_length=300)
    map_url: str = Field("", max_length=500)
    handling_days: int | None = Field(None, ge=0, le=60)
    description_fa: str = Field("", max_length=2000)


class FulfilmentIn(BaseModel):
    handover_note_fa: str = Field("", max_length=500)


class DeliveryIn(BaseModel):
    modes: list[str] = Field(default_factory=list)
    vendor_direct: VendorDirectIn = Field(default_factory=VendorDirectIn)
    in_person_pickup: PickupIn = Field(default_factory=PickupIn)
    platform_fulfilment: FulfilmentIn = Field(default_factory=FulfilmentIn)


def _err(code: int, msg: str, c: str):
    raise HTTPException(code, detail={"message_fa": msg, "code": c})


def clean_methods(vd: VendorDirectIn, p: VendorProfile) -> list[dict]:
    """Validate 1–4 store-level shipping methods; each has ONE pricing rule (flat or weight bands)."""
    raw = list(vd.methods)
    if not raw and vd.rate_toman is not None:  # old client: single rate -> default method
        lm = legacy_method(vd.model_dump())
        raw = [MethodIn(**lm)] if lm else []
    out, ids, names = [], set(), set()
    for i, m in enumerate(raw, 1):
        name = re.sub(r"\s+", " ", m.name_fa or "").strip()
        label = f"روش ارسال {i}" + (f" («{name}»)" if name else "")
        if not name:
            _err(422, f"نام {label} را بنویسید (مثلاً پیک، پست پیشتاز، تیپاکس)", "method_name_required")
        if name in names:
            _err(422, f"نام روش ارسال «{name}» تکراری است", "method_name_duplicate")
        if m.pricing not in PRICING:
            _err(422, f"نوع قیمت‌گذاری {label} نامعتبر است", "bad_pricing")
        if m.coverage not in COVERAGE:
            _err(422, f"محدودهٔ ارسال {label} نامعتبر است", "bad_coverage")
        if m.coverage == "vendor_city" and not (p.city or "").strip():
            _err(422, "برای روش «فقط شهر خودم» ابتدا شهر فروشگاه را در پروفایل ثبت کنید", "vendor_city_required")
        if m.eta_days_min is None or m.eta_days_max is None:
            _err(422, f"حداقل و حداکثر زمان تحویل {label} را وارد کنید", "eta_required")
        if m.eta_days_max < m.eta_days_min:
            _err(422, f"حداکثر زمان تحویل {label} نباید از حداقل کمتر باشد", "bad_eta")
        bands: list[dict] = []
        if m.pricing == "flat":
            if m.flat_toman is None:
                _err(422, f"هزینهٔ ارسال {label} را وارد کنید (برای ارسال رایگان صفر بنویسید)", "rate_required")
        else:
            if not m.bands:
                _err(422, f"جدول وزن {label} را کامل کنید", "bands_required")
            prev = 0
            for j, b in enumerate(m.bands):
                last = j == len(m.bands) - 1
                if last and b.max_grams is not None:
                    _err(422, f"آخرین ردیف جدول وزن {label} باید «بیشتر از {prev:,} گرم» باشد تا هر وزنی پوشش داده شود", "bands_incomplete")
                if not last and (b.max_grams is None or b.max_grams <= prev):
                    _err(422, f"سقف وزن ردیف‌های {label} باید به ترتیب و بیشتر از ردیف قبل باشد", "bands_not_ascending")
                bands.append({"max_grams": b.max_grams, "fee_toman": b.fee_toman})
                prev = b.max_grams or prev
        mid = re.sub(r"[^a-z0-9_-]", "", (m.id or "").lower())[:32]
        if not mid or mid in ids:
            mid = "m" + secrets.token_hex(3)
        ids.add(mid)
        names.add(name)
        out.append({"id": mid, "name_fa": name, "pricing": m.pricing,
                    "flat_toman": m.flat_toman if m.pricing == "flat" else None, "bands": bands,
                    "free_over_toman": m.free_over_toman, "eta_days_min": m.eta_days_min, "eta_days_max": m.eta_days_max,
                    "coverage": m.coverage})
    if len(out) > MAX_METHODS:
        _err(422, f"حداکثر {MAX_METHODS} روش ارسال می‌توانید تعریف کنید", "too_many_methods")
    return out


@router.get("/me/delivery")
def get_delivery(p: VendorProfile = Depends(require_profile)):
    return delivery_out(p)


@router.put("/me/delivery")
def put_delivery(body: DeliveryIn, payload: dict = Depends(get_auth_payload), p: VendorProfile = Depends(require_profile),
                 db: Session = Depends(get_db)):
    from app.onboarding import editable
    from app import selling
    if not editable(db, p, "operations"):
        _err(409, "در این وضعیت روش‌های ارسال قابل ویرایش نیست", "section_locked")
    modes = [m for m in dict.fromkeys(LEGACY_MODES.get(x, x) for x in body.modes) if m in DELIVERY_MODES]
    if not modes or len(modes) != len(set(body.modes)):
        _err(422, "دست‌کم یک روش تحویل معتبر انتخاب کنید", "bad_delivery_modes")
    from app.pickup_capability import pickup_available
    pickup_enabled = pickup_available()
    if "in_person_pickup" in modes and not pickup_enabled:
        _err(422, "تحویل حضوری فروشنده برای سفارش‌های جدید غیرفعال است", "vendor_pickup_disabled")
    allowed = pf_allowed(p)
    if "platform_fulfilment" in modes and not allowed:
        _err(422, "ارسال یکجا توسط فروشگاه هنوز برای فروشگاه شما فعال نشده است", "platform_fulfilment_not_allowed")
    vd, pk = body.vendor_direct, body.in_person_pickup
    cities = list(dict.fromkeys(c.strip()[:64] for c in vd.coverage_cities if c and c.strip()))
    methods = clean_methods(vd, p)
    if "vendor_direct" in modes:
        if not methods:
            _err(422, "دست‌کم یک روش ارسال (مثلاً پیک یا پست) با هزینهٔ آن تعریف کنید", "rate_required")
        if not (vd.terms_fa.strip() or vd.description_fa.strip()):
            _err(422, "توضیح یا شرایط ارسال خود را بنویسید", "terms_required")
    if "in_person_pickup" in modes:
        if not pk.address.strip():
            _err(422, "نشانی محل تحویل حضوری را وارد کنید", "pickup_address_required")
        if not pk.hours_fa.strip():
            _err(422, "ساعت‌های تحویل حضوری را بنویسید", "pickup_hours_required")
        if pk.map_url.strip() and not re.match(r"^https://", pk.map_url.strip()):
            _err(422, "پیوند نقشه باید با https:// شروع شود", "bad_map_url")
    vterms = {k: v for k, v in vd.model_dump().items()
              if k in ("description_fa", "terms_fa", "handling_days")}
    vterms["methods"] = methods
    terms = {
        "vendor_direct": vterms,
        "in_person_pickup": {k: v for k, v in pk.model_dump().items() if k != "address"},
        "platform_fulfilment": body.platform_fulfilment.model_dump(),
    }
    # A disabled pickup mode is omitted from the editable public view. Preserve
    # the seller's old data when they save an unrelated delivery method.
    keep_pickup = not pickup_enabled and "in_person_pickup" in _modes(p)
    stored_modes = modes + (["in_person_pickup"] if keep_pickup else [])
    if keep_pickup:
        terms["in_person_pickup"] = _terms(p).get("in_person_pickup") or {}
    p.delivery_modes_json = json.dumps(stored_modes)
    p.delivery_terms_json = json.dumps(terms, ensure_ascii=False)
    p.coverage_cities_json = json.dumps(cities, ensure_ascii=False)
    if not keep_pickup:
        p.pickup_address = pk.address.strip() if "in_person_pickup" in modes else ""
    selling.audit(db, p.id, "delivery_saved", actor=payload, diff={"modes": modes})
    if p.status == "approved" and p.catalog_vendor_id:
        core.catalog("PUT", f"/internal/vendors/{p.catalog_vendor_id}/delivery",
                     json={"fulfillment_modes": stored_modes, "delivery": catalog_delivery(p)})
    db.commit()
    db.refresh(p)
    return delivery_out(p, allowed)


# ---------------------------------------------------------------- fulfilment notices
def notify_fulfilment(p: VendorProfile, snap: dict, prev_status: str | None, prev_collection) -> None:
    from app import notify
    sid = snap.get("id")
    col = snap.get("collection") or {}
    st = snap.get("status")
    base = {"suborder_id": sid, "panel_url": f"{settings.vendor_panel_url.rstrip('/')}/orders/{sid}"}
    if col.get("id") and col.get("id") != prev_collection and col.get("status") == "planned":
        notify.dispatch(p, "vendor_fulfilment_update", {**base, "status_fa": "زمان تحویل به مأمور فروشگاه تعیین شد",
                        "scheduled_for": f"تاریخ: {str(col.get('scheduled_for') or '')[:10]}", "note": col.get("courier") or ""},
                        f"vendor_collection:{col.get('id')}:{sid}")
    if st in ("hub_rejected", "handover_failed") and st != prev_status:
        notify.dispatch(p, "vendor_fulfilment_update", {**base, "status_fa": snap.get("status_fa") or st,
                        "scheduled_for": "", "note": snap.get("status_note") or ""}, f"vendor_fulfilment:{sid}:{st}")


# ---------------------------------------------------------------- returns
def upsert_return(db: Session, data: dict) -> VendorReturn | None:
    vid, rid = int(data.get("vendor_id") or 0), int(data.get("id") or 0)
    if not vid or not rid:
        return None
    p = db.query(VendorProfile).filter(VendorProfile.catalog_vendor_id == vid).first()
    if not p:
        return None
    row = db.get(VendorReturn, rid)
    version = int(data.get("version") or 0)
    if row is not None and version and int(row.version or 0) >= version:
        return row
    prev = row.status if row is not None else None
    if row is None:
        row = VendorReturn(id=rid, catalog_vendor_id=vid, order_id=int(data.get("order_id") or 0),
                           vendor_order_id=int(data.get("vendor_order_id") or 0))
        db.add(row)
    row.status = data.get("status") or "requested"
    row.decider = data.get("decider") or "vendor"
    row.payload_json = json.dumps(data, ensure_ascii=False)
    row.version = version
    if row.status != prev:
        from app import notify
        db.flush()
        notify.dispatch(p, "vendor_return_update", {
            "return_id": rid, "order_id": row.order_id, "status_fa": data.get("status_fa") or row.status,
            "reason_fa": data.get("reason_fa") or "", "panel_url": f"{settings.vendor_panel_url.rstrip('/')}/returns/{rid}"},
            f"vendor_return:{rid}:{row.status}", db=db)
    return row


ACTIONS_FA = {"approve": "تأیید مرجوعی", "reject": "رد مرجوعی", "received": "کالای مرجوعی رسید", "complete": "پایان (بازپرداخت / تعویض)"}


def return_out(r: VendorReturn) -> dict:
    d = json.loads(r.payload_json or "{}")
    st = r.status
    vendor_turn = r.decider == "vendor" and st != "escalated"
    actions = []
    if vendor_turn:
        if st == "requested":
            actions = ["approve", "reject"]
        elif st in ("approved", "return_in_transit"):
            actions = ["received"]
        elif st == "received":
            actions = ["complete"]
    d.update({"id": r.id, "status": st, "decider": r.decider, "version": r.version,
              "actions": [{"action": a, "label_fa": ACTIONS_FA[a]} for a in actions]})
    return d


@router.get("/returns")
def my_returns(status: str | None = None, p: VendorProfile = Depends(require_approved), db: Session = Depends(get_db)):
    q = db.query(VendorReturn).filter(VendorReturn.catalog_vendor_id == p.catalog_vendor_id)
    if status == "open":
        q = q.filter(VendorReturn.status.in_(("requested", "approved", "return_in_transit", "received", "escalated", "refund_pending")))
    elif status:
        q = q.filter(VendorReturn.status == status)
    rows = q.order_by(VendorReturn.id.desc()).limit(300).all()
    return {"items": [return_out(r) for r in rows],
            "awaiting": sum(1 for r in rows if r.decider == "vendor" and r.status == "requested")}


def _mine(db: Session, p: VendorProfile, rid: int) -> VendorReturn:
    r = db.get(VendorReturn, rid)
    if not r or r.catalog_vendor_id != p.catalog_vendor_id:
        raise HTTPException(404, detail={"message_fa": "درخواست مرجوعی پیدا نشد", "code": "not_found"})
    return r


@router.get("/returns/{rid}")
def my_return(rid: int, p: VendorProfile = Depends(require_approved), db: Session = Depends(get_db)):
    r = _mine(db, p, rid)
    d = return_out(r)
    so = db.get(SubOrder, r.vendor_order_id)
    if so is not None:
        from app.main import suborder_out
        s = suborder_out(so)
        d["suborder"] = {k: s.get(k) for k in ("id", "status_fa", "fulfillment_fa", "delivered_at", "handover", "liability_leg")}
    return d


class DecisionIn(BaseModel):
    action: str = Field(..., pattern=r"^(approve|reject|received|complete)$")
    resolution: str | None = Field(None, pattern=r"^(refund|replace)$")
    at_fault: str | None = Field(None, pattern=r"^(customer|vendor)$")
    note: str = Field("", max_length=1000)


@router.post("/returns/{rid}/decision")
def my_return_decision(rid: int, body: DecisionIn, p: VendorProfile = Depends(require_approved), db: Session = Depends(get_db)):
    _mine(db, p, rid)
    data = core.orders("POST", f"/internal/returns/{rid}/decision", json={
        "vendor_id": p.catalog_vendor_id, "action": body.action, "resolution": body.resolution, "at_fault": body.at_fault,
        "note": body.note, "actor": p.shop_name_fa[:128]})
    row = upsert_return(db, data)
    db.commit()
    return return_out(row) if row else data


@router.post("/returns/resync")
def resync_returns(p: VendorProfile = Depends(require_approved), db: Session = Depends(get_db)):
    rows = core.orders("GET", "/internal/returns", params={"vendor_id": p.catalog_vendor_id}) or []
    n = 0
    for d in rows if isinstance(rows, list) else []:
        if upsert_return(db, d) is not None:
            n += 1
    db.commit()
    return {"synced": n}

