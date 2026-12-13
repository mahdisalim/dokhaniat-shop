"""Admin-curated hookah-ready sets and their public read API."""
from __future__ import annotations

import json
import secrets
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.hookah_builder.models import BuilderSlot, HookahBuild
from app.hookah_builder.engine_api import BuildItem, _validate as validate_build
from app.marketplace import _sellable, effective, offer_public
from app.models import Product
from app.security import require_admin


router = APIRouter(tags=["hookah-ready-sets"])
SetStatus = Literal["draft", "pending", "published"]


class SetSlotIn(BaseModel):
    slot: str = Field(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_-]*$")
    product_id: int = Field(gt=0)
    offer_id: int | None = Field(default=None, gt=0)
    qty: int = Field(ge=1, le=100)


class SetCreate(BaseModel):
    title_fa: str = Field(min_length=1, max_length=255)
    slots: list[SetSlotIn] = Field(min_length=1, max_length=20)
    is_public: bool = False
    status: SetStatus = "draft"


class SetPatch(BaseModel):
    title_fa: str | None = Field(default=None, min_length=1, max_length=255)
    slots: list[SetSlotIn] | None = Field(default=None, min_length=1, max_length=20)
    is_public: bool | None = None
    status: SetStatus | None = None


def _raw_slots(row: HookahBuild) -> list[dict]:
    try:
        payload = json.loads(row.slots_json or "[]")
    except (TypeError, json.JSONDecodeError):
        return []
    return [item for item in payload if isinstance(item, dict)] if isinstance(payload, list) else []


def _validated_slots(db: Session, slots: list[SetSlotIn]) -> tuple[list[dict], int]:
    if len({item.slot for item in slots}) != len(slots):
        raise HTTPException(status_code=422, detail={"code": "duplicate_slot", "message_fa": "هر اسلات فقط یک‌بار در ست می‌آید."})
    normalized: list[dict] = []
    snapshot_total = 0
    for item in slots:
        builder_slot = db.query(BuilderSlot).filter(BuilderSlot.key == item.slot).first()
        if builder_slot is None or not builder_slot.is_active or builder_slot.kind != "product":
            raise HTTPException(status_code=422, detail={"code": "hookah_slot_unavailable", "slot": item.slot})
        product = db.get(Product, item.product_id)
        if product is None or not product.is_active or product.deleted_at is not None:
            raise HTTPException(status_code=422, detail={"code": "product_unavailable", "product_id": item.product_id})
        # All choices are resolved from active retail offers, never the legacy product price field.
        offers = _sellable(db, product.id, "retail")
        offer = next((candidate for candidate in offers if candidate.id == item.offer_id), None) if item.offer_id else (offers[0] if offers else None)
        if offer is None:
            raise HTTPException(status_code=422, detail={"code": "retail_offer_unavailable", "product_id": item.product_id})
        price = max(0, int(effective(offer, product)["price_toman"] or 0))
        snapshot_total += price * item.qty
        normalized.append({"slot": item.slot, "product_id": product.id, "offer_id": offer.id, "qty": item.qty})
    return normalized, snapshot_total


def _ensure_publishable(db: Session, slots: list[dict], status: str) -> None:
    if status != "published":
        return
    result = validate_build(db, [BuildItem.model_validate(item) for item in slots])
    if not result["can_publish"]:
        raise HTTPException(
            status_code=422,
            detail={"code": "hookah_build_not_publishable", "validation": result},
        )


def _out(db: Session, row: HookahBuild, *, public: bool) -> dict:
    slots = []
    for item in _raw_slots(row):
        try:
            product_id = int(item["product_id"])
            offer_id = int(item["offer_id"]) if item.get("offer_id") is not None else None
            qty = int(item["qty"])
        except (KeyError, TypeError, ValueError):
            continue
        product = db.get(Product, product_id)
        if product is None or product.deleted_at is not None:
            product_out = {"id": product_id, "name_fa": "محصول در دسترس نیست", "slug": None, "image_path": None, "is_active": False}
            live_offer = None
        else:
            product_out = {
                "id": product.id, "name_fa": product.name_fa, "slug": product.slug,
                "image_path": product.image_path, "is_active": bool(product.is_active),
            }
            live_offer = next((candidate for candidate in _sellable(db, product.id, "retail") if candidate.id == offer_id), None) if offer_id and product.is_active else None
        offer_out = offer_public(live_offer, "retail") if live_offer is not None else None
        builder_slot = db.query(BuilderSlot).filter(BuilderSlot.key == str(item.get("slot") or "")).first()
        live_price = offer_out["price_toman"] if offer_out else None
        if product is not None and (product.price_on_request or live_price is None or int(live_price or 0) <= 0):
            live_price = None
        slots.append({
            "slot": str(item.get("slot") or ""), "slot_label_fa": builder_slot.label_fa if builder_slot else str(item.get("slot") or ""),
            "product_id": product_id, "offer_id": offer_id,
            "qty": max(1, qty), "product": product_out,
            "price_toman": live_price,
            "in_stock": bool(offer_out and live_price is not None and offer_out["in_stock"]),
        })
    result = {
        "id": row.id, "share_code": row.share_code, "title_fa": row.title_fa,
        "slots": slots, "price_snapshot_toman": int(row.price_snapshot_toman or 0),
        "is_public": bool(row.is_public), "status": row.status,
    }
    if not public:
        result.update(source=row.source, creator_ref=row.creator_ref, user_id=row.user_id)
    return result


