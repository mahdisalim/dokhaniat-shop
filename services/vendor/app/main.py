"""Vendor ecosystem service (Phase 1 + Phase 2a onboarding/KYC).

A separate deploy unit with its own database. It owns vendor onboarding / KYC (app.onboarding),
private documents, the selling gate (app.selling), new-product requests and a sub-order inbox projection. It reaches the core only through HTTP
(catalog / orders / auth / notifications internal APIs, X-Internal-Token) and receives
``suborder.upsert`` events from orders. See docs/architecture.md §11.
"""
from __future__ import annotations

import json
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import core
from app.api_docs import docs_kwargs
from app.config import settings
from app.cors import cors_kwargs
from app.db import get_db
from app.internal_auth import install as install_internal_guard
from app.models import (
    DELIVERY_MODES, LEGACY_MODES, SALES_MODES, ProcessedEvent, ProductRequest, SubOrder, VendorDocument, VendorLicense, VendorProfile, VendorReturn,
)
from app.kyc import license_types
from app.security import get_auth_payload, require_admin

app = FastAPI(title=f"{os.environ.get('BRAND_NAME', 'Marketplace')} Vendor Service", version="0.1.0", **docs_kwargs())
install_internal_guard(app)


@app.get("/internal/capabilities/delivery")
def delivery_capabilities():
    return {"vendor_pickup_enabled": settings.vendor_pickup_enabled}


app.add_middleware(CORSMiddleware, **cors_kwargs())
log = logging.getLogger("vendor.main")

SLUG = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?$")
RESERVED_SLUGS = {"platform", "admin", "api", "seller", "vendor", "vendors", "shop", "www"}
STATUS_FA = {"draft": "در حال تکمیل", "submitted": "در انتظار بررسی", "needs_changes": "نیاز به اصلاح",
             "approved": "تأیید شده", "suspended": "تعلیق شده", "rejected": "رد شده"}
SO_STATUS_FA = {
    "new": "جدید", "pending": "جدید", "accepted": "پذیرفته شد", "preparing": "در حال آماده‌سازی",
    "shipped": "ارسال شد", "ready_for_pickup": "آماده تحویل حضوری", "delivered": "تحویل شد",
    "rejected": "رد شد", "cancelled": "لغو شد",
    "packed": "بسته‌بندی شد", "awaiting_collection": "در انتظار تحویل به انبار", "collected": "تحویل به مأمور انبار",
    "at_hub": "در انبار فروشگاه", "hub_rejected": "رد در بررسی انبار", "handover_failed": "تحویل به انبار انجام نشد",
}
MODE_FA = {"vendor_direct": "ارسال توسط فروشنده", "in_person_pickup": "تحویل حضوری",
           "platform_fulfilment": "ارسال یکجا توسط فروشگاه (تحویل به انبار)", "platform_warehouse": "ارسال از انبار فروشگاه"}
OPEN_STATUSES = ("new", "pending", "accepted", "preparing", "ready_for_pickup", "awaiting_collection", "handover_failed")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt):
    return dt.isoformat() if dt else None


def _modes(raw: str | list | None) -> list[str]:
    if isinstance(raw, list):
        vals = raw
    else:
        try:
            vals = json.loads(raw or "[]")
        except ValueError:
            vals = []
    out: list[str] = []
    for m in vals:
        m = LEGACY_MODES.get(m, m)
        if m in DELIVERY_MODES and m not in out:
            out.append(m)
    return out


def profile_out(p: VendorProfile, *, admin: bool = False) -> dict:
    d = {
        "id": p.id, "user_id": p.user_id, "shop_name_fa": p.shop_name_fa, "slug": p.slug,
        "contact_name": p.contact_name, "phone": p.phone, "email": p.email, "city": p.city,
        "address": p.address, "description_fa": p.description_fa, "sales_mode": p.sales_mode, "wholesale_enabled": wholesale_enabled(),
        "delivery_modes": _modes(p.delivery_modes_json), "pickup_address": p.pickup_address,
        "status": p.status, "status_fa": STATUS_FA.get(p.status, p.status),
        "catalog_vendor_id": p.catalog_vendor_id, "approved_at": _iso(p.approved_at),
        "created_at": _iso(p.created_at), "submitted_at": _iso(p.submitted_at), "review_round": p.review_round or 0,
        "entity_type": p.entity_type, "landline": p.landline,
        "logo_url": f"/vendor/logos/{p.logo_path.split('/')[-1]}" if p.logo_path else None,
        "selling_blocked_reason": p.selling_blocked_reason or "",
        "can_sell": p.status == "approved" and not p.selling_blocked_reason and bool(p.catalog_vendor_id),
    }
    if admin or p.status in ("rejected", "suspended", "needs_changes"):
        d["admin_note"] = p.admin_note
    return d


