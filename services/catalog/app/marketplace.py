"""Marketplace core for the catalog service (Phase 0).

Model B: one reference Product, many vendor Offers. Vendor #1 (kind=platform) is the
operator's own warehouse. Everything here is vertical-agnostic; brand names come from config.

Public:   GET /vendors, GET /vendors/{slug}, GET /products/{id}/offers
Vendor:   GET /vendor/me                       (role=vendor, owner of an active vendor)
Admin:    GET/POST /admin/vendors, PATCH /admin/vendors/{id}, GET /admin/products/{id}/offers
Internal: GET /internal/products/{id}/offers   (orders service: resolve vendor per line)
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import re
from typing import Any, Literal

import secrets

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy import event, inspect, select, update
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.models import AuditLog, Offer, Product, PromotedPlacement, SiteContent, Vendor
from app.security import require_admin, require_roles
from app.roles import VENDOR
from app.wholesale import Channel, PackUnit, TierIn, channel_offer, enabled, has_offer, replace_tiers, require_enabled, tier_price

# Delivery modes only (who moves the goods). Wholesale is a sales channel / pricing model, kept on
# offers as sale_mode + min_order_qty; quantity price tiers come in Phase 2 (docs/architecture.md §6b).
# Phase 2b: four modes (app.delivery). Phase 0/1 names are mapped on input (norm_mode).
from app.delivery import MODES as FULFILLMENT_MODES, clean_modes, public_delivery, read_modes  # noqa: E402
SALE_MODES = ("retail", "wholesale", "both")
VENDOR_STATUSES = ("pending", "active", "suspended")

router = APIRouter()


# ---------------------------------------------------------------- helpers
def _modes(raw: str | None, kind: str | None = None) -> list[str]:
    return read_modes(raw, kind)


def _clean_modes(modes: list[str] | None, vendor: Vendor | None = None) -> list[str]:
    return clean_modes(modes, vendor)


def ensure_platform_vendor(db: Session) -> Vendor:
    """Idempotent: Vendor #1 = the platform's own warehouse (name/slug from config)."""
    v = db.get(Vendor, settings.platform_vendor_id)
    if v is None:
        v = Vendor(
            id=settings.platform_vendor_id,
            slug=settings.platform_vendor_slug,
            name_fa=settings.platform_vendor_name_fa,
            kind="platform",
            status="active",
            fulfillment_modes_json=json.dumps(["platform_warehouse"]),
        )
        db.add(v)
        db.flush()
    return v


def ensure_platform_offers(db: Session) -> int:
    """Give every product without a platform offer a mirroring one. Returns rows created."""
    ensure_platform_vendor(db)
    have = {pid for (pid,) in db.query(Offer.product_id).filter(Offer.vendor_id == settings.platform_vendor_id)}
    n = 0
    for (pid,) in db.query(Product.id).all():
        if pid not in have:
            db.add(Offer(product_id=pid, vendor_id=settings.platform_vendor_id, mirrors_product=True))
            n += 1
    if n:
        db.flush()
    return n


@event.listens_for(Session, "before_flush")
def _auto_platform_offer(session: Session, flush_context, instances) -> None:  # noqa: ARG001
    """Every new reference product is sold by the platform vendor by default (Phase 0)."""
    for obj in list(session.new):
        if isinstance(obj, Product) and not any(o.vendor_id == settings.platform_vendor_id for o in obj.offers):
            obj.offers.append(Offer(vendor_id=settings.platform_vendor_id, mirrors_product=True))


def effective(offer: Offer, product: Product | None = None) -> dict[str, Any]:
    """Price/stock as the storefront and orders service should see them."""
    p = product or offer.product
    if offer.mirrors_product and p is not None:
        price, stock, reserved = int(p.price_toman or 0), int(p.stock or 0), int(p.reserved or 0)
    else:
        price, stock, reserved = int(offer.price_toman or 0), int(offer.stock or 0), int(offer.reserved or 0)
    return {"price_toman": price, "stock": stock, "reserved": reserved}


def _offer_modes(offer: Offer) -> list[str]:
    kind = offer.vendor.kind if offer.vendor else None
    vmodes = _modes(offer.vendor.fulfillment_modes_json, kind) if offer.vendor else []
    own = [m for m in _modes(offer.fulfillment_modes_json, kind) if not vmodes or m in vmodes]
    return own or vmodes


def vendor_brief(v: Vendor, *, pickup_active: bool = False) -> dict[str, Any]:
    """Public vendor identity on an offer: name, city, logo only (no contact details)."""
    full = vendor_out(v, include_wholesale=False, pickup_active=pickup_active)
    return {k: full[k] for k in ("id", "slug", "name_fa", "kind", "city", "logo_url", "is_platform_store", "delivery",
        "rating_score", "rating_is_new", "rating_on_time_pct", "rating_reviews_n", "sales_n_bucket", "active_since",
        "club_badge_fa", "club_tier_code", "club_member_prices_enabled")}


def _channel_price(offer: Offer, channel: Channel) -> int | None:
    if channel == "retail":
        return effective(offer)["price_toman"]
    if offer.vendor.wholesale_price_visibility != "everyone":
        return None
    return tier_price(offer, offer.min_order_qty)


def _channel_stock(offer: Offer, channel: Channel) -> int:
    eff = effective(offer)
    available = max(0, eff["stock"] - eff["reserved"])
    return available // offer.units_per_pack if channel == "wholesale" else available


def offer_public(offer: Offer, channel: Channel = "retail", *, pickup_active: bool = False) -> dict[str, Any]:
    return {
        "id": offer.id,
        "product_id": offer.product_id,
        "vendor": vendor_brief(offer.vendor, pickup_active=pickup_active),
        "price_toman": _channel_price(offer, channel),
        "member_price_toman": (offer.member_price_toman if offer.vendor and offer.vendor.club_member_prices_enabled else None),
        "in_stock": _channel_stock(offer, channel) >= (offer.min_order_qty if channel == "wholesale" else 1),
        "sale_mode": offer.sale_mode,
        "min_order_qty": int(offer.min_order_qty or 1),
        "fulfillment_modes": [m for m in _offer_modes(offer) if pickup_active or m != "in_person_pickup"],
    }


def offer_internal(offer: Offer) -> dict[str, Any]:
    d = offer_public(offer, pickup_active=True)
    d["category_id"] = (offer.product.subcategory.category_id
                         if offer.product is not None and offer.product.subcategory is not None else None)
    d.update(effective(offer))
    d["member_price_toman"] = offer.member_price_toman
    d["vendor_id"] = offer.vendor_id
    d["mirrors_product"] = bool(offer.mirrors_product)
    d["is_active"] = bool(offer.is_active)
    d.update(pack_unit=offer.pack_unit, units_per_pack=offer.units_per_pack,
             pack_weight_grams=offer.pack_weight_grams,
             wholesale_suspended=bool(offer.vendor.wholesale_suspended),
             wholesale_min_order_toman=offer.vendor.wholesale_min_order_toman,
             wholesale_price_visibility=offer.vendor.wholesale_price_visibility,
             tiers=[{"min_qty": row.min_qty, "price_toman": row.price_toman}
                    for row in offer.tiers if row.channel == "wholesale"])
    return d


