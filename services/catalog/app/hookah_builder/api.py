"""Admin CRUD and read-only diagnostics for hookah fit data."""
import json
from decimal import Decimal, InvalidOperation
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_db
from app.hookah_builder.models import (
    BuilderSlot,
    CompatOverride,
    FitInterface,
    FitInterfaceValue,
    SlotRule,
)
from app.models import Product, ProductTypeField
from app.security import require_admin


router = APIRouter(
    prefix="/admin/hookah-builder",
    tags=["hookah-builder-admin"],
    dependencies=[Depends(require_admin)],
)
Status = Literal["compatible", "needs_adapter", "incompatible", "unknown"]
InterfaceKind = Literal["enum", "number"]
SlotKind = Literal["product", "flavor_suggest"]


class InterfaceCreate(BaseModel):
    key: str = Field(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_]*$")
    label_fa: str = Field(min_length=1, max_length=128)
    kind: InterfaceKind = "enum"
    unit: str = Field(default="", max_length=32)
    is_active: bool = True
    sort_order: int = 0


class InterfacePatch(BaseModel):
    key: str | None = Field(default=None, min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_]*$")
    label_fa: str | None = Field(default=None, min_length=1, max_length=128)
    kind: InterfaceKind | None = None
    unit: str | None = Field(default=None, max_length=32)
    is_active: bool | None = None
    sort_order: int | None = None


class ValueCreate(BaseModel):
    interface_id: int = Field(gt=0)
    code: str = Field(min_length=1, max_length=96)
    label_fa: str = Field(min_length=1, max_length=128)
    is_active: bool = True
    sort_order: int = 0


class ValuePatch(BaseModel):
    interface_id: int | None = Field(default=None, gt=0)
    code: str | None = Field(default=None, min_length=1, max_length=96)
    label_fa: str | None = Field(default=None, min_length=1, max_length=128)
    is_active: bool | None = None
    sort_order: int | None = None


class SlotCreate(BaseModel):
    key: str = Field(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_]*$")
    label_fa: str = Field(min_length=1, max_length=128)
    product_type_key: str | None = Field(default=None, max_length=32)
    kind: SlotKind = "product"
    is_optional: bool = False
    required_interface_keys: list[str] = Field(default_factory=list)
    is_active: bool = True
    sort_order: int = 0


class SlotPatch(BaseModel):
    key: str | None = Field(default=None, min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_]*$")
    label_fa: str | None = Field(default=None, min_length=1, max_length=128)
    product_type_key: str | None = Field(default=None, max_length=32)
    kind: SlotKind | None = None
    is_optional: bool | None = None
    required_interface_keys: list[str] | None = None
    is_active: bool | None = None
    sort_order: int | None = None


class RuleCreate(BaseModel):
    slot_a_id: int = Field(gt=0)
    value_a_id: int = Field(gt=0)
    slot_b_id: int = Field(gt=0)
    value_b_id: int = Field(gt=0)
    status: Status
    reason_fa: str = Field(min_length=1, max_length=512)
    is_active: bool = True


class RulePatch(BaseModel):
    slot_a_id: int | None = Field(default=None, gt=0)
    value_a_id: int | None = Field(default=None, gt=0)
    slot_b_id: int | None = Field(default=None, gt=0)
    value_b_id: int | None = Field(default=None, gt=0)
    status: Status | None = None
    reason_fa: str | None = Field(default=None, min_length=1, max_length=512)
    is_active: bool | None = None


class OverrideCreate(BaseModel):
    product_a_id: int = Field(gt=0)
    product_b_id: int = Field(gt=0)
    status: Status
    reason_fa: str = Field(min_length=1, max_length=512)
    is_active: bool = True


class OverridePatch(BaseModel):
    product_a_id: int | None = Field(default=None, gt=0)
    product_b_id: int | None = Field(default=None, gt=0)
    status: Status | None = None
    reason_fa: str | None = Field(default=None, min_length=1, max_length=512)
    is_active: bool | None = None


class PairTest(BaseModel):
    product_a_id: int = Field(gt=0)
    product_b_id: int = Field(gt=0)


def _get(db: Session, model, row_id: int, kind: str):
    row = db.get(model, row_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"{kind} پیدا نشد")
    return row