def suborder_out(s: SubOrder) -> dict:
    d = json.loads(s.payload_json or "{}")
    d.update({
        "id": s.id, "order_id": s.order_id, "status": s.status,
        "status_fa": SO_STATUS_FA.get(s.status, s.status), "payment_status": s.payment_status,
        "fulfillment_mode": s.fulfillment_mode, "fulfillment_fa": MODE_FA.get(s.fulfillment_mode, s.fulfillment_mode),
        "subtotal_toman": int(s.subtotal_toman or 0), "tracking_code": s.tracking_code, "version": s.version,
    })
    return d


# ---------------------------------------------------------------- auth helpers
def _uid(payload: dict) -> int:
    return int(payload["sub"])


def _my_profile(db: Session, payload: dict) -> VendorProfile | None:
    return db.query(VendorProfile).filter(VendorProfile.user_id == _uid(payload)).first()


def require_profile(payload: dict = Depends(get_auth_payload), db: Session = Depends(get_db)) -> VendorProfile:
    p = _my_profile(db, payload)
    if not p:
        raise HTTPException(404, detail={"message_fa": "هنوز درخواست فروشندگی ثبت نکرده‌اید", "code": "no_application"})
    return p


def require_approved(p: VendorProfile = Depends(require_profile)) -> VendorProfile:
    """Authorised by our own profile record (not only the JWT role, which refreshes later)."""
    if p.status != "approved" or not p.catalog_vendor_id:
        raise HTTPException(403, detail={"message_fa": "فروشگاه شما هنوز تأیید نشده یا تعلیق است", "code": "not_approved"})
    return p


def require_selling(p: VendorProfile = Depends(require_approved)) -> VendorProfile:
    """Creating / changing offers also needs valid mandatory licences (Phase 2a selling gate).
    Existing sub-orders stay workable while blocked, so the vendor can still fulfil them."""
    if p.selling_blocked_reason:
        raise HTTPException(403, detail={"message_fa": "مجوز الزامی شما منقضی شده است؛ تا تأیید مجوز جدید امکان فروش نیست",
                                         "code": p.selling_blocked_reason})
    return p


# ---------------------------------------------------------------- onboarding
class ApplicationIn(BaseModel):
    shop_name_fa: str = Field(min_length=2, max_length=255)
    slug: str = Field(min_length=2, max_length=64)
    contact_name: str = Field(default="", max_length=255)
    phone: str = Field(default="", max_length=32)
    email: str = Field(default="", max_length=255)
    city: str = Field(default="", max_length=128)
    address: str = Field(default="", max_length=2000)
    description_fa: str = Field(default="", max_length=4000)
    sales_mode: str = "retail_only"
    delivery_modes: list[str] = Field(default_factory=lambda: ["vendor_direct"])
    pickup_address: str = Field(default="", max_length=2000)


class ProfilePatch(BaseModel):
    shop_name_fa: str | None = Field(default=None, min_length=2, max_length=255)
    contact_name: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=32)
    email: str | None = Field(default=None, max_length=255)
    city: str | None = Field(default=None, max_length=128)
    address: str | None = Field(default=None, max_length=2000)
    description_fa: str | None = Field(default=None, max_length=4000)
    sales_mode: str | None = None
    delivery_modes: list[str] | None = None
    pickup_address: str | None = Field(default=None, max_length=2000)


def _validate(data: dict) -> dict:
    if "slug" in data:
        data["slug"] = (data["slug"] or "").strip().lower()
        if not SLUG.match(data["slug"]) or data["slug"] in RESERVED_SLUGS:
            raise HTTPException(422, detail={"message_fa": "نشانی فروشگاه فقط حروف کوچک لاتین، عدد و خط تیره (بدون کلمات رزرو)", "code": "bad_slug"})
    if data.get("sales_mode") is not None and data["sales_mode"] not in SALES_MODES:
        raise HTTPException(422, detail={"message_fa": "نوع فروش نامعتبر است", "code": "bad_sales_mode"})
    if data.get("delivery_modes") is not None:
        modes = [m for m in dict.fromkeys(LEGACY_MODES.get(x, x) for x in data["delivery_modes"]) if m in DELIVERY_MODES]
        if not modes or len(modes) != len(set(data["delivery_modes"])):
            raise HTTPException(422, detail={"message_fa": "روش تحویل نامعتبر است", "code": "bad_delivery_modes"})
        from app.pickup_capability import pickup_available
        if "in_person_pickup" in modes and not pickup_available():
            raise HTTPException(422, detail={"message_fa": "تحویل حضوری فروشنده برای سفارش‌های جدید غیرفعال است", "code": "vendor_pickup_disabled"})
        data["delivery_modes_json"] = json.dumps(modes)
        del data["delivery_modes"]
    return data


def _check_pickup(p: VendorProfile) -> None:
    if "in_person_pickup" in _modes(p.delivery_modes_json) and not (p.pickup_address or "").strip():
        raise HTTPException(422, detail={"message_fa": "برای تحویل حضوری نشانی محل تحویل را وارد کنید", "code": "pickup_address_required"})


@app.get("/health")
def health():
    return {"status": "ok", "service": "vendor"}