def _commit(db: Session, row: HookahBuild) -> HookahBuild:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail={"code": "hookah_build_conflict"}) from exc
    db.refresh(row)
    return row


def _get(row_id: int, db: Session) -> HookahBuild:
    row = db.get(HookahBuild, row_id)
    if row is None:
        raise HTTPException(status_code=404, detail="ست پیدا نشد")
    return row


@router.get("/admin/hookah-builder/sets", dependencies=[Depends(require_admin)])
def admin_list_sets(db: Session = Depends(get_db)):
    return [_out(db, row, public=False) for row in db.query(HookahBuild).order_by(HookahBuild.id.desc()).all()]


@router.post("/admin/hookah-builder/sets", dependencies=[Depends(require_admin)])
def admin_create_set(payload: SetCreate, db: Session = Depends(get_db)):
    title = payload.title_fa.strip()
    if not title:
        raise HTTPException(status_code=422, detail="عنوان ست الزامی است")
    slots, total = _validated_slots(db, payload.slots)
    _ensure_publishable(db, slots, payload.status)
    row = HookahBuild(
        share_code=secrets.token_urlsafe(9), source="admin", title_fa=title,
        slots_json=json.dumps(slots, ensure_ascii=False), price_snapshot_toman=total,
        is_public=payload.is_public, status=payload.status,
    )
    db.add(row)
    _commit(db, row)
    return _out(db, row, public=False)


@router.patch("/admin/hookah-builder/sets/{row_id}", dependencies=[Depends(require_admin)])
def admin_patch_set(row_id: int, payload: SetPatch, db: Session = Depends(get_db)):
    row = _get(row_id, db)
    changes = payload.model_dump(exclude_unset=True)
    if "title_fa" in changes:
        title = (changes["title_fa"] or "").strip()
        if not title:
            raise HTTPException(status_code=422, detail="عنوان ست الزامی است")
        row.title_fa = title
    if "slots" in changes:
        if not changes["slots"]:
            raise HTTPException(status_code=422, detail="ست باید دست‌کم یک قلم داشته باشد")
        slots, total = _validated_slots(db, [SetSlotIn.model_validate(item) for item in changes["slots"]])
        row.slots_json = json.dumps(slots, ensure_ascii=False)
        row.price_snapshot_toman = total
    for key in ("is_public", "status"):
        if key in changes:
            setattr(row, key, changes[key])
    if row.status == "published" and any(key in changes for key in ("slots", "status", "is_public")):
        _ensure_publishable(db, _raw_slots(row), row.status)
    _commit(db, row)
    return _out(db, row, public=False)


def _require_enabled() -> None:
    if not settings.feature_hookah_ready_sets:
        raise HTTPException(status_code=404, detail="Hookah ready sets are disabled")


@router.get("/hookah-ready-sets")
def public_list_sets(db: Session = Depends(get_db)):
    _require_enabled()
    rows = (db.query(HookahBuild)
            .filter(HookahBuild.is_public.is_(True), HookahBuild.status == "published")
            .order_by(HookahBuild.id.desc()).all())
    return [_out(db, row, public=True) for row in rows]


@router.get("/hookah-ready-sets/{share_code}")
def public_get_set(share_code: str, db: Session = Depends(get_db)):
    _require_enabled()
    row = (db.query(HookahBuild)
           .filter(HookahBuild.share_code == share_code, HookahBuild.is_public.is_(True), HookahBuild.status == "published")
           .first())
    if row is None:
        raise HTTPException(status_code=404, detail="ست پیدا نشد")
    return _out(db, row, public=True)


@router.get("/internal/hookah-ready-sets/{share_code}")
def internal_get_set(share_code: str, db: Session = Depends(get_db)):
    _require_enabled()
    row = (db.query(HookahBuild)
           .filter(HookahBuild.share_code == share_code, HookahBuild.is_public.is_(True), HookahBuild.status == "published")
           .first())
    if row is None:
        raise HTTPException(status_code=404, detail="ست پیدا نشد")
    return {"share_code": row.share_code, "slots": _raw_slots(row)}