def offer_summary(db: Session, product_ids: list[int], channel: Channel = "retail") -> dict[int, dict[str, int]]:
    """Listing overlay (Phase 1): per product, the buy-box price (cheapest in-stock sellable offer,
    else cheapest), total available units across sellers and the number of sellers."""
    ids = [int(i) for i in product_ids if i is not None]
    if not ids:
        return {}
    rows = (
        db.query(Offer).join(Vendor)
        .filter(Offer.product_id.in_(ids), Offer.is_active.is_(True), Vendor.status == "active",
                Vendor.wallet_hidden.is_(False), channel_offer(channel))
        .all()
    )
    by: dict[int, list[Offer]] = {}
    for o in rows:
        by.setdefault(o.product_id, []).append(o)
    out: dict[int, dict[str, int]] = {}
    for pid, offers in by.items():
        avail = [_channel_stock(o, channel) for o in offers]
        if channel == "wholesale":
            avail = [stock if stock >= o.min_order_qty else 0 for o, stock in zip(offers, avail)]
        prices = [_channel_price(o, channel) for o in offers]
        priced = [(a <= 0, price) for price, a in zip(prices, avail) if price and price > 0]
        best = min(priced)[1] if priced else 0
        out[pid] = {"price_toman": best, "available": sum(avail), "seller_count": len(offers)}
    return out


def sellable_in_stock_clause(channel: Channel = "retail"):
    return has_offer(channel, in_stock=True)

def _sellable(db: Session, product_id: int, channel: Channel = "retail") -> list[Offer]:
    rows = (
        db.query(Offer).join(Vendor)
        .filter(Offer.product_id == product_id, Offer.is_active.is_(True), Vendor.status == "active",
                Vendor.wallet_hidden.is_(False), channel_offer(channel))
        .all()
    )
    # Rank by the price the caller can see. Private wholesale prices must not affect public ordering.
    def rank(offer: Offer):
        minimum = offer.min_order_qty if channel == "wholesale" else 1
        price = _channel_price(offer, channel)
        return (_channel_stock(offer, channel) < minimum, price or float("inf"), -(offer.vendor.rating_score or 0), offer.id)

    return sorted(rows, key=rank)


def default_offer(db: Session, product_id: int, channel: Channel = "retail") -> Offer | None:
    rows = _sellable(db, product_id, channel)
    return rows[0] if rows else None


def vendor_out(v: Vendor, *, private: bool = False, include_wholesale: bool = True, pickup_active: bool = False) -> dict[str, Any]:
    d = {
        "id": v.id, "slug": v.slug, "name_fa": v.name_fa, "kind": v.kind,
        "fulfillment_modes": _modes(v.fulfillment_modes_json, v.kind),
        "returns_policy_fa": v.returns_policy_fa or "",
        "delivery": public_delivery(v),
        "is_platform_store": bool(v.is_platform_store),
        "rating_score": None if v.rating_is_new else v.rating_score,
        "rating_is_new": bool(v.rating_is_new),
        "rating_on_time_pct": None if v.rating_is_new else v.rating_on_time_pct,
        "rating_reviews_n": v.rating_reviews_n if not v.rating_is_new else 0,
        "sales_n_bucket": v.sales_n_bucket,
        "active_since": v.rating_active_since,
        "club_badge_fa": v.club_badge_fa or "",
        "club_tier_code": v.club_tier_code or "",
        "club_member_prices_enabled": bool(v.club_member_prices_enabled),

    }
    # Phase 1: public city / pickup point (set by the vendor service on approval).
    try:
        contact = json.loads(v.contact_json or "{}")
    except ValueError:
        contact = {}
    d["city"] = str(contact.get("city") or "")
    d["pickup_address"] = str(contact.get("pickup_address") or "")
    # Phase 2a: public logo copied here by the vendor service (catalog media), so the storefront
    # never depends on the vendor ecosystem being up.
    logo = str(contact.get("logo_url") or "")
    d["logo_url"] = logo if logo.startswith("/media/") else None
    if include_wholesale and enabled() and not v.wholesale_suspended:
        d["has_wholesale"] = any(o.is_active and o.sale_mode in ("wholesale", "both") for o in v.offers)
        if d["has_wholesale"]:
            d["wholesale_conditions_fa"] = "حداقل تعداد و شرایط خرید به پیشنهاد بستگی دارد."
    if private:
        d.update({
            "status": v.status, "owner_user_id": v.owner_user_id,
            "wallet_hidden": bool(v.wallet_hidden),
            "wholesale_enabled": enabled(),
            "wholesale_suspended": v.wholesale_suspended,
            "wholesale_suspended_reason": v.wholesale_suspended_reason,
            "wholesale_buyers_count": 0,
            "commission_percent": float(v.commission_percent or 0),
            "contact": json.loads(v.contact_json or "{}"),
            "is_platform_store": v.is_platform_store,
            "platform_fulfilment_allowed": bool(v.platform_fulfilment_allowed),
            "created_at": v.created_at.isoformat() if v.created_at else None,
        })
    if not private and not pickup_active:
        from app.pickup_content import public_copy
        d["fulfillment_modes"] = [m for m in d["fulfillment_modes"] if m != "in_person_pickup"]
        d["pickup_address"] = ""
        d["delivery"] = {key: value for key, value in d["delivery"].items() if key != "in_person_pickup"}
        d = public_copy(d, False)
    return d


# ---------------------------------------------------------------- public
@router.get("/vendors")
def list_vendors(db: Session = Depends(get_db)):
    from app.pickup_content import pickup_available
    rows = db.query(Vendor).filter(Vendor.status == "active", Vendor.wallet_hidden.is_(False)).order_by(Vendor.id).all()
    active = pickup_available()
    return [vendor_out(v, pickup_active=active) for v in rows]


@router.get("/vendors/{slug}")
def get_vendor(slug: str, db: Session = Depends(get_db)):
    from app.pickup_content import pickup_available
    v = db.query(Vendor).filter(Vendor.slug == slug, Vendor.status == "active",
                                Vendor.wallet_hidden.is_(False)).first()
    if not v:
        raise HTTPException(404, "فروشنده پیدا نشد")
    return vendor_out(v, pickup_active=pickup_available())


@router.get("/products/{product_id}/offers")
def product_offers(product_id: int, db: Session = Depends(get_db), channel: Channel = "retail"):
    from app.pickup_content import pickup_available
    p = db.get(Product, product_id)
    if not p or p.deleted_at or not p.is_active:
        raise HTTPException(404, "محصول پیدا نشد")
    if channel == "wholesale" and not enabled():
        return []
    active = pickup_available()
    return [offer_public(o, channel, pickup_active=active) for o in _sellable(db, product_id, channel)]


