"""Admin CRUD and tag-coverage reporting for taste data."""
import json
import math
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Product, ProductType, ProductTypeField
from app.security import require_admin
from app.taste.models import (
    TasteDimension, TasteOption, TasteProductTag, TasteQuestion, TasteSetting, TasteTagMap, TasteTypeRule,
)


router = APIRouter(
    prefix="/admin/taste",
    tags=["taste-admin"],
    dependencies=[Depends(require_admin)],
)
RuleKind = Literal["product_mapping", "answer_score"]


class DimensionCreate(BaseModel):
    key: str = Field(min_length=1, max_length=48, pattern=r"^[a-z][a-z0-9_]*$")
    label_fa: str = Field(min_length=1, max_length=128)
    is_active: bool = True
    sort_order: int = 0


class DimensionPatch(BaseModel):
    key: str | None = Field(default=None, min_length=1, max_length=48, pattern=r"^[a-z][a-z0-9_]*$")
    label_fa: str | None = Field(default=None, min_length=1, max_length=128)
    is_active: bool | None = None
    sort_order: int | None = None


class TagMapCreate(BaseModel):
    product_type_key: str = Field(min_length=1, max_length=32)
    source_field_key: str = Field(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_]*$")
    source_value: str = Field(min_length=1, max_length=128)
    dimension_key: str = Field(min_length=1, max_length=48, pattern=r"^[a-z][a-z0-9_]*$")
    tag_key: str = Field(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_-]*$")
    label_fa: str = Field(min_length=1, max_length=128)
    is_active: bool = True
    sort_order: int = 0


class TagMapPatch(BaseModel):
    product_type_key: str | None = Field(default=None, min_length=1, max_length=32)
    source_field_key: str | None = Field(default=None, min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_]*$")
    source_value: str | None = Field(default=None, min_length=1, max_length=128)
    dimension_key: str | None = Field(default=None, min_length=1, max_length=48, pattern=r"^[a-z][a-z0-9_]*$")
    tag_key: str | None = Field(default=None, min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_-]*$")
    label_fa: str | None = Field(default=None, min_length=1, max_length=128)
    is_active: bool | None = None
    sort_order: int | None = None


class ProductTagCreate(BaseModel):
    product_id: int = Field(gt=0)
    dimension_key: str = Field(min_length=1, max_length=48, pattern=r"^[a-z][a-z0-9_]*$")
    tag_key: str = Field(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_-]*$")
    label_fa: str = Field(min_length=1, max_length=128)
    is_active: bool = True
    sort_order: int = 0


class ProductTagPatch(BaseModel):
    product_id: int | None = Field(default=None, gt=0)
    dimension_key: str | None = Field(default=None, min_length=1, max_length=48, pattern=r"^[a-z][a-z0-9_]*$")
    tag_key: str | None = Field(default=None, min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_-]*$")
    label_fa: str | None = Field(default=None, min_length=1, max_length=128)
    is_active: bool | None = None
    sort_order: int | None = None


class TypeRuleCreate(BaseModel):
    test_type_key: str = Field(min_length=1, max_length=32, pattern=r"^[a-z][a-z0-9_-]*$")
    rule_kind: RuleKind
    product_type_key: str | None = Field(default=None, max_length=32)
    dimension_key: str | None = Field(default=None, max_length=48, pattern=r"^[a-z][a-z0-9_]*$")
    option_value: str | None = Field(default=None, max_length=128)
    score: float | None = None
    is_active: bool = True
    sort_order: int = 0


class TypeRulePatch(BaseModel):
    test_type_key: str | None = Field(default=None, min_length=1, max_length=32, pattern=r"^[a-z][a-z0-9_-]*$")
    rule_kind: RuleKind | None = None
    product_type_key: str | None = Field(default=None, max_length=32)
    dimension_key: str | None = Field(default=None, max_length=48, pattern=r"^[a-z][a-z0-9_]*$")
    option_value: str | None = Field(default=None, max_length=128)
    score: float | None = None
    is_active: bool | None = None
    sort_order: int | None = None


class SettingCreate(BaseModel):
    key: str = Field(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_]*$")
    value: Any
    is_active: bool = True


class SettingPatch(BaseModel):
    value: Any = None
    is_active: bool | None = None


def _get(db: Session, model, key, label: str):
    row = db.get(model, key)
    if row is None:
        raise HTTPException(status_code=404, detail=f"{label} پیدا نشد")
    return row