def _commit(db: Session, row=None):
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="این تغییر با دادهٔ موجود تداخل دارد") from exc
    if row is not None:
        db.refresh(row)
    return row


def _json_list(value: str) -> list:
    try:
        result = json.loads(value or "[]")
    except (TypeError, json.JSONDecodeError):
        return []
    return result if isinstance(result, list) else []


def _interface(row: FitInterface) -> dict:
    return {
        "id": row.id, "key": row.key, "label_fa": row.label_fa, "kind": row.kind,
        "unit": row.unit, "is_active": row.is_active, "sort_order": row.sort_order,
    }


def _value(row: FitInterfaceValue) -> dict:
    return {
        "id": row.id, "interface_id": row.interface_id, "code": row.code,
        "label_fa": row.label_fa, "is_active": row.is_active, "sort_order": row.sort_order,
    }


def _slot(row: BuilderSlot) -> dict:
    return {
        "id": row.id, "key": row.key, "label_fa": row.label_fa,
        "product_type_key": row.product_type_key, "kind": row.kind,
        "is_optional": row.is_optional,
        "required_interface_keys": _json_list(row.required_interface_keys_json),
        "is_active": row.is_active, "sort_order": row.sort_order,
    }


def _required_interface_keys(row: BuilderSlot) -> list[str]:
    return _json_list(row.required_interface_keys_json)


def _rule(row: SlotRule) -> dict:
    return {
        "id": row.id, "slot_a_id": row.slot_a_id, "value_a_id": row.value_a_id,
        "slot_b_id": row.slot_b_id, "value_b_id": row.value_b_id,
        "status": row.status, "reason_fa": row.reason_fa, "is_active": row.is_active,
    }


def _override(row: CompatOverride) -> dict:
    return {
        "id": row.id, "product_a_id": row.product_a_id, "product_b_id": row.product_b_id,
        "status": row.status, "reason_fa": row.reason_fa, "is_active": row.is_active,
    }


def _delete_value_rules(db: Session, value_ids: list[int]) -> None:
    if value_ids:
        db.query(SlotRule).filter(
            or_(SlotRule.value_a_id.in_(value_ids), SlotRule.value_b_id.in_(value_ids))
        ).delete(synchronize_session=False)


@router.get("/interfaces")
def list_interfaces(db: Session = Depends(get_db)):
    return [_interface(row) for row in db.query(FitInterface).order_by(FitInterface.sort_order, FitInterface.id)]


@router.get("/interfaces/{row_id}")
def get_interface(row_id: int, db: Session = Depends(get_db)):
    return _interface(_get(db, FitInterface, row_id, "رابط"))


@router.post("/interfaces")
def create_interface(payload: InterfaceCreate, db: Session = Depends(get_db)):
    row = FitInterface(**payload.model_dump())
    db.add(row)
    _commit(db, row)
    return _interface(row)


@router.patch("/interfaces/{row_id}")
def patch_interface(row_id: int, payload: InterfacePatch, db: Session = Depends(get_db)):
    row = _get(db, FitInterface, row_id, "رابط")
    changes = payload.model_dump(exclude_unset=True)
    if changes.get("key") and changes["key"] != row.key:
        used = (
            db.query(FitInterfaceValue.id).filter(FitInterfaceValue.interface_id == row.id).first()
            or db.query(ProductTypeField.id).filter(ProductTypeField.key == row.key).first()
            or any(row.key in _required_interface_keys(slot) for slot in db.query(BuilderSlot).all())
        )
        if used:
            raise HTTPException(status_code=409, detail="کلید رابطِ استفاده‌شده قابل تغییر نیست")
    new_kind = changes.get("kind", row.kind)
    if new_kind == "number":
        for value in db.query(FitInterfaceValue).filter(FitInterfaceValue.interface_id == row.id).all():
            _validate_value_code(new_kind, value.code)
    for key, value in changes.items():
        setattr(row, key, value)
    _commit(db, row)
    return _interface(row)