@app.get("/meta")
def meta():
    return {
        "sales_modes": [{"value": "retail_only", "label_fa": "فقط خرده‌فروشی"}, {"value": "wholesale_only", "label_fa": "فقط عمده‌فروشی"},
                        {"value": "both", "label_fa": "خرده و عمده"}],
        "delivery_modes": [{"value": k, "label_fa": MODE_FA[k]} for k in DELIVERY_MODES],
        "suborder_statuses": SO_STATUS_FA,
        "profile_statuses": STATUS_FA,
        "license_types": license_types(),
    }


@app.post("/applications")
def apply(body: ApplicationIn, payload: dict = Depends(get_auth_payload), db: Session = Depends(get_db)):
    """Start (or rename) a draft application; the rest is filled in the onboarding wizard (app.onboarding)."""
    data = _validate(body.model_dump(exclude_unset=True))
    p = _my_profile(db, payload)
    if p and p.status in ("approved", "suspended", "submitted", "rejected"):
        raise HTTPException(409, detail={"message_fa": "فروشگاه شما قبلاً ثبت شده است", "code": "already_vendor"})
    if p and (p.status != "draft" or p.catalog_vendor_id) and data.get("slug") and data["slug"] != p.slug:
        raise HTTPException(409, detail={"message_fa": "نشانی فروشگاه دیگر قابل تغییر نیست", "code": "slug_locked"})
    taken = db.query(VendorProfile).filter(VendorProfile.slug == data["slug"]).first()
    if taken and (not p or taken.id != p.id):
        raise HTTPException(409, detail={"message_fa": "این نشانی فروشگاه قبلاً گرفته شده است", "code": "slug_taken"})
    if not p:
        p = VendorProfile(user_id=_uid(payload), shop_name_fa=data["shop_name_fa"], slug=data["slug"])
        db.add(p)
    for k, v in data.items():
        setattr(p, k, v)
    if not p.status or p.status not in ("draft", "needs_changes"):
        p.status = "draft"
    _check_pickup(p)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, detail={"message_fa": "این نشانی فروشگاه قبلاً گرفته شده است", "code": "slug_taken"})
    db.refresh(p)
    return profile_out(p)


@app.get("/me")
def me(p: VendorProfile = Depends(require_profile)):
    return profile_out(p)


def _catalog_sync(p: VendorProfile, status: str) -> int:
    from app.delivery_api import catalog_delivery, pf_allowed
    modes = _modes(p.delivery_modes_json)
    if "platform_fulfilment" in modes and not pf_allowed(p):
        modes = [m for m in modes if m != "platform_fulfilment"]  # the platform has not enabled it (yet)
    body = {
        "slug": p.slug, "name_fa": p.shop_name_fa, "owner_user_id": p.user_id, "status": status,
        "fulfillment_modes": modes or ["vendor_direct"],
        "contact": {"city": p.city, "pickup_address": p.pickup_address if "in_person_pickup" in modes else ""},
        "delivery": catalog_delivery(p),
    }
    v = core.catalog("POST", "/internal/vendors", json=body)
    return int(v["id"])


@app.patch("/me")
def patch_me(body: ProfilePatch, p: VendorProfile = Depends(require_profile), db: Session = Depends(get_db)):
    from app.onboarding import editable
    if not editable(db, p, "store"):
        raise HTTPException(409, detail={"message_fa": "در این وضعیت پروفایل قابل ویرایش نیست", "code": "section_locked"})
    data = _validate(body.model_dump(exclude_unset=True))
    if p.status == "approved" and wholesale_enabled() and data.get("sales_mode") not in (None, p.sales_mode):
        raise HTTPException(422, {"code": "use_wholesale_settings", "message_fa": "نوع فروش را در تنظیمات فروشگاه تغییر دهید"})
    for k, v in data.items():
        if v is not None:
            setattr(p, k, v)
    _check_pickup(p)
    if p.status == "approved":
        from app.selling import desired_catalog_status
        p.catalog_vendor_id = _catalog_sync(p, desired_catalog_status(p))
    db.commit()
    db.refresh(p)
    return profile_out(p)


# ---------------------------------------------------------------- offers (proxied to catalog)
@app.get("/products/search")
def product_search(q: str = Query("", max_length=100), p: VendorProfile = Depends(require_approved)):
    q = q.strip()
    if len(q) < 2:
        return []
    rows = core.catalog("GET", "/internal/reference-products/search", params={"q": q})
    out = []
    for r in (rows or [])[:30]:
        out.append({"id": r.get("id"), "sku": r.get("sku"), "name_fa": r.get("name_fa"), "slug": r.get("slug"),
                    "image_path": r.get("image_path"), "price_toman": r.get("price_toman"),
                    "subcategory_id": r.get("subcategory_id")})
    return out