def _dimension_by_key(db: Session, key: str) -> TasteDimension:
    row = db.query(TasteDimension).filter(TasteDimension.key == key).first()
    if row is None:
        raise HTTPException(status_code=422, detail="بُعد طعم پیدا نشد")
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


def _clean_label(value: str, label: str) -> str:
    cleaned = (value or "").strip()
    if not cleaned:
        raise HTTPException(status_code=422, detail=f"{label} نمی‌تواند خالی باشد")
    return cleaned


def _dimension(row: TasteDimension) -> dict:
    return {"id": row.id, "key": row.key, "label_fa": row.label_fa,
            "is_active": row.is_active, "sort_order": row.sort_order}


def _tag_map(row: TasteTagMap) -> dict:
    return {
        "id": row.id, "product_type_key": row.product_type_key,
        "source_field_key": row.source_field_key, "source_value": row.source_value,
        "dimension_key": row.dimension_key, "tag_key": row.tag_key,
        "label_fa": row.label_fa, "is_active": row.is_active, "sort_order": row.sort_order,
    }


def _product_tag(row: TasteProductTag) -> dict:
    return {
        "id": row.id, "product_id": row.product_id, "dimension_key": row.dimension_key,
        "tag_key": row.tag_key, "label_fa": row.label_fa,
        "is_active": row.is_active, "sort_order": row.sort_order,
    }


def _type_rule(row: TasteTypeRule) -> dict:
    return {
        "id": row.id, "test_type_key": row.test_type_key, "rule_kind": row.rule_kind,
        "product_type_key": row.product_type_key, "dimension_key": row.dimension_key,
        "option_value": row.option_value, "score": row.score,
        "is_active": row.is_active, "sort_order": row.sort_order,
    }


def _setting(row: TasteSetting) -> dict:
    try:
        value = json.loads(row.value_json)
    except (TypeError, json.JSONDecodeError):
        value = None
    return {"key": row.key, "value": value, "is_active": row.is_active}


def _encode_json(value: Any) -> str:
    try:
        return json.dumps(value, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="مقدار باید JSON معتبر باشد") from exc


@router.get("/dimensions")
def list_dimensions(db: Session = Depends(get_db)):
    rows = db.query(TasteDimension).order_by(TasteDimension.sort_order, TasteDimension.id).all()
    return [_dimension(row) for row in rows]


@router.get("/dimensions/{row_id}")
def get_dimension(row_id: int, db: Session = Depends(get_db)):
    return _dimension(_get(db, TasteDimension, row_id, "بُعد طعم"))


@router.post("/dimensions")
def create_dimension(payload: DimensionCreate, db: Session = Depends(get_db)):
    data = payload.model_dump()
    data["label_fa"] = _clean_label(data["label_fa"], "عنوان")
    row = TasteDimension(**data)
    db.add(row)
    _commit(db, row)
    return _dimension(row)


@router.patch("/dimensions/{row_id}")
def patch_dimension(row_id: int, payload: DimensionPatch, db: Session = Depends(get_db)):
    row = _get(db, TasteDimension, row_id, "بُعد طعم")
    changes = payload.model_dump(exclude_unset=True)
    if "label_fa" in changes:
        changes["label_fa"] = _clean_label(changes["label_fa"], "عنوان")
    for key, value in changes.items():
        setattr(row, key, value)
    _commit(db, row)
    return _dimension(row)


@router.delete("/dimensions/{row_id}")
def delete_dimension(row_id: int, db: Session = Depends(get_db)):
    row = _get(db, TasteDimension, row_id, "بُعد طعم")
    for model in (TasteTagMap, TasteProductTag, TasteTypeRule):
        db.query(model).filter(model.dimension_key == row.key).delete(synchronize_session=False)
    question_ids = [item.id for item in db.query(TasteQuestion.id).filter(TasteQuestion.dimension_key == row.key)]
    if question_ids:
        db.query(TasteOption).filter(TasteOption.question_id.in_(question_ids)).delete(synchronize_session=False)
        db.query(TasteQuestion).filter(TasteQuestion.id.in_(question_ids)).delete(synchronize_session=False)
    db.delete(row)
    _commit(db)
    return {"deleted": True}


