"""Marketplace core for the catalog service (Phase 0).

Model B: one reference Product, many vendor Offers. Vendor #1 (kind=platform) is the
operator's own warehouse. Everything here is vertical-agnostic; brand names come from config.

Public:   GET /vendors, GET /vendors/{slug}, GET /products/{id}/offers
Vendor:   GET /vendor/me                       (role=vendor, owner of an active vendor)
Admin:    GET/POST /admin/vendors, PATCH /admin/vendors/{id}, GET /admin/products/{id}/offers
Internal: GET /internal/products/{id}/offers   (orders service: resolve vendor per line)
"""
from __future__ import annotations

import json
import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import event
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.models import Offer, Product, Vendor
from app.security import get_auth_payload, require_admin, require_roles
from app.roles import VENDOR

# Delivery modes only (who moves the goods). Wholesale is a sales channel / pricing model, kept on
# offers as sale_mode + min_order_qty; quantity price tiers come in Phase 2 (docs/architecture.md §6b).
FULFILLMENT_MODES = ("platform_shipping", "vendor_shipping", "in_person_pickup")
SALE_MODES = ("retail", "wholesale", "both")
VENDOR_STATUSES = ("pending", "active", "suspended")

router = APIRouter()


# ---------------------------------------------------------------- helpers
def _modes(raw: str | None) -> list[str]:
    try:
        val = json.loads(raw or "[]")
    except (TypeError, ValueError):
        return []
    return [m for m in val if m in FULFILLMENT_MODES] if isinstance(val, list) else []


def _clean_modes(modes: list[str] | None) -> list[str]:
    out = []
    for m in modes or []:
        if m not in FULFILLMENT_MODES:
            raise HTTPException(422, detail={"message_fa": f"روش تحویل نامعتبر: {m}", "code": "bad_fulfillment_mode"})
        if m not in out:
            out.append(m)
    return out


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
            fulfillment_modes_json=json.dumps(["platform_shipping", "in_person_pickup"]),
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
    return _modes(offer.fulfillment_modes_json) or _modes(offer.vendor.fulfillment_modes_json if offer.vendor else None)


def offer_public(offer: Offer) -> dict[str, Any]:
    eff = effective(offer)
    return {
        "id": offer.id,
        "product_id": offer.product_id,
        "vendor": {"id": offer.vendor.id, "slug": offer.vendor.slug, "name_fa": offer.vendor.name_fa, "kind": offer.vendor.kind},
        "price_toman": eff["price_toman"],
        "in_stock": eff["stock"] > 0,
        "sale_mode": offer.sale_mode,
        "min_order_qty": int(offer.min_order_qty or 1),
        "fulfillment_modes": _offer_modes(offer),
    }


def offer_internal(offer: Offer) -> dict[str, Any]:
    d = offer_public(offer)
    d.update(effective(offer))
    d["vendor_id"] = offer.vendor_id
    d["mirrors_product"] = bool(offer.mirrors_product)
    d["is_active"] = bool(offer.is_active)
    return d


def _sellable(db: Session, product_id: int) -> list[Offer]:
    rows = (
        db.query(Offer).join(Vendor)
        .filter(Offer.product_id == product_id, Offer.is_active.is_(True), Vendor.status == "active")
        .all()
    )
    # Buy-box order (Phase 0): in stock first, then cheapest, then platform first.
    return sorted(rows, key=lambda o: (effective(o)["stock"] <= 0, effective(o)["price_toman"], o.vendor.kind != "platform", o.id))


def default_offer(db: Session, product_id: int) -> Offer | None:
    rows = _sellable(db, product_id)
    return rows[0] if rows else None


def vendor_out(v: Vendor, *, private: bool = False) -> dict[str, Any]:
    d = {
        "id": v.id, "slug": v.slug, "name_fa": v.name_fa, "kind": v.kind,
        "fulfillment_modes": _modes(v.fulfillment_modes_json),
        "returns_policy_fa": v.returns_policy_fa or "",
    }
    if private:
        d.update({
            "status": v.status, "owner_user_id": v.owner_user_id,
            "commission_percent": float(v.commission_percent or 0),
            "contact": json.loads(v.contact_json or "{}"),
            "created_at": v.created_at.isoformat() if v.created_at else None,
        })
    return d


# ---------------------------------------------------------------- public
@router.get("/vendors")
def list_vendors(db: Session = Depends(get_db)):
    rows = db.query(Vendor).filter(Vendor.status == "active").order_by(Vendor.id).all()
    return [vendor_out(v) for v in rows]


@router.get("/vendors/{slug}")
def get_vendor(slug: str, db: Session = Depends(get_db)):
    v = db.query(Vendor).filter(Vendor.slug == slug, Vendor.status == "active").first()
    if not v:
        raise HTTPException(404, "فروشنده پیدا نشد")
    return vendor_out(v)


@router.get("/products/{product_id}/offers")
def product_offers(product_id: int, db: Session = Depends(get_db)):
    p = db.get(Product, product_id)
    if not p or p.deleted_at or not p.is_active:
        raise HTTPException(404, "محصول پیدا نشد")
    return [offer_public(o) for o in _sellable(db, product_id)]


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
    fulfillment_modes: list[str] = Field(default_factory=lambda: ["vendor_shipping"])
    returns_policy_fa: str = ""
    commission_percent: float = 0.0
    contact: dict = Field(default_factory=dict)


class VendorPatch(BaseModel):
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
def admin_patch_vendor(vendor_id: int, body: VendorPatch, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    v = db.get(Vendor, vendor_id)
    if not v:
        raise HTTPException(404, "فروشنده پیدا نشد")
    data = body.model_dump(exclude_unset=True)
    if "status" in data:
        if data["status"] not in VENDOR_STATUSES:
            raise HTTPException(422, detail={"message_fa": "وضعیت نامعتبر", "code": "bad_status"})
        if v.kind == "platform" and data["status"] != "active":
            raise HTTPException(409, detail={"message_fa": "فروشندهٔ پلتفرم را نمی‌توان غیرفعال کرد", "code": "platform_vendor"})
        v.status = data["status"]
    if "fulfillment_modes" in data:
        v.fulfillment_modes_json = json.dumps(_clean_modes(data["fulfillment_modes"]))
    if "contact" in data:
        v.contact_json = json.dumps(data["contact"] or {}, ensure_ascii=False)
    for k in ("name_fa", "owner_user_id", "returns_policy_fa", "commission_percent"):
        if k in data:
            setattr(v, k, data[k])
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