@app.get("/commission-rates")
def commission_rates(p: VendorProfile = Depends(require_approved), channel: Literal["retail", "wholesale"] = "retail"):
    """Phase 3a: what the seller pays — % per category (item price only, inherited values resolved)
    plus the fixed per-sub-order service fee of the platform delivery modes."""
    tree = core.catalog("GET", "/internal/commission-tree", params={"channel": channel}) or {}
    code, fees = core.request("GET", settings.orders_service_url, "/internal/platform-fees")
    cats = []
    for c in tree.get("categories") or []:
        cats.append({"id": c.get("id"), "name_fa": c.get("name_fa"), "effective_bp": int(c.get("effective_bp") or 0),
                     "inherited": c.get("rate_bp") is None,
                     "subcategories": [{"id": s.get("id"), "name_fa": s.get("name_fa"), "effective_bp": int(s.get("effective_bp") or 0),
                                        "inherited": s.get("rate_bp") is None} for s in c.get("subcategories") or []]})
    f = fees if code == 200 and isinstance(fees, dict) else {}
    return {"channel": channel, "default_bp": int(tree.get("default_bp") or 0), "categories": cats,
            "note_fa": tree.get("note_fa") or "کمیسیون فقط روی مبلغ کالا محاسبه می‌شود، نه هزینهٔ ارسال.",
            "service_fees": {"platform_warehouse_toman": int(f.get("platform_warehouse_toman") or 0),
                             "platform_fulfilment_toman": int(f.get("platform_fulfilment_toman") or 0),
                             "available": code == 200,
                             "note_fa": f.get("note_fa") or "کارمزد خدمات پلتفرم مبلغی ثابت به ازای هر سفارش است، نه درصدی از فروش."}}


def wholesale_enabled() -> bool:
    return os.getenv("FEATURE_WHOLESALE", "").lower() in {"1", "on", "true", "yes"}


PackUnit = Literal["piece", "pack", "carton", "box"]
OfferChannel = Literal["retail", "wholesale", "both"]


class WholesaleSettingsIn(BaseModel):
    sales_mode: Literal["retail_only", "wholesale_only", "both"]
    wholesale_min_order_toman: int | None = Field(default=None, ge=1)
    wholesale_price_visibility: Literal["approved_only", "everyone"] = "approved_only"
    wholesale_required_docs: list[str] = Field(default_factory=list, max_length=30)
    default_pack_unit: PackUnit = "piece"
    default_units_per_pack: int = Field(default=1, ge=1, le=10_000)
    confirm_mode_change: bool = False


def wholesale_documents() -> list[dict]:
    try:
        docs = json.loads(os.getenv("B2B_DOC_TYPES_JSON") or os.getenv("WHOLESALE_DOCUMENTS_JSON") or "[]")
    except ValueError:
        return []
    if not isinstance(docs, list):
        return []
    return [{**doc, "key": (doc.get("code") or doc["key"]), "required": doc.get("platform_required") is True or doc.get("required") is True} for doc in docs
            if isinstance(doc, dict) and (doc.get("code") or doc.get("key")) and doc.get("label_fa")]


@app.get("/me/wholesale")
def wholesale_settings(p: VendorProfile = Depends(require_approved)):
    return {
        "sales_mode": p.sales_mode,
        "wholesale_min_order_toman": p.wholesale_min_order_toman,
        "wholesale_price_visibility": p.wholesale_price_visibility,
        "wholesale_required_docs": json.loads(p.wholesale_required_docs_json),
        "default_pack_unit": p.default_pack_unit,
        "default_units_per_pack": p.default_units_per_pack,
        "document_options": wholesale_documents(),
        **(core.catalog("GET", f"/internal/vendors/{p.catalog_vendor_id}/wholesale") if wholesale_enabled() else {}),
    }


@app.put("/me/wholesale")
def update_wholesale(body: WholesaleSettingsIn, db: Session = Depends(get_db),
                     p: VendorProfile = Depends(require_selling)):
    if not wholesale_enabled():
        raise HTTPException(422, {"code": "wholesale_disabled", "message_fa": "فروش عمده فعال نیست"})
    db.refresh(p, with_for_update=True)
    documents = wholesale_documents()
    allow = {d["key"] for d in documents}
    required = {d["key"] for d in documents if d.get("required")}
    selected = sorted((set(body.wholesale_required_docs) & allow) | required)
    core.catalog("PUT", f"/internal/vendors/{p.catalog_vendor_id}/wholesale", json={
        **body.model_dump(exclude={"default_pack_unit", "default_units_per_pack"}),
        "wholesale_required_docs": selected,
        "actor_user_id": p.user_id,
    })
    for name in ("sales_mode", "wholesale_min_order_toman", "wholesale_price_visibility",
                 "default_pack_unit", "default_units_per_pack"):
        setattr(p, name, getattr(body, name))
    p.wholesale_required_docs_json = json.dumps(selected)
    db.commit()
    return wholesale_settings(p)


class TierIn(BaseModel):
    min_qty: int
    price_toman: int