def _normalize_tag_map(db: Session, data: dict) -> dict:
    product_type = (data.get("product_type_key") or "").strip()
    if not db.query(ProductType.id).filter(ProductType.key == product_type).first():
        raise HTTPException(status_code=422, detail="نوع محصول پیدا نشد")
    _dimension_by_key(db, data.get("dimension_key"))
    field_key = (data.get("source_field_key") or "").strip()
    if not db.query(ProductTypeField.id).filter(
        ProductTypeField.type_key.in_([product_type, "_common"]), ProductTypeField.key == field_key
    ).first():
        raise HTTPException(status_code=422, detail="فیلد مبدأ در قالب مشخصات محصول تعریف نشده است")
    data["product_type_key"] = product_type
    data["source_field_key"] = field_key
    data["source_value"] = _clean_label(data.get("source_value"), "مقدار مبدأ")
    data["tag_key"] = (data.get("tag_key") or "").strip()
    data["label_fa"] = _clean_label(data.get("label_fa"), "عنوان برچسب")
    return data


@router.get("/tag-maps")
def list_tag_maps(product_type_key: str | None = None, db: Session = Depends(get_db)):
    query = db.query(TasteTagMap)
    if product_type_key:
        query = query.filter(TasteTagMap.product_type_key == product_type_key)
    return [_tag_map(row) for row in query.order_by(TasteTagMap.product_type_key, TasteTagMap.sort_order, TasteTagMap.id)]


@router.get("/tag-maps/{row_id}")
def get_tag_map(row_id: int, db: Session = Depends(get_db)):
    return _tag_map(_get(db, TasteTagMap, row_id, "نگاشت برچسب"))


@router.post("/tag-maps")
def create_tag_map(payload: TagMapCreate, db: Session = Depends(get_db)):
    data = _normalize_tag_map(db, payload.model_dump())
    row = TasteTagMap(**data)
    db.add(row)
    _commit(db, row)
    return _tag_map(row)


@router.patch("/tag-maps/{row_id}")
def patch_tag_map(row_id: int, payload: TagMapPatch, db: Session = Depends(get_db)):
    row = _get(db, TasteTagMap, row_id, "نگاشت برچسب")
    data = {**_tag_map(row), **payload.model_dump(exclude_unset=True)}
    data.pop("id", None)
    data.pop("created_at", None)
    data = _normalize_tag_map(db, data)
    for key, value in data.items():
        setattr(row, key, value)
    _commit(db, row)
    return _tag_map(row)


@router.delete("/tag-maps/{row_id}")
def delete_tag_map(row_id: int, db: Session = Depends(get_db)):
    row = _get(db, TasteTagMap, row_id, "نگاشت برچسب")
    db.delete(row)
    _commit(db)
    return {"deleted": True}


def _normalize_product_tag(db: Session, data: dict) -> dict:
    if not db.query(Product.id).filter(Product.id == data.get("product_id")).first():
        raise HTTPException(status_code=422, detail="محصول پیدا نشد")
    _dimension_by_key(db, data.get("dimension_key"))
    data["tag_key"] = (data.get("tag_key") or "").strip()
    data["label_fa"] = _clean_label(data.get("label_fa"), "عنوان برچسب")
    return data


@router.get("/product-tags")
def list_product_tags(product_id: int | None = None, db: Session = Depends(get_db)):
    query = db.query(TasteProductTag)
    if product_id is not None:
        query = query.filter(TasteProductTag.product_id == product_id)
    return [_product_tag(row) for row in query.order_by(TasteProductTag.product_id, TasteProductTag.sort_order, TasteProductTag.id)]


@router.get("/product-tags/{row_id}")
def get_product_tag(row_id: int, db: Session = Depends(get_db)):
    return _product_tag(_get(db, TasteProductTag, row_id, "برچسب محصول"))


@router.post("/product-tags")
def create_product_tag(payload: ProductTagCreate, db: Session = Depends(get_db)):
    data = _normalize_product_tag(db, payload.model_dump())
    row = TasteProductTag(**data)
    db.add(row)
    _commit(db, row)
    return _product_tag(row)


@router.patch("/product-tags/{row_id}")
def patch_product_tag(row_id: int, payload: ProductTagPatch, db: Session = Depends(get_db)):
    row = _get(db, TasteProductTag, row_id, "برچسب محصول")
    data = {**_product_tag(row), **payload.model_dump(exclude_unset=True)}
    data.pop("id", None)
    data.pop("created_at", None)
    data = _normalize_product_tag(db, data)
    for key, value in data.items():
        setattr(row, key, value)
    _commit(db, row)
    return _product_tag(row)