@router.delete("/interfaces/{row_id}")
def delete_interface(row_id: int, db: Session = Depends(get_db)):
    row = _get(db, FitInterface, row_id, "رابط")
    used_by_schema = db.query(ProductTypeField.id).filter(ProductTypeField.key == row.key).first()
    used_by_slots = any(row.key in _required_interface_keys(slot) for slot in db.query(BuilderSlot).all())
    if used_by_schema or used_by_slots:
        raise HTTPException(status_code=409, detail="رابطِ متصل به قالب یا اسلات را ابتدا از آن جدا کنید")
    value_ids = list(db.scalars(select(FitInterfaceValue.id).where(FitInterfaceValue.interface_id == row.id)))
    _delete_value_rules(db, value_ids)
    if value_ids:
        db.query(FitInterfaceValue).filter(FitInterfaceValue.id.in_(value_ids)).delete(synchronize_session=False)
    db.delete(row)
    _commit(db)
    return {"deleted": True}


@router.get("/values")
def list_values(interface_id: int | None = None, db: Session = Depends(get_db)):
    query = db.query(FitInterfaceValue)
    if interface_id is not None:
        query = query.filter(FitInterfaceValue.interface_id == interface_id)
    return [_value(row) for row in query.order_by(FitInterfaceValue.interface_id, FitInterfaceValue.sort_order, FitInterfaceValue.id)]


@router.get("/values/{row_id}")
def get_value(row_id: int, db: Session = Depends(get_db)):
    return _value(_get(db, FitInterfaceValue, row_id, "مقدار رابط"))


@router.post("/values")
def create_value(payload: ValueCreate, db: Session = Depends(get_db)):
    interface = _get(db, FitInterface, payload.interface_id, "رابط")
    _validate_value_code(interface.kind, payload.code)
    row = FitInterfaceValue(**payload.model_dump())
    db.add(row)
    _commit(db, row)
    return _value(row)


@router.patch("/values/{row_id}")
def patch_value(row_id: int, payload: ValuePatch, db: Session = Depends(get_db)):
    row = _get(db, FitInterfaceValue, row_id, "مقدار رابط")
    changes = payload.model_dump(exclude_unset=True)
    interface = _get(db, FitInterface, changes.get("interface_id", row.interface_id), "رابط")
    if "interface_id" in changes:
        if changes["interface_id"] != row.interface_id:
            referenced = db.query(SlotRule.id).filter(
                or_(SlotRule.value_a_id == row.id, SlotRule.value_b_id == row.id)
            ).first()
            if referenced:
                raise HTTPException(status_code=409, detail="رابطِ مقدارِ استفاده‌شده در قانون قابل تغییر نیست")
    _validate_value_code(interface.kind, changes.get("code", row.code))
    for key, value in changes.items():
        setattr(row, key, value)
    _commit(db, row)
    return _value(row)


@router.delete("/values/{row_id}")
def delete_value(row_id: int, db: Session = Depends(get_db)):
    row = _get(db, FitInterfaceValue, row_id, "مقدار رابط")
    _delete_value_rules(db, [row.id])
    db.delete(row)
    _commit(db)
    return {"deleted": True}


@router.get("/slots")
def list_slots(db: Session = Depends(get_db)):
    return [_slot(row) for row in db.query(BuilderSlot).order_by(BuilderSlot.sort_order, BuilderSlot.id)]


@router.get("/slots/{row_id}")
def get_slot(row_id: int, db: Session = Depends(get_db)):
    return _slot(_get(db, BuilderSlot, row_id, "اسلات"))


def _slot_data(data: dict) -> dict:
    if "required_interface_keys" in data:
        data["required_interface_keys_json"] = json.dumps(data.pop("required_interface_keys"), ensure_ascii=False)
    return data


def _validate_slot_interfaces(db: Session, required_json: str) -> None:
    keys = _json_list(required_json)
    if len(keys) != len(set(keys)):
        raise HTTPException(status_code=422, detail="کلیدهای رابط اسلات نباید تکراری باشند")
    known = set(db.scalars(select(FitInterface.key)))
    unknown = sorted(set(keys) - known)
    if unknown:
        raise HTTPException(status_code=422, detail={"unknown_interface_keys": unknown})


def _validate_value_code(kind: str, code: str) -> None:
    if kind == "number":
        try:
            value = Decimal(code)
        except (InvalidOperation, ValueError):
            raise HTTPException(status_code=422, detail="مقدار رابط عددی باید عدد معتبر باشد")
        if not value.is_finite():
            raise HTTPException(status_code=422, detail="مقدار رابط عددی باید متناهی باشد")