# ---------------------------------------------------------------- vendor (own data only)
@router.get("/vendor/me")
def vendor_me(payload: dict = Depends(require_roles(VENDOR)), db: Session = Depends(get_db)):
    uid = int(payload["sub"])
    v = db.query(Vendor).filter(Vendor.owner_user_id == uid).first()
    if not v:
        raise HTTPException(404, detail={"message_fa": "فروشگاهی برای این حساب ثبت نشده است", "code": "no_vendor"})
    offers = db.query(Offer).filter(Offer.vendor_id == v.id).order_by(Offer.id).all()
    return {"vendor": vendor_out(v, private=True), "offers": [offer_internal(o) for o in offers]}


# ---------------------------------------------------------------- admin
class VendorIn(BaseModel):
    slug: str = Field(min_length=2, max_length=64)
    name_fa: str = Field(min_length=1, max_length=255)
    owner_user_id: int | None = None
    status: str = "pending"
    fulfillment_modes: list[str] = Field(default_factory=lambda: ["vendor_direct"])
    returns_policy_fa: str = ""
    commission_percent: float = 0.0
    contact: dict = Field(default_factory=dict)


class VendorPatch(BaseModel):
    is_platform_store: bool | None = None
    platform_fulfilment_allowed: bool | None = None
    name_fa: str | None = None
    owner_user_id: int | None = None
    status: str | None = None
    fulfillment_modes: list[str] | None = None
    returns_policy_fa: str | None = None
    commission_percent: float | None = None
    contact: dict | None = None


_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]*$")