class OfferWholesaleFields(BaseModel):
    sale_mode: OfferChannel | None = None
    pack_unit: PackUnit | None = None
    units_per_pack: int | None = Field(default=None, ge=1, le=10_000)
    min_order_qty: int | None = Field(default=None, ge=1)
    pack_weight_grams: int | None = Field(default=None, ge=1, le=1_000_000)
    tiers: list[TierIn] | None = None


class OfferIn(OfferWholesaleFields):
    product_id: int
    price_toman: int | None = Field(default=None, gt=0, le=10_000_000_000)
    stock: int = Field(ge=0, le=1_000_000, default=0)
    fulfillment_modes: list[str] = Field(default_factory=list)
    is_active: bool = True
    weight_grams: int | None = Field(default=None, ge=1, le=1_000_000)  # Phase 2b.1: packed weight


class OfferPatch(OfferWholesaleFields):
    price_toman: int | None = Field(default=None, gt=0, le=10_000_000_000)
    stock: int | None = Field(default=None, ge=0, le=1_000_000)
    fulfillment_modes: list[str] | None = None
    is_active: bool | None = None
    weight_grams: int | None = Field(default=None, ge=1, le=1_000_000)


def _offer_mode(p: VendorProfile, requested: OfferChannel | None) -> str:
    allowed = {"retail_only": {"retail"}, "wholesale_only": {"wholesale"}, "both": {"retail", "wholesale", "both"}}[p.sales_mode]
    if requested and requested not in allowed:
        raise HTTPException(422, {"code": "bad_sale_mode", "message_fa": "این نوع فروش در فروشگاه شما فعال نیست"})
    mode = requested or ("wholesale" if p.sales_mode == "wholesale_only" else "retail")
    if mode != "retail" and not wholesale_enabled():
        raise HTTPException(422, {"code": "wholesale_disabled", "message_fa": "فروش عمده فعال نیست"})
    return mode


@app.get("/offers")
def list_offers(p: VendorProfile = Depends(require_approved)):
    return core.catalog("GET", f"/internal/vendors/{p.catalog_vendor_id}/offers")


def _assert_debt_allows_new_listing(p: VendorProfile) -> None:
    if not (settings.feature_wallet and settings.feature_wallet_vendor):
        return
    code, data = core.request("GET", settings.wallet_service_url,
        f"/internal/holders/vendor/{p.catalog_vendor_id}/debt-status")
    if code != 200 or not isinstance(data, dict):
        log.warning("wallet debt status unavailable for vendor profile %s: http %s; allowing listing", p.id, code)
        return
    allowed = data.get("can_create_listing")
    if not isinstance(allowed, bool):
        log.warning("wallet debt status malformed for vendor profile %s; allowing listing", p.id)
        return
    if not allowed:
        raise HTTPException(409, detail={"code": "vendor_debt_listing_blocked", "message_fa": "تا تسویهٔ بدهی کیف پول، ثبت کالای جدید ممکن نیست."})


@app.post("/offers")
def create_offer(body: OfferIn, p: VendorProfile = Depends(require_selling)):
    _assert_debt_allows_new_listing(p)
    data = {**body.model_dump(exclude_none=True), "fulfillment_modes": body.fulfillment_modes,
            "sale_mode": _offer_mode(p, body.sale_mode)}
    return core.catalog("POST", f"/internal/vendors/{p.catalog_vendor_id}/offers", json=data)


@app.patch("/offers/{offer_id}")
def patch_offer(offer_id: int, body: OfferPatch, p: VendorProfile = Depends(require_selling)):
    data = body.model_dump(exclude_unset=True)
    if body.sale_mode:
        _offer_mode(p, body.sale_mode)
    return core.catalog("PATCH", f"/internal/vendors/{p.catalog_vendor_id}/offers/{offer_id}", json=data)


# ---------------------------------------------------------------- product requests
class ProductRequestIn(BaseModel):
    name_fa: str = Field(min_length=2, max_length=255)
    brand: str = Field(default="", max_length=128)
    category_hint: str = Field(default="", max_length=128)
    description_fa: str = Field(default="", max_length=4000)
    reference_url: str = Field(default="", max_length=500)
    suggested_price_toman: int | None = Field(default=None, gt=0)


def _req_out(r: ProductRequest, shop: VendorProfile | None = None) -> dict:
    d = {"id": r.id, "name_fa": r.name_fa, "brand": r.brand, "category_hint": r.category_hint,
         "description_fa": r.description_fa, "reference_url": r.reference_url,
         "suggested_price_toman": r.suggested_price_toman, "status": r.status,
         "catalog_product_id": r.catalog_product_id, "admin_note": r.admin_note,
         "created_at": _iso(r.created_at), "decided_at": _iso(r.decided_at)}
    if shop is not None:
        d["vendor"] = {"id": shop.id, "shop_name_fa": shop.shop_name_fa, "slug": shop.slug}
    return d


@app.get("/product-requests")
def my_requests(p: VendorProfile = Depends(require_approved), db: Session = Depends(get_db)):
    return [_req_out(r) for r in db.query(ProductRequest).filter(ProductRequest.profile_id == p.id).order_by(ProductRequest.id.desc())]