@router.post("/slots")
def create_slot(payload: SlotCreate, db: Session = Depends(get_db)):
    data = _slot_data(payload.model_dump())
    _validate_slot_interfaces(db, data.get("required_interface_keys_json", "[]"))
    row = BuilderSlot(**data)
    db.add(row)
    _commit(db, row)
    return _slot(row)


@router.patch("/slots/{row_id}")
def patch_slot(row_id: int, payload: SlotPatch, db: Session = Depends(get_db)):
    row = _get(db, BuilderSlot, row_id, "اسلات")
    data = _slot_data(payload.model_dump(exclude_unset=True))
    if "required_interface_keys_json" in data:
        _validate_slot_interfaces(db, data["required_interface_keys_json"])
    for key, value in data.items():
        setattr(row, key, value)
    _commit(db, row)
    return _slot(row)


@router.delete("/slots/{row_id}")
def delete_slot(row_id: int, db: Session = Depends(get_db)):
    row = _get(db, BuilderSlot, row_id, "اسلات")
    db.query(SlotRule).filter(or_(SlotRule.slot_a_id == row.id, SlotRule.slot_b_id == row.id)).delete(synchronize_session=False)
    db.delete(row)
    _commit(db)
    return {"deleted": True}


def _normalize_rule(db: Session, data: dict) -> dict:
    slot_a = _get(db, BuilderSlot, data["slot_a_id"], "اسلات")
    slot_b = _get(db, BuilderSlot, data["slot_b_id"], "اسلات")
    value_a = _get(db, FitInterfaceValue, data["value_a_id"], "مقدار رابط")
    value_b = _get(db, FitInterfaceValue, data["value_b_id"], "مقدار رابط")
    if slot_a.id == slot_b.id:
        raise HTTPException(status_code=422, detail="قانون باید بین دو اسلات متفاوت باشد")
    if not value_a.is_active or not value_b.is_active:
        raise HTTPException(status_code=422, detail="مقدار غیرفعال را نمی‌توان در قانون فعال به کار برد")
    interface_a = db.get(FitInterface, value_a.interface_id)
    interface_b = db.get(FitInterface, value_b.interface_id)
    if interface_a is None or interface_b is None:
        raise HTTPException(status_code=422, detail="رابط مقدار قانون پیدا نشد")
    if interface_a.key not in _required_interface_keys(slot_a) or interface_b.key not in _required_interface_keys(slot_b):
        raise HTTPException(status_code=422, detail="هر مقدار باید در فیلدهای رابط همان اسلات تعریف شده باشد")
    if slot_a.id > slot_b.id:
        data["slot_a_id"], data["slot_b_id"] = slot_b.id, slot_a.id
        data["value_a_id"], data["value_b_id"] = value_b.id, value_a.id
    return data


@router.get("/rules")
def list_rules(db: Session = Depends(get_db)):
    return [_rule(row) for row in db.query(SlotRule).order_by(SlotRule.id)]


@router.get("/rules/{row_id}")
def get_rule(row_id: int, db: Session = Depends(get_db)):
    return _rule(_get(db, SlotRule, row_id, "قانون"))


@router.post("/rules")
def create_rule(payload: RuleCreate, db: Session = Depends(get_db)):
    data = _normalize_rule(db, payload.model_dump())
    row = SlotRule(**data)
    db.add(row)
    _commit(db, row)
    return _rule(row)


@router.patch("/rules/{row_id}")
def patch_rule(row_id: int, payload: RulePatch, db: Session = Depends(get_db)):
    row = _get(db, SlotRule, row_id, "قانون")
    data = {"slot_a_id": row.slot_a_id, "value_a_id": row.value_a_id,
            "slot_b_id": row.slot_b_id, "value_b_id": row.value_b_id,
            **payload.model_dump(exclude_unset=True)}
    _normalize_rule(db, data)
    for key, value in data.items():
        setattr(row, key, value)
    _commit(db, row)
    return _rule(row)