@router.delete("/product-tags/{row_id}")
def delete_product_tag(row_id: int, db: Session = Depends(get_db)):
    row = _get(db, TasteProductTag, row_id, "برچسب محصول")
    db.delete(row)
    _commit(db)
    return {"deleted": True}


def _normalize_type_rule(db: Session, data: dict) -> dict:
    kind = data.get("rule_kind")
    data["test_type_key"] = (data.get("test_type_key") or "").strip()
    if kind == "product_mapping":
        product_type_key = (data.get("product_type_key") or "").strip()
        if not product_type_key or not db.query(ProductType.id).filter(ProductType.key == product_type_key).first():
            raise HTTPException(status_code=422, detail="نوع محصول برای نگاشت پیدا نشد")
        if data.get("dimension_key") is not None or data.get("option_value") is not None or data.get("score") is not None:
            raise HTTPException(status_code=422, detail="نگاشت نوع محصول نباید فیلد امتیاز پاسخ داشته باشد")
        data["product_type_key"] = product_type_key
    elif kind == "answer_score":
        if data.get("product_type_key") is not None:
            raise HTTPException(status_code=422, detail="قانون امتیاز پاسخ نباید نوع محصول داشته باشد")
        _dimension_by_key(db, data.get("dimension_key"))
        data["option_value"] = _clean_label(data.get("option_value"), "مقدار گزینه")
        if data.get("score") is None or not math.isfinite(data["score"]):
            raise HTTPException(status_code=422, detail="امتیاز باید عددی متناهی باشد")
    else:
        raise HTTPException(status_code=422, detail="نوع قانون نامعتبر است")
    return data


@router.get("/type-rules")
def list_type_rules(test_type_key: str | None = None, db: Session = Depends(get_db)):
    query = db.query(TasteTypeRule)
    if test_type_key:
        query = query.filter(TasteTypeRule.test_type_key == test_type_key)
    return [_type_rule(row) for row in query.order_by(TasteTypeRule.test_type_key, TasteTypeRule.sort_order, TasteTypeRule.id)]


@router.get("/type-rules/{row_id}")
def get_type_rule(row_id: int, db: Session = Depends(get_db)):
    return _type_rule(_get(db, TasteTypeRule, row_id, "قانون نوع"))


@router.post("/type-rules")
def create_type_rule(payload: TypeRuleCreate, db: Session = Depends(get_db)):
    data = _normalize_type_rule(db, payload.model_dump())
    row = TasteTypeRule(**data)
    db.add(row)
    _commit(db, row)
    return _type_rule(row)


@router.patch("/type-rules/{row_id}")
def patch_type_rule(row_id: int, payload: TypeRulePatch, db: Session = Depends(get_db)):
    row = _get(db, TasteTypeRule, row_id, "قانون نوع")
    data = {**_type_rule(row), **payload.model_dump(exclude_unset=True)}
    data.pop("id", None)
    data.pop("created_at", None)
    data = _normalize_type_rule(db, data)
    for key, value in data.items():
        setattr(row, key, value)
    _commit(db, row)
    return _type_rule(row)


@router.delete("/type-rules/{row_id}")
def delete_type_rule(row_id: int, db: Session = Depends(get_db)):
    row = _get(db, TasteTypeRule, row_id, "قانون نوع")
    db.delete(row)
    _commit(db)
    return {"deleted": True}


@router.get("/settings")
def list_settings(db: Session = Depends(get_db)):
    return [_setting(row) for row in db.query(TasteSetting).order_by(TasteSetting.key)]


@router.get("/settings/{key}")
def get_setting(key: str, db: Session = Depends(get_db)):
    return _setting(_get(db, TasteSetting, key, "تنظیم"))


@router.post("/settings")
def create_setting(payload: SettingCreate, db: Session = Depends(get_db)):
    row = TasteSetting(
        key=payload.key,
        value_json=_encode_json(payload.value),
        is_active=payload.is_active,
    )
    db.add(row)
    _commit(db, row)
    return _setting(row)