@app.post("/product-requests")
def create_request(body: ProductRequestIn, p: VendorProfile = Depends(require_approved), db: Session = Depends(get_db)):
    open_count = db.query(func.count(ProductRequest.id)).filter(ProductRequest.profile_id == p.id, ProductRequest.status == "pending").scalar()
    if open_count >= 50:
        raise HTTPException(400, detail={"message_fa": "درخواست‌های بررسی‌نشده زیاد است", "code": "too_many"})
    r = ProductRequest(profile_id=p.id, status="pending", **body.model_dump())
    db.add(r)
    db.commit()
    db.refresh(r)
    return _req_out(r)


# ---------------------------------------------------------------- sub-orders (projection + write-back)
def upsert_suborder(db: Session, snap: dict) -> SubOrder | None:
    """Apply an orders snapshot if newer. Returns the row (None when the vendor is unknown)."""
    vid = int(snap.get("vendor_id") or 0)
    sid = int(snap.get("id") or 0)
    if not vid or not sid:
        return None
    profile = db.query(VendorProfile).filter(VendorProfile.catalog_vendor_id == vid).first()
    if not profile:
        return None
    row = db.get(SubOrder, sid)
    version = int(snap.get("version") or 0)
    if row is not None and version and int(row.version or 0) >= version:
        return row
    if row is None:
        row = SubOrder(id=sid, catalog_vendor_id=vid, order_id=int(snap.get("order_id") or 0), notified_paid=False)
        db.add(row)
    prev_status = row.status
    prev_collection = (json.loads(row.payload_json or "{}").get("collection") or {}).get("id") if row.payload_json else None
    row.status = snap.get("status") or "new"
    row.payment_status = snap.get("payment_status") or "unpaid"
    row.fulfillment_mode = LEGACY_MODES.get(snap.get("fulfillment_mode") or "", snap.get("fulfillment_mode") or "vendor_direct")
    row.subtotal_toman = int(snap.get("subtotal_toman") or 0)
    row.tracking_code = snap.get("tracking_code")
    row.payload_json = json.dumps(snap, ensure_ascii=False)
    row.version = version
    if row.payment_status == "paid" and not row.notified_paid:
        row.notified_paid = True
        _notify_new(profile, snap)
    from app.delivery_api import notify_fulfilment
    notify_fulfilment(profile, snap, prev_status, prev_collection)
    return row


def _notify_new(p: VendorProfile, snap: dict) -> None:
    from app import notify
    items = snap.get("items") or []
    notify.dispatch(p, "vendor_new_suborder", {
        "suborder_id": snap.get("id"), "order_id": snap.get("order_id"),
        "item_count": sum(int(i.get("qty") or 0) for i in items),
        "subtotal": f"{int(snap.get('subtotal_toman') or 0):,}",
        "fulfillment_fa": MODE_FA.get(snap.get("fulfillment_mode") or "", ""),
        "panel_url": f"{settings.vendor_panel_url.rstrip('/')}/orders/{snap.get('id')}",
    }, key=f"vendor_new_suborder:{snap.get('id')}")


def resync_vendor(db: Session, p: VendorProfile) -> int:
    rows = core.orders("GET", "/internal/vendor-orders", params={"vendor_id": p.catalog_vendor_id, "limit": 500})
    n = 0
    for snap in rows or []:
        if upsert_suborder(db, snap) is not None:
            n += 1
    db.commit()
    return n


@app.get("/suborders")
def my_suborders(status: str | None = None, p: VendorProfile = Depends(require_approved), db: Session = Depends(get_db)):
    q = db.query(SubOrder).filter(SubOrder.catalog_vendor_id == p.catalog_vendor_id)
    if status == "open":
        q = q.filter(SubOrder.status.in_(OPEN_STATUSES))
    elif status:
        q = q.filter(SubOrder.status == status)
    return [suborder_out(s) for s in q.order_by(SubOrder.id.desc()).limit(300)]


@app.post("/suborders/resync")
def my_resync(p: VendorProfile = Depends(require_approved), db: Session = Depends(get_db)):
    return {"synced": resync_vendor(db, p)}


def _my_suborder(db: Session, p: VendorProfile, sid: int) -> SubOrder:
    s = db.get(SubOrder, sid)
    if not s or s.catalog_vendor_id != p.catalog_vendor_id:
        raise HTTPException(404, detail={"message_fa": "سفارش پیدا نشد", "code": "not_found"})
    return s


@app.get("/suborders/{sid}")
def my_suborder(sid: int, p: VendorProfile = Depends(require_approved), db: Session = Depends(get_db)):
    return suborder_out(_my_suborder(db, p, sid))


class HandoverIn(BaseModel):
    checked: bool = False
    visible_defect_note: str = Field(default="", max_length=1000)


class StatusIn(BaseModel):
    status: str = Field(max_length=32)
    tracking_code: str | None = Field(default=None, max_length=64)
    carrier: str | None = Field(default=None, max_length=64)
    note: str = Field(default="", max_length=500)
    handover: HandoverIn | None = None