@router.delete("/rules/{row_id}")
def delete_rule(row_id: int, db: Session = Depends(get_db)):
    row = _get(db, SlotRule, row_id, "قانون")
    db.delete(row)
    _commit(db)
    return {"deleted": True}


def _normalize_override(db: Session, data: dict) -> dict:
    product_a = _get(db, Product, data["product_a_id"], "محصول")
    product_b = _get(db, Product, data["product_b_id"], "محصول")
    if product_a.id == product_b.id:
        raise HTTPException(status_code=422, detail="دو محصول متفاوت انتخاب کن")
    if product_a.id > product_b.id:
        data["product_a_id"], data["product_b_id"] = product_b.id, product_a.id
    return data


@router.get("/overrides")
def list_overrides(db: Session = Depends(get_db)):
    return [_override(row) for row in db.query(CompatOverride).order_by(CompatOverride.id)]


@router.get("/overrides/{row_id}")
def get_override(row_id: int, db: Session = Depends(get_db)):
    return _override(_get(db, CompatOverride, row_id, "استثنای سازگاری"))


@router.post("/overrides")
def create_override(payload: OverrideCreate, db: Session = Depends(get_db)):
    data = _normalize_override(db, payload.model_dump())
    row = CompatOverride(**data)
    db.add(row)
    _commit(db, row)
    return _override(row)


@router.patch("/overrides/{row_id}")
def patch_override(row_id: int, payload: OverridePatch, db: Session = Depends(get_db)):
    row = _get(db, CompatOverride, row_id, "استثنای سازگاری")
    data = {"product_a_id": row.product_a_id, "product_b_id": row.product_b_id,
            **payload.model_dump(exclude_unset=True)}
    _normalize_override(db, data)
    for key, value in data.items():
        setattr(row, key, value)
    _commit(db, row)
    return _override(row)


@router.delete("/overrides/{row_id}")
def delete_override(row_id: int, db: Session = Depends(get_db)):
    row = _get(db, CompatOverride, row_id, "استثنای سازگاری")
    db.delete(row)
    _commit(db)
    return {"deleted": True}


