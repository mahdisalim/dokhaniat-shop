"""Admin-curated hookah-ready sets and their public read API."""
from __future__ import annotations

import json
import secrets
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.hookah_builder.models import BuilderSlot, HookahBuild
from app.hookah_builder.engine_api import BuildItem, _validate as validate_build
from app.marketplace import _sellable, effective, offer_public
from app.models import Product
from app.security import optional_auth, require_admin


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


class UserBuildSlotIn(BaseModel):
    slot: str = Field(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_-]*$")
    product_id: int | None = Field(default=None, gt=0)
    offer_id: int | None = Field(default=None, gt=0)
    qty: int = Field(default=1, ge=1, le=100)
    owned: bool = False


class UserBuildCreate(BaseModel):
    title_fa: str = Field(default="ست قلیان من", min_length=1, max_length=255)
    slots: list[UserBuildSlotIn] = Field(default_factory=list, max_length=20)


class UserBuildPatch(BaseModel):
    title_fa: str | None = Field(default=None, min_length=1, max_length=255)
    slots: list[UserBuildSlotIn] | None = Field(default=None, max_length=20)


class UserBuildShare(BaseModel):
    is_public: bool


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
    from app.pickup_content import pickup_available
    pickup_active = pickup_available()
    slots = []
    for item in _raw_slots(row):
        slot_key = str(item.get("slot") or "")
        builder_slot = db.query(BuilderSlot).filter(BuilderSlot.key == slot_key).first()
        if item.get("owned") is True:
            slots.append({
                "slot": slot_key,
                "slot_label_fa": builder_slot.label_fa if builder_slot else slot_key,
                "product_id": None,
                "offer_id": None,
                "qty": 0,
                "product": None,
                "price_toman": None,
                "in_stock": False,
                "is_owned": True,
            })
            continue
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
        offer_out = offer_public(live_offer, "retail", pickup_active=pickup_active) if live_offer is not None else None
        live_price = offer_out["price_toman"] if offer_out else None
        if product is not None and (product.price_on_request or live_price is None or int(live_price or 0) <= 0):
            live_price = None
        slots.append({
            "slot": str(item.get("slot") or ""), "slot_label_fa": builder_slot.label_fa if builder_slot else str(item.get("slot") or ""),
            "product_id": product_id, "offer_id": offer_id,
            "qty": max(1, qty), "product": product_out,
            "price_toman": live_price,
            "in_stock": bool(offer_out and live_price is not None and offer_out["in_stock"]),
            "is_owned": False,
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


def _builder_enabled() -> None:
    if not settings.feature_hookah_builder:
        raise HTTPException(status_code=404, detail="Hookah builder is disabled")


def _user_id(payload: dict | None) -> int | None:
    if not payload:
        return None
    try:
        value = int(payload.get("sub"))
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def _guest_id(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return str(uuid.UUID(value.strip()))
    except (AttributeError, ValueError):
        raise HTTPException(status_code=400, detail={"code": "invalid_guest_token"})


def _owns(row: HookahBuild, payload: dict | None, guest_token: str | None) -> bool:
    user_id = _user_id(payload)
    token = _guest_id(guest_token)
    return bool((user_id is not None and row.user_id == user_id) or (token and row.guest_token == token))


def _new_owner(payload: dict | None, guest_token: str | None) -> tuple[int | None, str | None]:
    user_id = _user_id(payload)
    token = _guest_id(guest_token)
    if user_id is None and token is None:
        token = str(uuid.uuid4())
    return user_id, token


def _normalize_user_slots(db: Session, slots: list[UserBuildSlotIn]) -> tuple[list[dict], int]:
    if len({item.slot for item in slots}) != len(slots):
        raise HTTPException(status_code=422, detail={"code": "duplicate_slot"})
    normalized: list[dict] = []
    total = 0
    for item in slots:
        builder_slot = db.query(BuilderSlot).filter(
            BuilderSlot.key == item.slot,
            BuilderSlot.is_active.is_(True),
        ).first()
        if builder_slot is None or builder_slot.kind not in {"product", "flavor_suggest"}:
            raise HTTPException(status_code=422, detail={"code": "hookah_slot_unavailable", "slot": item.slot})
        if item.owned:
            if builder_slot.kind != "product" or item.product_id is not None or item.offer_id is not None:
                raise HTTPException(status_code=422, detail={"code": "invalid_owned_slot", "slot": item.slot})
            normalized.append({"slot": item.slot, "owned": True})
            continue
        if item.product_id is None:
            raise HTTPException(status_code=422, detail={"code": "product_required", "slot": item.slot})
        product = db.get(Product, item.product_id)
        if product is None or not product.is_active or product.deleted_at is not None:
            raise HTTPException(status_code=422, detail={"code": "product_unavailable", "product_id": item.product_id})
        if builder_slot.product_type_key and product.product_type != builder_slot.product_type_key:
            raise HTTPException(status_code=422, detail={"code": "product_type_does_not_match_slot", "slot": item.slot})
        offers = _sellable(db, product.id, "retail")
        offer = next((candidate for candidate in offers if candidate.id == item.offer_id), None) if item.offer_id else None
        if offer is not None and not product.price_on_request:
            total += max(0, int(effective(offer, product)["price_toman"] or 0)) * item.qty
        normalized.append({
            "slot": item.slot, "product_id": product.id,
            "offer_id": offer.id if offer else item.offer_id,
            "qty": item.qty,
        })
    return normalized, total


def _engine_items(db: Session, slots: list[dict]) -> list[BuildItem]:
    result = []
    for item in slots:
        if item.get("owned"):
            continue
        slot = db.query(BuilderSlot).filter(BuilderSlot.key == str(item.get("slot") or "")).first()
        if slot is None or slot.kind != "product":
            continue
        result.append(BuildItem.model_validate(item))
    return result


def _share_status(db: Session, slots: list[dict]) -> str:
    return "published" if validate_build(db, _engine_items(db, slots))["can_publish"] else "pending"


def _user_build_out(db: Session, row: HookahBuild, *, can_edit: bool, guest_token: str | None = None) -> dict:
    result = _out(db, row, public=True)
    result.update(can_edit=can_edit, share_path=f"/hookah-builder/b/{row.share_code}")
    if guest_token:
        result["guest_token"] = guest_token
    return result


def _get(row_id: int, db: Session) -> HookahBuild:
    row = db.query(HookahBuild).filter(
        HookahBuild.id == row_id,
        HookahBuild.source.in_(("admin", "creator")),
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="ست پیدا نشد")
    return row


@router.post("/hookah-builder/builds")
def create_user_build(
    payload: UserBuildCreate,
    db: Session = Depends(get_db),
    auth: dict | None = Depends(optional_auth),
    x_guest_token: str | None = Header(default=None, alias="X-Guest-Token"),
):
    _builder_enabled()
    user_id, guest_token = _new_owner(auth, x_guest_token)
    slots, total = _normalize_user_slots(db, payload.slots)
    title = payload.title_fa.strip() or "ست قلیان من"
    row = HookahBuild(
        share_code=secrets.token_urlsafe(12),
        user_id=user_id,
        guest_token=guest_token,
        source="user",
        title_fa=title,
        slots_json=json.dumps(slots, ensure_ascii=False),
        price_snapshot_toman=total,
        is_public=False,
        status="draft",
    )
    db.add(row)
    _commit(db, row)
    return _user_build_out(db, row, can_edit=True, guest_token=guest_token if user_id is None else None)


@router.get("/hookah-builder/builds/{share_code}")
def get_user_build(
    share_code: str,
    db: Session = Depends(get_db),
    auth: dict | None = Depends(optional_auth),
    x_guest_token: str | None = Header(default=None, alias="X-Guest-Token"),
):
    _builder_enabled()
    row = db.query(HookahBuild).filter(HookahBuild.share_code == share_code).first()
    if row is None:
        raise HTTPException(status_code=404, detail="ست پیدا نشد")
    can_edit = _owns(row, auth, x_guest_token)
    is_shared = row.is_public and row.status in {"pending", "published"}
    if not can_edit and not is_shared:
        raise HTTPException(status_code=404, detail="ست پیدا نشد")
    return _user_build_out(db, row, can_edit=can_edit)


@router.patch("/hookah-builder/builds/{share_code}")
def patch_user_build(
    share_code: str,
    payload: UserBuildPatch,
    db: Session = Depends(get_db),
    auth: dict | None = Depends(optional_auth),
    x_guest_token: str | None = Header(default=None, alias="X-Guest-Token"),
):
    _builder_enabled()
    row = db.query(HookahBuild).filter(HookahBuild.share_code == share_code, HookahBuild.source == "user").first()
    if row is None or not _owns(row, auth, x_guest_token):
        raise HTTPException(status_code=404, detail="ست پیدا نشد")
    changes = payload.model_dump(exclude_unset=True)
    if "title_fa" in changes:
        title = (changes["title_fa"] or "").strip()
        if not title:
            raise HTTPException(status_code=422, detail={"code": "title_required"})
        row.title_fa = title
    if "slots" in changes:
        slots, total = _normalize_user_slots(db, [UserBuildSlotIn.model_validate(item) for item in (changes["slots"] or [])])
        row.slots_json = json.dumps(slots, ensure_ascii=False)
        row.price_snapshot_toman = total
        if row.is_public:
            row.status = _share_status(db, slots)
    _commit(db, row)
    return _user_build_out(db, row, can_edit=True)


@router.patch("/hookah-builder/builds/{share_code}/share")
def share_user_build(
    share_code: str,
    payload: UserBuildShare,
    db: Session = Depends(get_db),
    auth: dict | None = Depends(optional_auth),
    x_guest_token: str | None = Header(default=None, alias="X-Guest-Token"),
):
    _builder_enabled()
    row = db.query(HookahBuild).filter(HookahBuild.share_code == share_code, HookahBuild.source == "user").first()
    if row is None or not _owns(row, auth, x_guest_token):
        raise HTTPException(status_code=404, detail="ست پیدا نشد")
    row.is_public = payload.is_public
    row.status = _share_status(db, _raw_slots(row)) if payload.is_public else "draft"
    _commit(db, row)
    return _user_build_out(db, row, can_edit=True)


@router.post("/hookah-builder/builds/{share_code}/fork")
def fork_user_build(
    share_code: str,
    db: Session = Depends(get_db),
    auth: dict | None = Depends(optional_auth),
    x_guest_token: str | None = Header(default=None, alias="X-Guest-Token"),
):
    _builder_enabled()
    source = db.query(HookahBuild).filter(HookahBuild.share_code == share_code).first()
    if source is None:
        raise HTTPException(status_code=404, detail="ست پیدا نشد")
    if not _owns(source, auth, x_guest_token) and not (source.is_public and source.status in {"pending", "published"}):
        raise HTTPException(status_code=404, detail="ست پیدا نشد")
    user_id, guest_token = _new_owner(auth, x_guest_token)
    row = HookahBuild(
        share_code=secrets.token_urlsafe(12),
        user_id=user_id,
        guest_token=guest_token,
        source="user",
        title_fa=f"کپی: {source.title_fa}"[:255],
        slots_json=json.dumps(_raw_slots(source), ensure_ascii=False),
        price_snapshot_toman=max(0, int(source.price_snapshot_toman or 0)),
        is_public=False,
        status="draft",
    )
    db.add(row)
    _commit(db, row)
    return _user_build_out(db, row, can_edit=True, guest_token=guest_token if user_id is None else None)


@router.get("/admin/hookah-builder/sets", dependencies=[Depends(require_admin)])
def admin_list_sets(db: Session = Depends(get_db)):
    rows = (db.query(HookahBuild)
            .filter(HookahBuild.source.in_(("admin", "creator")))
            .order_by(HookahBuild.id.desc()).all())
    return [_out(db, row, public=False) for row in rows]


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
            .filter(
                HookahBuild.source.in_(("admin", "creator")),
                HookahBuild.is_public.is_(True),
                HookahBuild.status == "published",
            )
            .order_by(HookahBuild.id.desc()).all())
    return [_out(db, row, public=True) for row in rows]


@router.get("/hookah-builder/ready-sets")
def builder_ready_sets(db: Session = Depends(get_db)):
    """Curated starting points for the builder, gated by the builder feature itself."""
    _builder_enabled()
    rows = (db.query(HookahBuild)
            .filter(
                HookahBuild.source.in_(("admin", "creator")),
                HookahBuild.is_public.is_(True),
                HookahBuild.status == "published",
            )
            .order_by(HookahBuild.id.desc()).all())
    return [_out(db, row, public=True) for row in rows]


@router.get("/hookah-ready-sets/{share_code}")
def public_get_set(share_code: str, db: Session = Depends(get_db)):
    _require_enabled()
    row = (db.query(HookahBuild)
           .filter(
               HookahBuild.share_code == share_code,
               HookahBuild.source.in_(("admin", "creator")),
               HookahBuild.is_public.is_(True),
               HookahBuild.status == "published",
           )
           .first())
    if row is None:
        raise HTTPException(status_code=404, detail="ست پیدا نشد")
    return _out(db, row, public=True)


@router.get("/internal/hookah-ready-sets/{share_code}")
def internal_get_set(share_code: str, db: Session = Depends(get_db)):
    _require_enabled()
    row = (db.query(HookahBuild)
           .filter(
               HookahBuild.share_code == share_code,
               HookahBuild.source.in_(("admin", "creator")),
               HookahBuild.is_public.is_(True),
               HookahBuild.status == "published",
           )
           .first())
    if row is None:
        raise HTTPException(status_code=404, detail="ست پیدا نشد")
    return {"share_code": row.share_code, "slots": _raw_slots(row)}