@app.post("/suborders/{sid}/status")
def my_suborder_status(sid: int, body: StatusIn, p: VendorProfile = Depends(require_approved), db: Session = Depends(get_db)):
    _my_suborder(db, p, sid)
    snap = core.orders("POST", f"/internal/vendor-orders/{sid}/status", json={
        "vendor_id": p.catalog_vendor_id, "status": body.status, "tracking_code": body.tracking_code,
        "carrier": body.carrier, "note": body.note, "actor": p.shop_name_fa[:128],
        "handover": body.handover.model_dump() if body.handover else None,
    })
    row = upsert_suborder(db, snap)
    db.commit()
    return suborder_out(row) if row else snap


@app.get("/dashboard")
def dashboard(p: VendorProfile = Depends(require_approved), db: Session = Depends(get_db)):
    counts = dict(
        db.query(SubOrder.status, func.count(SubOrder.id)).filter(SubOrder.catalog_vendor_id == p.catalog_vendor_id)
        .group_by(SubOrder.status).all()
    )
    code, offers = core.request("GET", settings.catalog_service_url, f"/internal/vendors/{p.catalog_vendor_id}/offers")
    offers = offers if code == 200 and isinstance(offers, list) else []
    revenue = db.query(func.coalesce(func.sum(SubOrder.subtotal_toman), 0)).filter(
        SubOrder.catalog_vendor_id == p.catalog_vendor_id, SubOrder.status == "delivered").scalar()
    awaiting = db.query(SubOrder).filter(
        SubOrder.catalog_vendor_id == p.catalog_vendor_id, SubOrder.status.in_(("new", "pending")),
    ).all()
    deadlines = [due for order in awaiting if (due := (suborder_out(order).get("sla") or {}).get("due_at"))]
    pending_returns = db.query(func.count(VendorReturn.id)).filter(
        VendorReturn.catalog_vendor_id == p.catalog_vendor_id, VendorReturn.decider == "vendor",
        VendorReturn.status == "requested",
    ).scalar()
    soon = _now().date() + timedelta(days=30)
    expiry = db.query(func.min(VendorLicense.expires_at)).filter(
        VendorLicense.profile_id == p.id, VendorLicense.status == "approved",
        VendorLicense.expires_at >= _now().date(), VendorLicense.expires_at <= soon,
    ).scalar()
    finance_url = settings.wallet_service_url if settings.feature_wallet_vendor else settings.payments_service_url
    finance_path = (f"/internal/holders/vendor/{p.catalog_vendor_id}/finance" if settings.feature_wallet_vendor
                    else f"/internal/vendors/{p.catalog_vendor_id}/finance")
    finance_status, finance = core.request("GET", finance_url, finance_path)
    payable = (finance.get("balances") or {}).get("payable") if finance_status == 200 and isinstance(finance, dict) else None
    return {
        "profile": profile_out(p),
        "suborders": {"open": sum(counts.get(s, 0) for s in OPEN_STATUSES),
                      "awaiting_accept": counts.get("new", 0) + counts.get("pending", 0),
                      "by_status": counts},
        "offers": {"total": len(offers), "active": sum(1 for o in offers if o.get("is_active")),
                   "out_of_stock": sum(1 for o in offers if int(o.get("stock") or 0) - int(o.get("reserved") or 0) <= 0)},
        "product_requests_pending": db.query(func.count(ProductRequest.id)).filter(
            ProductRequest.profile_id == p.id, ProductRequest.status == "pending").scalar(),
        "delivered_revenue_toman": int(revenue or 0),
        "core_reachable": code == 200 and finance_status == 200,
        "pending_returns": pending_returns,
        "accept_due_at": min(deadlines) if deadlines else None,
        "licence_expires_at": expiry.isoformat() if expiry else None,
        "payable_toman": payable,
    }


# ---------------------------------------------------------------- super-admin
@app.get("/admin/vendors")
def admin_vendors(status: str | None = None, db: Session = Depends(get_db), _=Depends(require_admin)):
    q = db.query(VendorProfile)
    if status:
        q = q.filter(VendorProfile.status == status)
    rows = q.order_by(VendorProfile.id.desc()).limit(500).all()
    open_counts = dict(
        db.query(SubOrder.catalog_vendor_id, func.count(SubOrder.id)).filter(SubOrder.status.in_(OPEN_STATUSES))
        .group_by(SubOrder.catalog_vendor_id).all()
    )
    out = []
    for p in rows:
        d = profile_out(p, admin=True)
        d["open_suborders"] = open_counts.get(p.catalog_vendor_id, 0) if p.catalog_vendor_id else 0
        out.append(d)
    return out


def _profile_or_404(db: Session, vid: int) -> VendorProfile:
    p = db.get(VendorProfile, vid)
    if not p:
        raise HTTPException(404, "فروشنده پیدا نشد")
    return p