@router.patch("/settings/{key}")
def patch_setting(key: str, payload: SettingPatch, db: Session = Depends(get_db)):
    row = _get(db, TasteSetting, key, "تنظیم")
    changes = payload.model_dump(exclude_unset=True)
    if "value" in changes:
        row.value_json = _encode_json(changes["value"])
    if "is_active" in changes:
        row.is_active = changes["is_active"]
    _commit(db, row)
    return _setting(row)


@router.delete("/settings/{key}")
def delete_setting(key: str, db: Session = Depends(get_db)):
    row = _get(db, TasteSetting, key, "تنظیم")
    db.delete(row)
    _commit(db)
    return {"deleted": True}


def _specs(product: Product) -> dict:
    try:
        data = json.loads(product.specs_json or "{}")
    except (TypeError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


@router.get("/coverage")
def tag_coverage_report(db: Session = Depends(get_db)):
    """Report effective tag coverage per active catalog product type."""
    dimensions = db.query(TasteDimension).filter(TasteDimension.is_active.is_(True)).order_by(
        TasteDimension.sort_order, TasteDimension.id
    ).all()
    active_dimension_keys = {dimension.key for dimension in dimensions}
    mappings = db.query(TasteTagMap).filter(TasteTagMap.is_active.is_(True)).all()
    mappings_by_type: dict[str, dict[tuple[str, str], set[str]]] = {}
    for mapping in mappings:
        if mapping.dimension_key not in active_dimension_keys:
            continue
        key = (mapping.source_field_key, mapping.source_value.strip())
        mappings_by_type.setdefault(mapping.product_type_key, {}).setdefault(key, set()).add(mapping.dimension_key)

    product_mappings: dict[str, list[str]] = {}
    for rule in db.query(TasteTypeRule).filter(
        TasteTypeRule.is_active.is_(True), TasteTypeRule.rule_kind == "product_mapping"
    ):
        product_mappings.setdefault(rule.product_type_key, []).append(rule.test_type_key)

    report = []
    for product_type in db.query(ProductType).filter(ProductType.is_active.is_(True)).order_by(
        ProductType.sort_order, ProductType.id
    ):
        products = db.query(Product).filter(
            Product.product_type == product_type.key,
            Product.is_active.is_(True),
            Product.deleted_at.is_(None),
            Product.is_demo.is_(False),
        ).order_by(Product.id).all()
        product_ids = [product.id for product in products]
        manual_tags_by_product: dict[int, set[str]] = {}
        if product_ids and active_dimension_keys:
            for tag in db.query(TasteProductTag).filter(
                TasteProductTag.product_id.in_(product_ids), TasteProductTag.is_active.is_(True),
                TasteProductTag.dimension_key.in_(active_dimension_keys),
            ):
                manual_tags_by_product.setdefault(tag.product_id, set()).add(tag.dimension_key)

        dim_counts = {dimension.key: 0 for dimension in dimensions}
        manual_tagged = 0
        mapped_tagged = 0
        tagged_products = 0
        product_maps = mappings_by_type.get(product_type.key, {})
        for product in products:
            manual_dimensions = manual_tags_by_product.get(product.id, set())
            if manual_dimensions:
                manual_tagged += 1
            effective = set(manual_dimensions)
            specs = _specs(product)
            for field_key, raw_value in specs.items():
                values = raw_value if isinstance(raw_value, list) else [raw_value]
                for source_value in values:
                    if source_value is None or isinstance(source_value, (dict, list)):
                        continue
                    effective.update(product_maps.get((field_key, str(source_value).strip()), set()))
            if effective - set(manual_dimensions):
                mapped_tagged += 1
            if effective:
                tagged_products += 1
            for key in dim_counts:
                if key in effective:
                    dim_counts[key] += 1

        total = len(products)
        report.append({
            "product_type_key": product_type.key,
            "label_fa": product_type.label_fa,
            "test_type_keys": sorted(set(product_mappings.get(product_type.key, []))),
            "active_products": total,
            "tagged_products": tagged_products,
            "products_missing_tags": total - tagged_products,
            "manual_tagged_products": manual_tagged,
            "mapped_tagged_products": mapped_tagged,
            "coverage_percent": round(tagged_products * 100 / total, 1) if total else None,
            "dimensions": [
                {
                    "dimension_key": dimension.key,
                    "products_tagged": dim_counts[dimension.key],
                    "coverage_percent": round(dim_counts[dimension.key] * 100 / total, 1) if total else None,
                }
                for dimension in dimensions
            ],
        })
    return {"product_types": report}