@router.get("/admin/vendors")
def admin_list_vendors(db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    return [vendor_out(v, private=True) for v in db.query(Vendor).order_by(Vendor.id).all()]


@router.post("/admin/vendors")
def admin_create_vendor(body: VendorIn, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    if not _SLUG.match(body.slug):
        raise HTTPException(422, detail={"message_fa": "شناسه فروشنده فقط حروف کوچک لاتین، عدد و خط تیره", "code": "bad_slug"})
    if body.status not in VENDOR_STATUSES:
        raise HTTPException(422, detail={"message_fa": "وضعیت نامعتبر", "code": "bad_status"})
    if db.query(Vendor).filter(Vendor.slug == body.slug).first():
        raise HTTPException(409, detail={"message_fa": "این شناسه قبلاً ثبت شده", "code": "slug_taken"})
    v = Vendor(
        slug=body.slug, name_fa=body.name_fa, owner_user_id=body.owner_user_id, kind="third_party",
        status=body.status, fulfillment_modes_json=json.dumps(_clean_modes(body.fulfillment_modes)),
        returns_policy_fa=body.returns_policy_fa, commission_percent=body.commission_percent,
        contact_json=json.dumps(body.contact, ensure_ascii=False),
    )
    db.add(v)
    db.commit()
    db.refresh(v)
    return vendor_out(v, private=True)


@router.patch("/admin/vendors/{vendor_id}")
def admin_patch_vendor(
    vendor_id: int,
    body: VendorPatch,
    request: Request,
    db: Session = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    v = db.get(Vendor, vendor_id, with_for_update=body.is_platform_store is not None)
    if not v:
        raise HTTPException(404, "فروشنده پیدا نشد")
    data = body.model_dump(exclude_unset=True)
    if "status" in data:
        if data["status"] not in VENDOR_STATUSES:
            raise HTTPException(422, detail={"message_fa": "وضعیت نامعتبر", "code": "bad_status"})
        if v.kind == "platform" and data["status"] != "active":
            raise HTTPException(409, detail={"message_fa": "فروشندهٔ پلتفرم را نمی‌توان غیرفعال کرد", "code": "platform_vendor"})
        v.status = data["status"]
    if data.get("platform_fulfilment_allowed") is not None and v.kind != "platform":
        v.platform_fulfilment_allowed = bool(data["platform_fulfilment_allowed"])
        if not v.platform_fulfilment_allowed:
            drop_mode(db, v, "platform_fulfilment")
    if "fulfillment_modes" in data:
        v.fulfillment_modes_json = json.dumps(_clean_modes(data["fulfillment_modes"], v))
    if "contact" in data:
        v.contact_json = json.dumps(data["contact"] or {}, ensure_ascii=False)
    for k in ("name_fa", "owner_user_id", "returns_policy_fa", "commission_percent"):
        if k in data:
            setattr(v, k, data[k])
    if body.is_platform_store is not None and body.is_platform_store != v.is_platform_store:
        db.add(AuditLog(
            actor_user_id=int(admin["sub"]),
            actor_email=str(admin.get("email") or ""),
            action="set_platform_store",
            entity_type="vendor",
            entity_id=str(v.id),
            before_json=json.dumps({"is_platform_store": v.is_platform_store}),
            after_json=json.dumps({"is_platform_store": body.is_platform_store}),
            ip=request.client.host if request.client else "",
        ))
        v.is_platform_store = body.is_platform_store
    db.commit()
    db.refresh(v)
    return vendor_out(v, private=True)


@router.get("/admin/products/{product_id}/offers")
def admin_product_offers(product_id: int, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    rows = db.query(Offer).filter(Offer.product_id == product_id).order_by(Offer.id).all()
    return [offer_internal(o) for o in rows]


# ---------------------------------------------------------------- internal (service-to-service)
@router.get("/internal/products/{product_id}/offers")
def internal_product_offers(product_id: int, db: Session = Depends(get_db)):
    return [offer_internal(o) for o in db.query(Offer).filter(Offer.product_id == product_id).order_by(Offer.id).all()]


# ================================================================ Phase 1: vendor ecosystem APIs
# The vendor service (separate deploy unit, own DB) owns onboarding. It calls these internal routes
# with X-Internal-Token; catalog keeps the public vendor projection and the offers (price/stock).
SALE_MODE_ALIASES = {"retail_only": "retail", "wholesale_only": "wholesale", "both": "both",
                     "retail": "retail", "wholesale": "wholesale"}


def _sale_mode(v: str | None) -> str:
    m = SALE_MODE_ALIASES.get((v or "retail").strip().lower())
    if not m:
        raise HTTPException(422, detail={"message_fa": "نوع فروش نامعتبر", "code": "bad_sale_mode"})
    return m


def _product_brief(p: Product | None) -> dict[str, Any]:
    if p is None:
        return {}
    return {"id": p.id, "sku": p.sku, "name_fa": p.name_fa, "slug": p.slug, "image_path": p.image_path,
            "is_active": bool(p.is_active) and not p.deleted_at}


def offer_vendor_view(o: Offer) -> dict[str, Any]:
    d = offer_internal(o)
    first = tier_price(o, o.min_order_qty)
    if o.sale_mode == "both" and first and first > o.price_toman * o.units_per_pack:
        d["warning_fa"] = "قیمت عمدهٔ هر بسته از قیمت خرده بیشتر است"
    d["product"] = _product_brief(o.product)
    d["weight_grams"] = o.weight_grams
    d["product_weight_grams"] = o.product.weight_grams if o.product is not None else None
    d["fulfillment_modes_own"] = _modes(o.fulfillment_modes_json, o.vendor.kind if o.vendor else None)
    return d


class InternalVendorIn(BaseModel):
    slug: str = Field(min_length=2, max_length=64)
    name_fa: str = Field(min_length=1, max_length=255)
    owner_user_id: int | None = None
    status: str = "active"
    fulfillment_modes: list[str] = Field(default_factory=lambda: ["vendor_direct"])
    returns_policy_fa: str = ""
    contact: dict = Field(default_factory=dict)
    delivery: dict | None = None  # Phase 2b terms snapshot (app.delivery.clean_delivery)


class InternalVendorPatch(BaseModel):
    name_fa: str | None = None
    status: str | None = None
    wallet_hidden: bool | None = None
    fulfillment_modes: list[str] | None = None
    returns_policy_fa: str | None = None
    contact: dict | None = None
    delivery: dict | None = None


def _contact(v: Vendor) -> dict:
    try:
        c = json.loads(v.contact_json or "{}")
    except ValueError:
        c = {}
    return c if isinstance(c, dict) else {}


def _keep_logo(v: Vendor, contact: dict) -> dict:
    """The logo is managed by PUT/DELETE .../logo only; a profile sync must not drop it."""
    contact = {k: val for k, val in contact.items() if k != "logo_url"}
    old = _contact(v).get("logo_url") if v.contact_json else None
    if old:
        contact["logo_url"] = old
    return contact


@router.put("/internal/vendors/{vendor_id}/logo")
async def internal_vendor_logo(vendor_id: int, file: UploadFile = File(...), db: Session = Depends(get_db)):
    from app.media import save_upload, unlink_media
    v = db.get(Vendor, vendor_id)
    if not v or v.kind == "platform":
        raise HTTPException(404, "فروشنده پیدا نشد")
    url = await save_upload(file, f"vendor-{v.id}-{secrets.token_hex(6)}")
    c = _contact(v)
    unlink_media(c.get("logo_url"))
    c["logo_url"] = url
    v.contact_json = json.dumps(c, ensure_ascii=False)
    db.commit()
    return {"logo_url": url}


@router.delete("/internal/vendors/{vendor_id}/logo")
def internal_vendor_logo_delete(vendor_id: int, db: Session = Depends(get_db)):
    from app.media import unlink_media
    v = db.get(Vendor, vendor_id)
    if not v or v.kind == "platform":
        raise HTTPException(404, "فروشنده پیدا نشد")
    c = _contact(v)
    unlink_media(c.pop("logo_url", None))
    v.contact_json = json.dumps(c, ensure_ascii=False)
    db.commit()
    return {"logo_url": None}


@router.post("/internal/vendors")
def internal_upsert_vendor(body: InternalVendorIn, db: Session = Depends(get_db)):
    """Create or update the catalog vendor for an approved vendor-service application (by slug)."""
    if not _SLUG.match(body.slug):
        raise HTTPException(422, detail={"message_fa": "شناسه فروشنده نامعتبر", "code": "bad_slug"})
    if body.status not in VENDOR_STATUSES:
        raise HTTPException(422, detail={"message_fa": "وضعیت نامعتبر", "code": "bad_status"})
    v = db.query(Vendor).filter(Vendor.slug == body.slug).first()
    if v is not None and v.kind == "platform":
        raise HTTPException(409, detail={"message_fa": "این شناسه رزرو است", "code": "slug_taken"})
    if v is None:
        v = Vendor(slug=body.slug, kind="third_party")
        db.add(v)
    v.name_fa = body.name_fa
    v.owner_user_id = body.owner_user_id
    v.status = body.status
    v.fulfillment_modes_json = json.dumps(_clean_modes(body.fulfillment_modes, v))
    if body.delivery is not None:
        from app.delivery import clean_delivery
        v.delivery_json = json.dumps(clean_delivery(body.delivery), ensure_ascii=False)
    v.returns_policy_fa = body.returns_policy_fa
    v.contact_json = json.dumps(_keep_logo(v, body.contact or {}), ensure_ascii=False)
    db.commit()
    db.refresh(v)
    return vendor_out(v, private=True)


@router.patch("/internal/vendors/{vendor_id}")
def internal_patch_vendor(vendor_id: int, body: InternalVendorPatch, db: Session = Depends(get_db)):
    v = db.get(Vendor, vendor_id)
    if not v or v.kind == "platform":
        raise HTTPException(404, "فروشنده پیدا نشد")
    data = body.model_dump(exclude_unset=True)
    if "status" in data:
        if data["status"] not in VENDOR_STATUSES:
            raise HTTPException(422, detail={"message_fa": "وضعیت نامعتبر", "code": "bad_status"})
        v.status = data["status"]
    if "wallet_hidden" in data:
        v.wallet_hidden = bool(data["wallet_hidden"])
    if "fulfillment_modes" in data:
        v.fulfillment_modes_json = json.dumps(_clean_modes(data["fulfillment_modes"], v))
    if data.get("delivery") is not None:
        from app.delivery import clean_delivery
        v.delivery_json = json.dumps(clean_delivery(data["delivery"]), ensure_ascii=False)
    if "contact" in data:
        v.contact_json = json.dumps(_keep_logo(v, data["contact"] or {}), ensure_ascii=False)
    for k in ("name_fa", "returns_policy_fa"):
        if k in data and data[k] is not None:
            setattr(v, k, data[k])
    db.commit()
    db.refresh(v)
    return vendor_out(v, private=True)


class OfferIn(BaseModel):
    product_id: int
    price_toman: int | None = Field(default=None, gt=0)
    member_price_toman: int | None = Field(default=None, ge=0)
    pack_unit: PackUnit = "piece"
    units_per_pack: int = Field(default=1, ge=1, le=10_000)
    min_order_qty: int = Field(default=1, ge=1)
    tiers: list[TierIn] = Field(default_factory=list)
    pack_weight_grams: int | None = Field(default=None, ge=1, le=1_000_000)
    stock: int = Field(ge=0, default=0)
    fulfillment_modes: list[str] = Field(default_factory=list)
    is_active: bool = True
    sale_mode: str = "retail"
    weight_grams: int | None = Field(default=None, ge=1, le=1_000_000)


class OfferPatch(BaseModel):
    pack_unit: PackUnit | None = None
    units_per_pack: int | None = Field(default=None, ge=1, le=10_000)
    min_order_qty: int | None = Field(default=None, ge=1)
    tiers: list[TierIn] | None = None
    pack_weight_grams: int | None = Field(default=None, ge=1, le=1_000_000)
    price_toman: int | None = Field(default=None, gt=0)
    member_price_toman: int | None = Field(default=None, ge=0)
    stock: int | None = Field(default=None, ge=0)
    fulfillment_modes: list[str] | None = None
    is_active: bool | None = None
    sale_mode: str | None = None
    weight_grams: int | None = Field(default=None, ge=1, le=1_000_000)


def _apply_wholesale_offer(o: Offer, vendor: Vendor, tiers: list[TierIn] | None) -> None:
    if o.sale_mode == "retail":
        o.tiers = []
        if not o.price_toman:
            raise HTTPException(422, {"code": "retail_price_required", "message_fa": "قیمت خرده را وارد کنید"})
        return
    require_enabled()
    if vendor.wholesale_suspended:
        raise HTTPException(422, {"code": "wholesale_suspended", "message_fa": "فروش عمدهٔ این فروشگاه مسدود است"})
    if tiers is None:
        tiers = [TierIn(min_qty=row.min_qty, price_toman=row.price_toman) for row in o.tiers if row.channel == "wholesale"]
    replace_tiers(o, tiers)
    if o.sale_mode == "wholesale":
        o.price_toman = max(1, (tiers[0].price_toman + o.units_per_pack // 2) // o.units_per_pack)
    elif not o.price_toman:
        raise HTTPException(422, {"code": "retail_price_required", "message_fa": "قیمت خرده را وارد کنید"})


def _vendor_or_404(db: Session, vendor_id: int) -> Vendor:
    v = db.get(Vendor, vendor_id)
    if not v or v.kind == "platform":
        raise HTTPException(404, "فروشنده پیدا نشد")
    return v


def _check_offer_modes(v: Vendor, modes: list[str]) -> list[str]:
    modes = _clean_modes(modes, v)
    allowed = _modes(v.fulfillment_modes_json, v.kind)
    bad = [m for m in modes if allowed and m not in allowed]
    if bad:
        raise HTTPException(422, detail={"message_fa": "این روش تحویل برای فروشگاه شما فعال نیست", "code": "mode_not_allowed"})
    return modes


@router.get("/internal/vendors/{vendor_id}/offers")
def internal_vendor_offers(vendor_id: int, db: Session = Depends(get_db)):
    _vendor_or_404(db, vendor_id)
    rows = db.query(Offer).filter(Offer.vendor_id == vendor_id).order_by(Offer.id.desc()).all()
    return [offer_vendor_view(o) for o in rows]


@router.post("/internal/club/vendor-tier-status")
def internal_club_vendor_tier_status(body: dict, db: Session = Depends(get_db)):
    rows = body.get("vendors") if isinstance(body, dict) else None
    if not isinstance(rows, list) or len(rows) > 5000:
        raise HTTPException(422, detail={"code": "invalid_vendor_status_batch"})
    db.query(Vendor).update({Vendor.club_tier_code: "", Vendor.club_badge_fa: ""}, synchronize_session=False)
    updated = 0
    for data in rows:
        if not isinstance(data, dict):
            continue
        try:
            vendor_id = int(data.get("vendor_id") or 0)
        except (TypeError, ValueError):
            continue
        vendor = db.get(Vendor, vendor_id)
        if vendor is None:
            continue
        vendor.club_tier_code = str(data.get("tier_code") or "")[:32]
        vendor.club_badge_fa = str(data.get("badge_fa") or "")[:80]
        updated += 1
    db.commit()
    return {"updated": updated}


@router.post("/internal/club/vendor-member-prices")
def internal_club_vendor_member_prices(body: dict, db: Session = Depends(get_db)):
    raw = body.get("vendors") if isinstance(body, dict) else None
    if not isinstance(raw, list) or len(raw) > 5000:
        raise HTTPException(422, detail={"code": "invalid_vendor_member_price_batch"})
    active_ids = set()
    for data in raw:
        if not isinstance(data, dict):
            continue
        try:
            vendor_id = int(data.get("vendor_id") or 0)
        except (TypeError, ValueError):
            continue
        if vendor_id > 0 and bool(data.get("enabled")):
            active_ids.add(vendor_id)
    for vendor in db.query(Vendor).all():
        vendor.club_member_prices_enabled = vendor.id in active_ids
    db.commit()
    return {"enabled_vendors": len(active_ids)}


@router.put("/internal/promotions")
def internal_replace_promotions(body: dict, db: Session = Depends(get_db)):
    rows = body.get("placements") if isinstance(body, dict) else None
    if not isinstance(rows, list) or len(rows) > 5000:
        raise HTTPException(422, detail={"code": "invalid_promotions"})
    prepared = []
    for item in rows:
        if not isinstance(item, dict):
            continue
        try:
            row = PromotedPlacement(id=int(item["id"]), vendor_id=int(item["vendor_id"]),
                product_id=int(item["product_id"]) if item.get("product_id") is not None else None,
                offer_id=int(item["offer_id"]) if item.get("offer_id") is not None else None,
                placement=str(item["placement"]), category_id=int(item["category_id"]) if item.get("category_id") is not None else None,
                source=str(item["source"]), starts_at=datetime.fromisoformat(item["starts_at"]) if item.get("starts_at") else None,
                ends_at=datetime.fromisoformat(item["ends_at"]) if item.get("ends_at") else None, status=str(item.get("status") or "inactive"))
        except (KeyError, TypeError, ValueError) as exc:
            raise HTTPException(422, detail={"code": "invalid_promotion_row"}) from exc
        if (row.placement not in ("home", "category") or row.source not in ("tier", "plan", "admin")
                or row.status != "active" or (row.product_id is None) == (row.offer_id is None)
                or (row.placement == "category" and row.category_id is None)):
            raise HTTPException(422, detail={"code": "invalid_promotion_row"})
        prepared.append(row)
    db.query(PromotedPlacement).delete(synchronize_session=False)
    db.add_all(prepared)
    db.commit()
    return {"replaced": len(prepared)}


@router.get("/promotions")
def public_promotions(placement: str | None = None, category_id: int | None = None, db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    query = db.query(PromotedPlacement).filter(PromotedPlacement.status == "active",
        (PromotedPlacement.starts_at.is_(None) | (PromotedPlacement.starts_at <= now)),
        (PromotedPlacement.ends_at.is_(None) | (PromotedPlacement.ends_at > now)))
    if placement:
        query = query.filter(PromotedPlacement.placement == placement)
    if category_id is not None:
        query = query.filter(PromotedPlacement.category_id == category_id)
    return [{"id": row.id, "vendor_id": row.vendor_id, "product_id": row.product_id, "offer_id": row.offer_id,
        "placement": row.placement, "category_id": row.category_id, "source": row.source}
        for row in query.order_by(PromotedPlacement.id).limit(500).all()]


@router.post("/internal/vendors/{vendor_id}/offers")
def internal_create_offer(vendor_id: int, body: OfferIn, db: Session = Depends(get_db)):
    v = _vendor_or_404(db, vendor_id)
    db.refresh(v, with_for_update=True)
    p = db.get(Product, body.product_id)
    if not p or p.deleted_at:
        raise HTTPException(404, detail={"message_fa": "کالای مرجع پیدا نشد", "code": "product_not_found"})
    if db.query(Offer).filter(Offer.product_id == p.id, Offer.vendor_id == v.id).first():
        raise HTTPException(409, detail={"message_fa": "برای این کالا قبلاً پیشنهاد ثبت کرده‌اید", "code": "offer_exists"})
    o = Offer(product=p, vendor=v, price_toman=body.price_toman or 0, stock=body.stock, reserved=0,
              mirrors_product=False, sale_mode=_sale_mode(body.sale_mode), min_order_qty=body.min_order_qty,
              pack_unit=body.pack_unit, units_per_pack=body.units_per_pack, pack_weight_grams=body.pack_weight_grams,
              fulfillment_modes_json=json.dumps(_check_offer_modes(v, body.fulfillment_modes)), is_active=body.is_active,
              weight_grams=body.weight_grams)
    if body.member_price_toman is not None and body.member_price_toman > int(body.price_toman or 0):
        raise HTTPException(422, {"code": "member_price_above_offer", "message_fa": "قیمت اعضا نمی‌تواند از قیمت پیشنهاد بیشتر باشد"})
    o.member_price_toman = body.member_price_toman
    if {"pack_unit", "units_per_pack", "min_order_qty", "pack_weight_grams", "tiers"}.intersection(body.model_fields_set):
        require_enabled()
    _apply_wholesale_offer(o, v, body.tiers if o.sale_mode != "retail" else None)
    db.add(o)
    db.commit()
    db.refresh(o)
    return offer_vendor_view(o)


@router.patch("/internal/vendors/{vendor_id}/offers/{offer_id}")
def internal_patch_offer(vendor_id: int, offer_id: int, body: OfferPatch, db: Session = Depends(get_db)):
    v = _vendor_or_404(db, vendor_id)
    db.refresh(v, with_for_update=True)
    o = db.get(Offer, offer_id, with_for_update=True)
    if not o or o.vendor_id != v.id:
        raise HTTPException(404, "پیشنهاد پیدا نشد")
    data = body.model_dump(exclude_unset=True)
    new_mode = _sale_mode(body.sale_mode) if body.sale_mode is not None else o.sale_mode
    if o.sale_mode == "wholesale" and new_mode != "wholesale" and body.price_toman is None:
        raise HTTPException(422, {"code": "retail_price_required", "message_fa": "قیمت خردهٔ جدید را وارد کنید"})
    if data.get("stock") is not None:
        if int(data["stock"]) < int(o.reserved or 0):
            raise HTTPException(409, detail={"message_fa": "موجودی نمی‌تواند از مقدار رزروشده کمتر باشد", "code": "below_reserved"})
        o.stock = int(data["stock"])
    if data.get("price_toman") is not None:
        o.price_toman = int(data["price_toman"])
    if "member_price_toman" in data:
        member_price = data["member_price_toman"]
        if member_price is not None and member_price > int(data.get("price_toman") or o.price_toman or 0):
            raise HTTPException(422, {"code": "member_price_above_offer", "message_fa": "قیمت اعضا نمی‌تواند از قیمت پیشنهاد بیشتر باشد"})
        o.member_price_toman = member_price
    if data.get("fulfillment_modes") is not None:
        o.fulfillment_modes_json = json.dumps(_check_offer_modes(v, data["fulfillment_modes"]))
    if data.get("is_active") is not None:
        o.is_active = bool(data["is_active"])
    o.sale_mode = new_mode
    if "weight_grams" in data:  # explicit null clears it (falls back to the product's weight)
        o.weight_grams = data["weight_grams"]
    pack_fields = {"pack_unit", "units_per_pack", "min_order_qty", "pack_weight_grams", "tiers", "sale_mode"}
    if pack_fields.difference({"sale_mode"}).intersection(data):
        require_enabled()
    if pack_fields.intersection(data) or (o.sale_mode == "wholesale" and "price_toman" in data):
        for key in ("pack_unit", "units_per_pack", "min_order_qty", "pack_weight_grams"):
            if key in data and (data[key] is not None or key == "pack_weight_grams"):
                setattr(o, key, data[key])
        _apply_wholesale_offer(o, v, body.tiers)
    db.commit()
    db.refresh(o)
    return offer_vendor_view(o)


@router.get("/internal/offers")
def internal_offers(ids: str = "", db: Session = Depends(get_db)):
    """Orders service: live price/stock for the offers bound to cart / order lines."""
    id_list = [int(x) for x in ids.split(",") if x.strip().isdigit()]
    if not id_list:
        return []
    rows = db.query(Offer).filter(Offer.id.in_(id_list)).all()
    out = []
    for o in rows:
        d = offer_internal(o)
        d["vendor_status"] = ("suspended" if o.vendor and o.vendor.wallet_hidden else o.vendor.status) if o.vendor else "suspended"
        d["wallet_hidden"] = bool(o.vendor.wallet_hidden) if o.vendor else False
        d["available"] = max(0, d["stock"] - d["reserved"])
        out.append(d)
    return out


@router.get("/vendors/{slug}/products")
def vendor_products(slug: str, db: Session = Depends(get_db), channel: Channel = "retail"):
    """Public vendor page: the vendor's active offers as product cards (price = the vendor's price)."""
    from app.pickup_content import pickup_available
    v = db.query(Vendor).filter(Vendor.slug == slug, Vendor.status == "active",
                                Vendor.wallet_hidden.is_(False)).first()
    if not v:
        raise HTTPException(404, "فروشنده پیدا نشد")
    active = pickup_available()
    if channel == "wholesale" and not enabled():
        return {"vendor": vendor_out(v, pickup_active=active), "products": []}
    rows = (db.query(Offer).join(Vendor).filter(Offer.vendor_id == v.id, Offer.is_active.is_(True), channel_offer(channel))
            .order_by(Offer.id.desc()).limit(200).all())
    out = []
    for o in rows:
        p = o.product
        if p is None or p.deleted_at or not p.is_active:
            continue
        stock = _channel_stock(o, channel)
        out.append({"id": p.id, "sku": p.sku, "name_fa": p.name_fa, "slug": p.slug, "image_path": p.image_path,
                    "price_toman": _channel_price(o, channel), "stock": stock,
                    "in_stock": stock >= (o.min_order_qty if channel == "wholesale" else 1), "offer_id": o.id,
                    "avg_rating": float(p.avg_rating or 0), "review_count": int(p.review_count or 0)})
    return {"vendor": vendor_out(v, pickup_active=active), "products": out}


@router.get("/admin/vendors/{vendor_id}/offers")
def admin_vendor_offers(vendor_id: int, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    if not db.get(Vendor, vendor_id):
        raise HTTPException(404, "فروشنده پیدا نشد")
    rows = db.query(Offer).filter(Offer.vendor_id == vendor_id).order_by(Offer.id.desc()).all()
    return [offer_vendor_view(o) for o in rows]


# ================================================================ Phase 2b: delivery terms + quote
def drop_mode(db: Session, v: Vendor, mode: str) -> None:
    """Remove a mode from a vendor and its offers (e.g. the platform withdrew fulfilment)."""
    v.fulfillment_modes_json = json.dumps([m for m in _modes(v.fulfillment_modes_json, v.kind) if m != mode])
    for o in db.query(Offer).filter(Offer.vendor_id == v.id).all():
        own = _modes(o.fulfillment_modes_json, v.kind)
        if mode in own:
            o.fulfillment_modes_json = json.dumps([m for m in own if m != mode])


@router.get("/internal/vendors/{vendor_id}")
def internal_get_vendor(vendor_id: int, db: Session = Depends(get_db)):
    v = _vendor_or_404(db, vendor_id)
    from app.delivery import read_delivery
    d = vendor_out(v, private=True)
    from app.models import VendorMembership
    d["rating_memberships"] = [{"user_id":m.user_id,"start":m.valid_from.isoformat(),"end":m.valid_until.isoformat() if m.valid_until else None}
                               for m in db.query(VendorMembership).filter_by(vendor_id=v.id)]

    d["delivery_private"] = read_delivery(v.delivery_json)
    return d


class DeliveryIn(BaseModel):
    fulfillment_modes: list[str] | None = None
    delivery: dict = Field(default_factory=dict)


@router.put("/internal/vendors/{vendor_id}/delivery")
def internal_put_delivery(vendor_id: int, body: DeliveryIn, db: Session = Depends(get_db)):
    """Vendor service pushes the delivery terms snapshot (+ enabled modes) after the vendor saves them."""
    from app.delivery import clean_delivery, read_delivery
    v = _vendor_or_404(db, vendor_id)
    if body.fulfillment_modes is not None:
        modes = _clean_modes(body.fulfillment_modes, v)
        if not modes:
            raise HTTPException(422, detail={"message_fa": "دست‌کم یک روش تحویل لازم است", "code": "no_modes"})
        v.fulfillment_modes_json = json.dumps(modes)
        for gone in [m for m in FULFILLMENT_MODES if m not in modes]:
            for o in db.query(Offer).filter(Offer.vendor_id == v.id).all():
                own = _modes(o.fulfillment_modes_json, v.kind)
                if gone in own:
                    o.fulfillment_modes_json = json.dumps([m for m in own if m != gone])
    v.delivery_json = json.dumps(clean_delivery(body.delivery), ensure_ascii=False)
    db.commit()
    db.refresh(v)
    d = vendor_out(v, private=True)
    d["delivery_private"] = read_delivery(v.delivery_json)
    return d


class QuoteItem(BaseModel):
    channel: Channel = "retail"
    product_id: int
    offer_id: int | None = None
    qty: int = Field(1, ge=1)


class QuoteGroup(BaseModel):
    vendor_id: int
    subtotal_toman: int = Field(0, ge=0)
    modes: list[str] = Field(default_factory=list)
    items: list[QuoteItem] = Field(default_factory=list, max_length=500)


def package_weight(db: Session, items: list[QuoteItem]) -> int | None:
    """Phase 2b.1: sum of weight_grams × qty (seller's offer weight, else the product's). None if any is missing."""
    if not items:
        return None
    total = 0
    for it in items:
        w = None
        offer = db.get(Offer, it.offer_id) if it.offer_id else None
        if offer is not None and offer.product_id != it.product_id:
            offer = None
        if it.channel == "wholesale" and offer is None:
            return None
        if offer is not None:
            w = offer.weight_grams
        if not w:
            p = db.get(Product, it.product_id)
            w = p.weight_grams if p is not None else None
        if it.channel == "wholesale" and offer is not None:
            w = offer.pack_weight_grams or (w * offer.units_per_pack if w else None)
        if not w:
            return None
        total += int(w) * int(it.qty)
    return total


class QuoteIn(BaseModel):
    city: str = Field("", max_length=128)
    groups: list[QuoteGroup] = Field(default_factory=list, max_length=100)


@router.post("/internal/shipping/quote")
def internal_shipping_quote(body: QuoteIn, db: Session = Depends(get_db)):
    """Orders asks, per seller group, which modes are available for this city and at what vendor rate.
    Platform-mode fees are store-wide (orders commerce settings) and come back as fee_toman=None."""
    from app.delivery import quote_options
    out = []
    for g in body.groups:
        v = db.get(Vendor, g.vendor_id)
        if v is None:
            out.append({"vendor_id": g.vendor_id, "options": []})
            continue
        vmodes = _modes(v.fulfillment_modes_json, v.kind)
        wanted = [m for m in (read_modes(json.dumps(g.modes), v.kind) or vmodes) if m in vmodes]
        out.append({"vendor_id": v.id, "vendor_name_fa": v.name_fa, "kind": v.kind,
                    "weight_grams": (w := package_weight(db, g.items)),
                    "options": [o for m in wanted for o in quote_options(v, m, int(g.subtotal_toman), body.city, w)]})
    return {"groups": out}


@event.listens_for(Session, "before_flush")
def _track_channel_changes(session: Session, flush_context, instances) -> None:
    pending = []
    for obj in session.new.union(session.dirty).union(session.deleted):
        if isinstance(obj, Offer):
            history = inspect(obj).attrs
            if obj in session.new or obj in session.deleted or any(
                history[field].history.has_changes() for field in ("sale_mode", "is_active", "vendor_id", "product_id")
            ):
                pending.append(obj)
        elif isinstance(obj, Vendor) and (obj in session.deleted or any(
            inspect(obj).attrs[field].history.has_changes() for field in ("status", "wholesale_suspended", "wallet_hidden")
        )):
            pending.extend(obj.offers)
    session.info["channel_changes"] = pending


@event.listens_for(Session, "after_flush_postexec")
def _update_channel_flags(session: Session, flush_context) -> None:
    ids = {offer.product_id for offer in session.info.pop("channel_changes", ()) if offer.product_id}
    if ids:
        session.execute(select(Product.id).where(Product.id.in_(ids)).order_by(Product.id).with_for_update()).all()
        session.execute(update(Product).where(Product.id.in_(ids)).values(
            has_retail_offer=has_offer("retail"), has_wholesale_offer=has_offer("wholesale"),
        ).execution_options(synchronize_session=False))


class WholesaleSettingsIn(BaseModel):
    sales_mode: str
    wholesale_min_order_toman: int | None = Field(default=None, ge=1)
    wholesale_price_visibility: Literal["approved_only", "everyone"] = "approved_only"
    wholesale_required_docs: list[str] = Field(default_factory=list, max_length=30)
    confirm_mode_change: bool = False
    actor_user_id: int


@router.get("/internal/vendors/{vendor_id}/wholesale")
def internal_wholesale_settings(vendor_id: int, db: Session = Depends(get_db)):
    vendor = _vendor_or_404(db, vendor_id)
    retail = db.query(Offer).filter(
        Offer.vendor_id == vendor.id, Offer.is_active.is_(True), Offer.sale_mode.in_(("retail", "both")),
    ).count()
    row = db.query(SiteContent).order_by(SiteContent.id).first()
    try:
        labels = (json.loads(row.payload_json).get("site") or {}).get("wholesale_pack_units") if row else None
    except (AttributeError, ValueError):
        labels = None
    try:
        required_docs = json.loads(vendor.wholesale_required_docs_json or "[]")
    except (TypeError, ValueError):
        required_docs = []
    return {"wholesale_suspended": vendor.wholesale_suspended,
            "wholesale_suspended_reason": vendor.wholesale_suspended_reason, "affected_retail_count": retail,
            "wholesale_required_docs": required_docs,
            "wholesale_min_order_toman": vendor.wholesale_min_order_toman,
            "wholesale_price_visibility": vendor.wholesale_price_visibility,
            "status": vendor.status, "store_name": vendor.name_fa,
            "pack_labels": {key: value for key, value in (labels or {}).items() if isinstance(value, str) and value.strip()}
            if isinstance(labels, dict) else {}}


@router.put("/internal/vendors/{vendor_id}/wholesale")
def internal_update_wholesale(vendor_id: int, body: WholesaleSettingsIn, db: Session = Depends(get_db)):
    require_enabled()
    vendor = _vendor_or_404(db, vendor_id)
    db.refresh(vendor, with_for_update=True)
    if vendor.wholesale_suspended:
        raise HTTPException(422, {"code": "wholesale_suspended", "message_fa": "فروش عمدهٔ این فروشگاه مسدود است"})
    mode = _sale_mode(body.sales_mode)
    vendor.wholesale_min_order_toman = body.wholesale_min_order_toman
    vendor.wholesale_price_visibility = body.wholesale_price_visibility
    vendor.wholesale_required_docs_json = json.dumps(body.wholesale_required_docs, ensure_ascii=False)
    if mode == "wholesale":
        offers = db.query(Offer).filter(Offer.vendor_id == vendor.id, Offer.sale_mode.in_(("retail", "both"))).with_for_update().all()
        if any(o.is_active for o in offers) and not body.confirm_mode_change:
            raise HTTPException(409, {"code": "confirm_wholesale_mode", "message_fa": "توقف فروش خرده را تأیید کنید"})
        for offer in offers:
            before = {"sale_mode": offer.sale_mode, "is_active": offer.is_active}
            if offer.sale_mode == "both" and (price := tier_price(offer, offer.min_order_qty)):
                offer.sale_mode = "wholesale"
                offer.price_toman = max(1, (price + offer.units_per_pack // 2) // offer.units_per_pack)
            else:
                offer.is_active = False
            after = {"sale_mode": offer.sale_mode, "is_active": offer.is_active}
            if before != after:
                db.add(AuditLog(actor_user_id=body.actor_user_id, action="wholesale_mode_changed", entity_type="offer",
                                entity_id=str(offer.id), before_json=json.dumps(before), after_json=json.dumps(after)))
    db.commit()
    return internal_wholesale_settings(vendor_id, db)


class WholesaleSuspensionIn(BaseModel):
    suspended: bool
    reason: str = Field(min_length=1, max_length=2000)


@router.patch("/admin/vendors/{vendor_id}/wholesale-suspension")
def admin_wholesale_suspension(vendor_id: int, body: WholesaleSuspensionIn, db: Session = Depends(get_db),
                              admin: dict = Depends(require_admin)):
    require_enabled()
    reason = body.reason.strip()
    if not reason:
        raise HTTPException(422, "دلیل تغییر را وارد کنید")
    vendor = db.get(Vendor, vendor_id, with_for_update=True)
    if not vendor:
        raise HTTPException(404, "فروشنده پیدا نشد")
    before = {"suspended": vendor.wholesale_suspended, "reason": vendor.wholesale_suspended_reason}
    vendor.wholesale_suspended = body.suspended
    vendor.wholesale_suspended_reason = reason if body.suspended else None
    db.add(AuditLog(actor_user_id=int(admin["sub"]), actor_email=str(admin.get("email") or ""),
                    action="set_wholesale_suspension", entity_type="vendor", entity_id=str(vendor.id),
                    before_json=json.dumps(before, ensure_ascii=False),
                    after_json=json.dumps(body.model_dump(), ensure_ascii=False)))
    db.commit()
    return vendor_out(vendor, private=True)


@router.get("/internal/wholesale/offers")
def internal_wholesale_offers(product_ids: str = "", db: Session = Depends(get_db)):
    if not enabled():
        return []
    ids = {int(value) for value in product_ids.split(",") if value.strip().isdigit()}
    rows = db.query(Offer).join(Vendor).filter(
        Offer.product_id.in_(ids), Offer.is_active.is_(True), Vendor.status == "active",
        Vendor.wallet_hidden.is_(False),
        Offer.sale_mode.in_(("wholesale", "both")),
    ).all()
    return [offer_internal(offer) for offer in rows]


class RatingProjection(BaseModel):
    score: float | None = Field(default=None, ge=1, le=5)
    is_new: bool
    on_time_pct: int | None = Field(default=None, ge=0, le=100)
    reviews_n: int = Field(default=0, ge=0)
    sales_n_bucket: int = Field(default=0, ge=0)
    active_since: AwareDatetime | None = None
    updated_at: AwareDatetime


@router.put("/internal/vendors/{vendor_id}/rating")
def internal_update_rating(vendor_id: int, body: RatingProjection, db: Session = Depends(get_db)):
    vendor = db.get(Vendor, vendor_id, with_for_update=True)
    if not vendor:
        raise HTTPException(404, "فروشنده پیدا نشد")
    updated = vendor.rating_updated_at
    if updated is not None and (updated if updated.tzinfo else updated.replace(tzinfo=timezone.utc)) >= body.updated_at:
        return {"ok": True}
    vendor.rating_score = None if body.is_new else body.score
    vendor.rating_is_new = body.is_new
    vendor.rating_on_time_pct = None if body.is_new else body.on_time_pct
    vendor.rating_reviews_n = 0 if body.is_new else body.reviews_n
    vendor.sales_n_bucket = body.sales_n_bucket
    vendor.rating_active_since = body.active_since
    vendor.rating_updated_at = body.updated_at
    db.commit()
    return {"ok": True}