@app.get("/admin/vendors/{vid}")
def admin_vendor(vid: int, db: Session = Depends(get_db), _=Depends(require_admin)):
    p = _profile_or_404(db, vid)
    offers, suborders = [], []
    if p.catalog_vendor_id:
        code, data = core.request("GET", settings.catalog_service_url, f"/internal/vendors/{p.catalog_vendor_id}/offers")
        offers = data if code == 200 else []
        code, data = core.request("GET", settings.orders_service_url, "/internal/vendor-orders",
                                  params={"vendor_id": p.catalog_vendor_id, "limit": 200})
        suborders = data if code == 200 else []
    for s in suborders:
        s["status_fa"] = SO_STATUS_FA.get(s.get("status"), s.get("status"))
    return {
        "profile": profile_out(p, admin=True),
        "documents": [doc_out(d, admin=True) for d in db.query(VendorDocument).filter(VendorDocument.profile_id == p.id)],
        "product_requests": [_req_out(r) for r in db.query(ProductRequest).filter(ProductRequest.profile_id == p.id).order_by(ProductRequest.id.desc())],
        "offers": offers,
        "suborders": suborders,
    }


class AdminNoteIn(BaseModel):
    note: str = Field(default="", max_length=2000)


@app.get("/admin/product-requests")
def admin_requests(status: str | None = "pending", db: Session = Depends(get_db), _=Depends(require_admin)):
    q = db.query(ProductRequest, VendorProfile).join(VendorProfile, VendorProfile.id == ProductRequest.profile_id)
    if status:
        q = q.filter(ProductRequest.status == status)
    return [_req_out(r, shop) for r, shop in q.order_by(ProductRequest.id.desc()).limit(500)]


class RequestApproveIn(BaseModel):
    catalog_product_id: int
    note: str = Field(default="", max_length=2000)


@app.post("/admin/product-requests/{rid}/approve")
def admin_request_approve(rid: int, body: RequestApproveIn, db: Session = Depends(get_db), _=Depends(require_admin)):
    r = db.get(ProductRequest, rid)
    if not r:
        raise HTTPException(404, "درخواست پیدا نشد")
    code, prod = core.request("GET", settings.catalog_service_url, f"/internal/products/{body.catalog_product_id}")
    if code != 200:
        raise HTTPException(422, detail={"message_fa": "کالای مرجع با این شناسه پیدا نشد", "code": "product_not_found"})
    r.status, r.catalog_product_id, r.admin_note, r.decided_at = "approved", body.catalog_product_id, body.note, _now()
    db.commit()
    db.refresh(r)
    return _req_out(r)


@app.post("/admin/product-requests/{rid}/reject")
def admin_request_reject(rid: int, body: AdminNoteIn, db: Session = Depends(get_db), _=Depends(require_admin)):
    r = db.get(ProductRequest, rid)
    if not r:
        raise HTTPException(404, "درخواست پیدا نشد")
    r.status, r.admin_note, r.decided_at = "rejected", body.note, _now()
    db.commit()
    db.refresh(r)
    return _req_out(r)


# ---------------------------------------------------------------- events from the core
class EventIn(BaseModel):
    event_id: str = Field(min_length=8, max_length=64)
    type: str = Field(max_length=64)
    occurred_at: str | None = None
    sequence: int = 0
    data: dict = Field(default_factory=dict)


@app.post("/internal/events")
def intake(ev: EventIn, db: Session = Depends(get_db)):
    if db.get(ProcessedEvent, ev.event_id):
        return {"ok": True, "duplicate": True}
    applied = False
    if ev.type == "suborder.upsert":
        applied = upsert_suborder(db, ev.data) is not None
    elif ev.type == "return.upsert":
        from app.delivery_api import upsert_return
        applied = upsert_return(db, ev.data) is not None
    elif ev.type == "vendor_score.upsert":
        applied = apply_score_snapshot(db, ev.sequence, ev.data)
    elif ev.type == "wholesale_access.upsert":
        applied = apply_wholesale_snapshot(db, ev.sequence, ev.data)
    db.add(ProcessedEvent(event_id=ev.event_id, event_type=ev.type))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return {"ok": True, "duplicate": True}
    return {"ok": True, "applied": applied}


# Phase 2a onboarding / KYC routes (import last: the module reuses helpers defined above).
from app.onboarding import doc_out, router as onboarding_router  # noqa: E402
from app.notify_api import router as notify_router  # noqa: E402

from app.delivery_api import router as delivery_router  # noqa: E402
from app.finance_api import router as finance_router  # noqa: E402  (Phase 3b)

app.include_router(onboarding_router)
app.include_router(notify_router)
app.include_router(delivery_router)
app.include_router(finance_router)

from app.wholesale_requests import apply_snapshot as apply_wholesale_snapshot, router as wholesale_requests_router  # noqa: E402

app.include_router(wholesale_requests_router)

from app.rating_api import apply_snapshot as apply_score_snapshot, router as rating_router  # noqa: E402

app.include_router(rating_router)

from app.club_api import router as club_router  # noqa: E402

app.include_router(club_router)