def _specs(product: Product) -> dict:
    try:
        payload = json.loads(product.specs_json or "{}")
    except (TypeError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _spec_matches(specs: dict, key: str, code: str, kind: str) -> bool:
    candidate = specs.get(key)
    if candidate is None or str(candidate).strip() == "":
        return False
    if kind == "number":
        try:
            return Decimal(str(candidate)) == Decimal(code)
        except (InvalidOperation, ValueError):
            return False
    return str(candidate).strip() == code


def pair_status(db: Session, product_a_id: int, product_b_id: int) -> dict:
    """Resolve explicit overrides/rules, treating unrelated slot pairs as N/A."""
    product_a = db.get(Product, product_a_id)
    product_b = db.get(Product, product_b_id)
    if product_a is None or product_b is None:
        return {"status": "unknown", "reason_fa": "یکی از محصولات پیدا نشد", "source": "unknown"}
    if product_a_id == product_b_id:
        return {"status": "unknown", "reason_fa": "یک محصول را نمی‌توان با خودش آزمود", "source": "unknown"}
    if (
        not product_a.is_active or not product_b.is_active
        or product_a.deleted_at is not None or product_b.deleted_at is not None
    ):
        return {"status": "unknown", "reason_fa": "هر دو محصول باید فعال باشند", "source": "unknown"}

    lo, hi = sorted((product_a_id, product_b_id))
    override = db.query(CompatOverride).filter(
        CompatOverride.product_a_id == lo,
        CompatOverride.product_b_id == hi,
        CompatOverride.is_active.is_(True),
    ).first()
    if override:
        return {
            "status": override.status, "reason_fa": override.reason_fa,
            "source": "compat_override", "override_id": override.id,
        }

    slot_a = db.query(BuilderSlot).filter(
        BuilderSlot.product_type_key == product_a.product_type,
        BuilderSlot.is_active.is_(True),
    ).first()
    slot_b = db.query(BuilderSlot).filter(
        BuilderSlot.product_type_key == product_b.product_type,
        BuilderSlot.is_active.is_(True),
    ).first()
    if slot_a is None or slot_b is None or slot_a.id == slot_b.id:
        return {"status": "not_applicable", "reason_fa": "برای این جفت اسلات رابط یا قانون مشترکی تعریف نشده", "source": "not_applicable"}

    rules = db.query(SlotRule).filter(
        SlotRule.is_active.is_(True),
        or_(
            (SlotRule.slot_a_id == slot_a.id) & (SlotRule.slot_b_id == slot_b.id),
            (SlotRule.slot_a_id == slot_b.id) & (SlotRule.slot_b_id == slot_a.id),
        ),
    ).order_by(SlotRule.id).all()
    shared_keys = set(_json_list(slot_a.required_interface_keys_json)) & set(_json_list(slot_b.required_interface_keys_json))
    specs_a = _specs(product_a)
    specs_b = _specs(product_b)
    active_interface_keys = {
        key for (key,) in db.query(FitInterface.key).filter(FitInterface.is_active.is_(True)).all()
    }
    product_shared_keys = set(specs_a) & set(specs_b)
    has_shared_interface = bool((shared_keys | product_shared_keys) & active_interface_keys)
    if not rules and not has_shared_interface:
        return {"status": "not_applicable", "reason_fa": "برای این جفت اسلات رابط یا قانون مشترکی تعریف نشده", "source": "not_applicable"}
    values = {
        row.id: row for row in db.query(FitInterfaceValue).filter(
            FitInterfaceValue.is_active.is_(True)
        ).all()
    }
    interfaces = {
        row.id: row for row in db.query(FitInterface).filter(FitInterface.is_active.is_(True)).all()
    }
    for rule in rules:
        value_a = values.get(rule.value_a_id)
        value_b = values.get(rule.value_b_id)
        interface_a = interfaces.get(value_a.interface_id) if value_a else None
        interface_b = interfaces.get(value_b.interface_id) if value_b else None
        if interface_a is None or interface_b is None:
            continue
        if rule.slot_a_id == slot_a.id:
            matches = (
                _spec_matches(specs_a, interface_a.key, value_a.code, interface_a.kind)
                and _spec_matches(specs_b, interface_b.key, value_b.code, interface_b.kind)
            )
        else:
            matches = (
                _spec_matches(specs_a, interface_b.key, value_b.code, interface_b.kind)
                and _spec_matches(specs_b, interface_a.key, value_a.code, interface_a.kind)
            )
        if matches:
            return {
                "status": rule.status, "reason_fa": rule.reason_fa,
                "source": "slot_rule", "rule_id": rule.id,
                "slot_a": slot_a.key, "slot_b": slot_b.key,
            }

    return {"status": "unknown", "reason_fa": "برای این مقادیر هنوز قانون سازگاری ثبت نشده", "source": "unknown"}


@router.get("/coverage")
def coverage_report(db: Session = Depends(get_db)):
    results = []
    slots = db.query(BuilderSlot).filter(BuilderSlot.is_active.is_(True)).order_by(BuilderSlot.sort_order, BuilderSlot.id)
    for slot in slots:
        required = _json_list(slot.required_interface_keys_json)
        products = []
        if slot.product_type_key:
            products = db.query(Product).filter(
                Product.product_type == slot.product_type_key,
                Product.is_active.is_(True),
                Product.deleted_at.is_(None),
            ).order_by(Product.id).all()
        missing_products = []
        for product in products:
            specs = _specs(product)
            missing = [key for key in required if specs.get(key) is None or str(specs.get(key)).strip() == ""]
            if missing:
                missing_products.append({
                    "id": product.id, "sku": product.sku,
                    "name_fa": product.name_fa, "missing_interfaces": missing,
                })
        complete = len(products) - len(missing_products)
        coverage_percent = round(complete * 100 / len(products), 1) if products else None
        results.append({
            "slot_id": slot.id, "slot_key": slot.key, "label_fa": slot.label_fa,
            "kind": slot.kind, "is_optional": slot.is_optional,
            "required_interface_keys": required,
            "products_total": len(products), "products_complete": complete,
            "products_missing": len(missing_products), "coverage_percent": coverage_percent,
            "missing_products": missing_products,
        })
    return {"slots": results}


@router.post("/pair-test")
def test_pair(payload: PairTest, db: Session = Depends(get_db)):
    return pair_status(db, payload.product_a_id, payload.product_b_id)
