"""Configurable taste tests, private result storage, and retail-only recommendations."""
from __future__ import annotations

import json
import math
import uuid
from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.marketplace import offer_summary
from app.models import Product, ProductType, ProductTypeField
from app.security import optional_auth, require_admin
from app.taste.models import (
    TasteDimension, TasteOption, TasteProductTag, TasteQuestion, TasteResult,
    TasteSetting, TasteTagMap, TasteTest, TasteTypeRule,
)


public_router = APIRouter(prefix="/taste", tags=["taste-tests"])
admin_router = APIRouter(
    prefix="/admin/taste", tags=["taste-test-admin"], dependencies=[Depends(require_admin)]
)


class TestCreate(BaseModel):
    key: str = Field(min_length=1, max_length=32, pattern=r"^[a-z][a-z0-9_-]*$")
    title_fa: str = Field(min_length=1, max_length=160)
    description_fa: str = Field(default="", max_length=4000)
    enabled: bool = False
    sort_order: int = 0


class TestPatch(BaseModel):
    title_fa: str | None = Field(default=None, min_length=1, max_length=160)
    description_fa: str | None = Field(default=None, max_length=4000)
    enabled: bool | None = None
    sort_order: int | None = None


class QuestionCreate(BaseModel):
    key: str = Field(min_length=1, max_length=48, pattern=r"^[a-z][a-z0-9_-]*$")
    dimension_key: str = Field(min_length=1, max_length=48)
    label_fa: str = Field(min_length=1, max_length=255)
    answer_kind: Literal["single", "multiple"] = "single"
    skip_if_answered: bool = False
    allow_unsure: bool = True
    help_fa: str = Field(default="", max_length=4000)
    branch: dict[str, Any] = Field(default_factory=dict)
    is_active: bool = True
    sort_order: int = 0


class QuestionPatch(BaseModel):
    dimension_key: str | None = Field(default=None, min_length=1, max_length=48)
    label_fa: str | None = Field(default=None, min_length=1, max_length=255)
    answer_kind: Literal["single", "multiple"] | None = None
    skip_if_answered: bool | None = None
    allow_unsure: bool | None = None
    help_fa: str | None = Field(default=None, max_length=4000)
    branch: dict[str, Any] | None = None
    is_active: bool | None = None
    sort_order: int | None = None


class EffectIn(BaseModel):
    dimension_key: str = Field(min_length=1, max_length=48)
    tag_key: str = Field(min_length=1, max_length=64)
    mode: Literal["hard", "soft"]
    reason_fa: str = Field(default="", max_length=255)


class OptionCreate(BaseModel):
    value: str = Field(min_length=1, max_length=128)
    label_fa: str = Field(min_length=1, max_length=160)
    effects: list[EffectIn] = Field(default_factory=list)
    is_active: bool = True
    sort_order: int = 0


class OptionPatch(BaseModel):
    label_fa: str | None = Field(default=None, min_length=1, max_length=160)
    effects: list[EffectIn] | None = None
    is_active: bool | None = None
    sort_order: int | None = None


class ResultCreate(BaseModel):
    answers: dict[str, str | list[str]] = Field(default_factory=dict)


def _json_value(raw: str | None, fallback: Any) -> Any:
    try:
        return json.loads(raw or "")
    except (TypeError, json.JSONDecodeError):
        return fallback


def _encode(value: Any) -> str:
    try:
        return json.dumps(value, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="مقدار باید JSON معتبر باشد") from exc


def _commit(db: Session, row=None):
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail={"code": "taste_data_conflict"}) from exc
    if row is not None:
        db.refresh(row)
    return row


def _test_out(db: Session, row: TasteTest, *, include_questions: bool = False) -> dict[str, Any]:
    out = {
        "id": row.id, "key": row.key, "title_fa": row.title_fa,
        "description_fa": row.description_fa, "enabled": bool(row.enabled),
        "sort_order": row.sort_order,
    }
    if include_questions:
        out["questions"] = [_question_out(db, question) for question in db.query(TasteQuestion).filter(
            TasteQuestion.test_key == row.key
        ).order_by(TasteQuestion.sort_order, TasteQuestion.id)]
    return out


def _question_out(db: Session, row: TasteQuestion, *, include_inactive_options: bool = True) -> dict[str, Any]:
    options_query = db.query(TasteOption).filter(TasteOption.question_id == row.id)
    if not include_inactive_options:
        options_query = options_query.filter(TasteOption.is_active.is_(True))
    options = options_query.order_by(
        TasteOption.sort_order, TasteOption.id
    ).all()
    return {
        "id": row.id, "test_key": row.test_key, "key": row.key,
        "dimension_key": row.dimension_key, "label_fa": row.label_fa,
        "answer_kind": row.answer_kind, "skip_if_answered": bool(row.skip_if_answered),
        "allow_unsure": bool(row.allow_unsure), "help_fa": row.help_fa,
        "branch": _json_value(row.branch_json, {}), "is_active": bool(row.is_active),
        "sort_order": row.sort_order,
        "options": [{
            "id": option.id, "value": option.value, "label_fa": option.label_fa,
            "effects": _json_value(option.effects_json, []),
            "is_active": bool(option.is_active), "sort_order": option.sort_order,
        } for option in options],
    }


def _get_question(db: Session, question_id: int) -> TasteQuestion:
    row = db.get(TasteQuestion, question_id)
    if row is None:
        raise HTTPException(status_code=404, detail="پرسش پیدا نشد")
    return row


def _get_option(db: Session, option_id: int) -> TasteOption:
    row = db.get(TasteOption, option_id)
    if row is None:
        raise HTTPException(status_code=404, detail="گزینه پیدا نشد")
    return row


def _validate_dimension(db: Session, key: str) -> None:
    if db.query(TasteDimension.id).filter(TasteDimension.key == key).first() is None:
        raise HTTPException(status_code=422, detail={"code": "taste_dimension_not_found"})


def _validate_effects(db: Session, effects: list[EffectIn]) -> list[dict[str, Any]]:
    result = []
    for effect in effects:
        _validate_dimension(db, effect.dimension_key)
        result.append(effect.model_dump())
    return result


@admin_router.get("/tests")
def admin_list_tests(db: Session = Depends(get_db)):
    rows = db.query(TasteTest).order_by(TasteTest.sort_order, TasteTest.id).all()
    return [_test_out(db, row) for row in rows]


@admin_router.get("/tests/{test_key}")
def admin_get_test(test_key: str, db: Session = Depends(get_db)):
    row = db.query(TasteTest).filter(TasteTest.key == test_key).first()
    if row is None:
        raise HTTPException(status_code=404, detail="تست پیدا نشد")
    return _test_out(db, row, include_questions=True)


@admin_router.post("/tests")
def admin_create_test(payload: TestCreate, db: Session = Depends(get_db)):
    row = TasteTest(**payload.model_dump())
    db.add(row)
    _commit(db, row)
    return _test_out(db, row)


@admin_router.patch("/tests/{test_key}")
def admin_patch_test(test_key: str, payload: TestPatch, db: Session = Depends(get_db)):
    row = db.query(TasteTest).filter(TasteTest.key == test_key).first()
    if row is None:
        raise HTTPException(status_code=404, detail="تست پیدا نشد")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(row, key, value)
    _commit(db, row)
    return _test_out(db, row)


@admin_router.delete("/tests/{test_key}")
def admin_delete_test(test_key: str, db: Session = Depends(get_db)):
    row = db.query(TasteTest).filter(TasteTest.key == test_key).first()
    if row is None:
        raise HTTPException(status_code=404, detail="تست پیدا نشد")
    # Keep test keys and their questions stable for historical result rows. Disabling is
    # reversible and avoids cascading away results even if a new result arrives concurrently.
    row.enabled = False
    _commit(db, row)
    return {"deleted": False, "disabled": True}


@admin_router.post("/tests/{test_key}/questions")
def admin_create_question(test_key: str, payload: QuestionCreate, db: Session = Depends(get_db)):
    if db.query(TasteTest.id).filter(TasteTest.key == test_key).first() is None:
        raise HTTPException(status_code=404, detail="تست پیدا نشد")
    _validate_dimension(db, payload.dimension_key)
    values = payload.model_dump(exclude={"branch"})
    row = TasteQuestion(test_key=test_key, branch_json=_encode(payload.branch), **values)
    db.add(row)
    _commit(db, row)
    return _question_out(db, row)


@admin_router.patch("/questions/{question_id}")
def admin_patch_question(question_id: int, payload: QuestionPatch, db: Session = Depends(get_db)):
    row = _get_question(db, question_id)
    changes = payload.model_dump(exclude_unset=True)
    if "dimension_key" in changes:
        _validate_dimension(db, changes["dimension_key"])
        if changes["dimension_key"] == "budget" and row.dimension_key != "budget":
            _validate_budget_values(db, [option.value for option in _active_options(db, row)])
    if "branch" in changes:
        row.branch_json = _encode(changes.pop("branch"))
    for key, value in changes.items():
        setattr(row, key, value)
    _commit(db, row)
    return _question_out(db, row)


@admin_router.delete("/questions/{question_id}")
def admin_delete_question(question_id: int, db: Session = Depends(get_db)):
    row = _get_question(db, question_id)
    db.query(TasteOption).filter(TasteOption.question_id == row.id).delete(synchronize_session=False)
    db.delete(row)
    _commit(db)
    return {"deleted": True}


@admin_router.post("/questions/{question_id}/options")
def admin_create_option(question_id: int, payload: OptionCreate, db: Session = Depends(get_db)):
    question = _get_question(db, question_id)
    _validate_budget_option_value(db, question, payload.value)
    effects = _validate_effects(db, payload.effects)
    data = payload.model_dump(exclude={"effects"})
    row = TasteOption(question_id=question_id, effects_json=_encode(effects), **data)
    db.add(row)
    _commit(db, row)
    return {"id": row.id, "value": row.value, "label_fa": row.label_fa, "effects": effects,
            "is_active": row.is_active, "sort_order": row.sort_order}


@admin_router.patch("/options/{option_id}")
def admin_patch_option(option_id: int, payload: OptionPatch, db: Session = Depends(get_db)):
    row = _get_option(db, option_id)
    changes = payload.model_dump(exclude_unset=True)
    if changes.get("is_active") is True and not row.is_active:
        _validate_budget_option_value(db, _get_question(db, row.question_id), row.value)
    if "effects" in changes:
        changes["effects_json"] = _encode(_validate_effects(db, changes.pop("effects")))
    for key, value in changes.items():
        setattr(row, key, value)
    _commit(db, row)
    return {"id": row.id, "value": row.value, "label_fa": row.label_fa,
            "effects": _json_value(row.effects_json, []), "is_active": row.is_active,
            "sort_order": row.sort_order}


@admin_router.delete("/options/{option_id}")
def admin_delete_option(option_id: int, db: Session = Depends(get_db)):
    row = _get_option(db, option_id)
    db.delete(row)
    _commit(db)
    return {"deleted": True}


@admin_router.post("/preview/{test_key}")
def admin_preview_result(test_key: str, payload: ResultCreate, db: Session = Depends(get_db)):
    """Evaluate draft answers through the production scorer without storing a customer result."""
    test = db.query(TasteTest).filter(TasteTest.key == test_key).first()
    if test is None:
        raise HTTPException(status_code=404, detail="تست پیدا نشد")
    answers, profile = _normalize_answers(db, test_key, dict(payload.answers))
    return {"test_key": test_key, **_build_result_data(db, test_key, answers, profile), "saved": False}


def _feature_enabled() -> None:
    if not settings.feature_taste_test:
        raise HTTPException(status_code=404, detail="Taste tests are disabled")


def _public_test(db: Session, test_key: str) -> TasteTest:
    _feature_enabled()
    test = db.query(TasteTest).filter(TasteTest.key == test_key, TasteTest.enabled.is_(True)).first()
    if test is None:
        raise HTTPException(status_code=404, detail="تست در دسترس نیست")
    return test


def _public_test_payload(
    db: Session, test: TasteTest, user_id: int | None, guest_token: str | None,
    supplied_answers: dict[str, Any] | None = None,
) -> dict[str, Any]:
    test_key = test.key
    prefill = _prefill_answers(db, test_key, user_id, guest_token)
    branch_answers = {**prefill, **(supplied_answers or {})}
    questions = db.query(TasteQuestion).filter(
        TasteQuestion.test_key == test_key, TasteQuestion.is_active.is_(True)
    ).order_by(TasteQuestion.sort_order, TasteQuestion.id).all()
    out = _test_out(db, test)
    out["questions"] = [
        _question_out(db, question, include_inactive_options=False)
        for question in questions
        if _question_visible(db, question, branch_answers)
    ]
    out["prefill_answers"] = prefill
    return out


@public_router.get("/tests/{test_key}")
def public_get_test(
    test_key: str, db: Session = Depends(get_db), auth: dict | None = Depends(optional_auth),
    x_guest_token: str | None = Header(default=None, alias="X-Guest-Token"),
):
    test = _public_test(db, test_key)
    user_id, guest_token = _owner(auth, _guest_token(x_guest_token))
    return _public_test_payload(db, test, user_id, guest_token)


@public_router.post("/tests/{test_key}/questions")
def public_test_questions(
    test_key: str, payload: ResultCreate, db: Session = Depends(get_db),
    auth: dict | None = Depends(optional_auth),
    x_guest_token: str | None = Header(default=None, alias="X-Guest-Token"),
):
    test = _public_test(db, test_key)
    user_id, guest_token = _owner(auth, _guest_token(x_guest_token))
    return _public_test_payload(db, test, user_id, guest_token, payload.answers)


def _user_id(auth: dict | None) -> int | None:
    if not auth:
        return None
    try:
        value = int(auth.get("sub"))
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def _guest_token(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return str(uuid.UUID(value.strip()))
    except (AttributeError, ValueError):
        raise HTTPException(status_code=400, detail={"code": "invalid_guest_token"})


def _owner_filter(query, user_id: int | None, guest_token: str | None):
    if user_id is not None:
        return query.filter(TasteResult.user_realm == "customer", TasteResult.user_id == user_id)
    return query.filter(TasteResult.user_id.is_(None), TasteResult.guest_token == guest_token)


def _owner(auth: dict | None, guest_token: str | None) -> tuple[int | None, str | None]:
    user_id = _user_id(auth)
    if user_id is not None:
        return user_id, None
    return None, guest_token or str(uuid.uuid4())


def _active_options(db: Session, question: TasteQuestion) -> list[TasteOption]:
    return db.query(TasteOption).filter(
        TasteOption.question_id == question.id, TasteOption.is_active.is_(True)
    ).order_by(TasteOption.sort_order, TasteOption.id).all()


def _prefill_answers(
    db: Session, test_key: str, user_id: int | None, guest_token: str | None,
) -> dict[str, Any]:
    if user_id is None and guest_token is None:
        return {}
    results_query = db.query(TasteResult).filter(
        TasteResult.is_active.is_(True), TasteResult.test_key != test_key,
    )
    results = _owner_filter(results_query, user_id, guest_token).order_by(
        TasteResult.created_at.desc(), TasteResult.id.desc()
    ).all()
    dimensions = {
        (question.test_key, question.key): question.dimension_key
        for question in db.query(TasteQuestion).filter(TasteQuestion.is_active.is_(True))
    }
    prefill: dict[str, Any] = {}
    for result in results:
        prior_answers = _json_value(result.answers_json, {})
        if not isinstance(prior_answers, dict):
            continue
        for question_key, value in prior_answers.items():
            dimension = dimensions.get((result.test_key, question_key))
            if dimension and dimension not in prefill:
                prefill[dimension] = value
    return prefill


def _supports_strength(db: Session, test_type_key: str) -> bool:
    product_types = {row.product_type_key for row in db.query(TasteTypeRule).filter(
        TasteTypeRule.test_type_key == test_type_key,
        TasteTypeRule.rule_kind == "product_mapping",
        TasteTypeRule.is_active.is_(True),
        TasteTypeRule.product_type_key.is_not(None),
    )}
    if not product_types and db.query(ProductType.key).filter(ProductType.key == test_type_key).first():
        product_types.add(test_type_key)
    if not product_types:
        return False
    return db.query(ProductTypeField.id).filter(
        ProductTypeField.type_key.in_(product_types), ProductTypeField.key == "strength",
    ).first() is not None


def _question_visible(db: Session, question: TasteQuestion, answers: dict[str, Any]) -> bool:
    branch = _json_value(question.branch_json, {})
    if not isinstance(branch, dict) or not branch:
        return True
    if branch.get("when_type_has_strength") is True:
        selected_type = answers.get("type")
        if not isinstance(selected_type, str) or selected_type == "unsure":
            return False
        return _supports_strength(db, selected_type)
    return True


def _normalize_answers(db: Session, test_key: str, answers: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    questions = db.query(TasteQuestion).filter(
        TasteQuestion.test_key == test_key, TasteQuestion.is_active.is_(True)
    ).all()
    by_key = {question.key: question for question in questions}
    if any(key not in by_key for key in answers):
        raise HTTPException(status_code=422, detail={"code": "unknown_question"})
    normalized: dict[str, Any] = {}
    profile: dict[str, list[dict[str, Any]]] = {}
    for question_key, raw_value in answers.items():
        question = by_key[question_key]
        if not _question_visible(db, question, answers):
            raise HTTPException(status_code=422, detail={"code": "question_not_applicable", "question": question_key})
        values = raw_value if isinstance(raw_value, list) else [raw_value]
        if question.answer_kind == "single" and len(values) != 1:
            raise HTTPException(status_code=422, detail={"code": "single_answer_required", "question": question_key})
        if not values or any(not isinstance(value, str) or not value.strip() for value in values):
            raise HTTPException(status_code=422, detail={"code": "invalid_answer", "question": question_key})
        values = [value.strip() for value in values]
        if len(set(values)) != len(values):
            raise HTTPException(status_code=422, detail={"code": "duplicate_answer", "question": question_key})
        if "unsure" in values and len(values) > 1:
            raise HTTPException(status_code=422, detail={"code": "unsure_must_be_exclusive", "question": question_key})
        selected: list[str] = []
        options = {option.value: option for option in _active_options(db, question)}
        for value in values:
            if value == "unsure":
                if not question.allow_unsure:
                    raise HTTPException(status_code=422, detail={"code": "unsure_not_allowed", "question": question_key})
                selected.append(value)
                profile.setdefault(question.dimension_key, []).append({
                    "question_key": question.key, "question_fa": question.label_fa,
                    "value": value, "label_fa": "مطمئن نیستم", "reasons": [],
                })
                continue
            option = options.get(value)
            if option is None:
                raise HTTPException(status_code=422, detail={"code": "unknown_option", "question": question_key})
            selected.append(value)
            profile.setdefault(question.dimension_key, []).append({
                "question_key": question.key, "question_fa": question.label_fa,
                    "value": value, "label_fa": option.label_fa,
                    "reasons": [option.label_fa],
            })
        normalized[question_key] = selected if question.answer_kind == "multiple" else selected[0]
    return normalized, profile


def _effects_for_answers(db: Session, test_key: str, answers: dict[str, Any]) -> list[dict[str, Any]]:
    questions = {row.key: row for row in db.query(TasteQuestion).filter(
        TasteQuestion.test_key == test_key, TasteQuestion.is_active.is_(True)
    )}
    effects: list[dict[str, Any]] = []
    for question_key, raw_values in answers.items():
        question = questions.get(question_key)
        if question is None:
            continue
        values = raw_values if isinstance(raw_values, list) else [raw_values]
        for option in _active_options(db, question):
            if option.value not in values:
                continue
            rows = _json_value(option.effects_json, [])
            if isinstance(rows, dict):
                rows = rows.get("effects", [rows])
            if not isinstance(rows, list):
                continue
            for effect in rows:
                if isinstance(effect, dict) and effect.get("dimension_key") and effect.get("tag_key"):
                    effects.append({
                        "dimension_key": str(effect["dimension_key"]),
                        "tag_key": str(effect["tag_key"]),
                        "mode": effect.get("mode") if effect.get("mode") in {"hard", "soft"} else "soft",
                        "reason_fa": str(effect.get("reason_fa") or option.label_fa),
                    })
    return effects


def _type_rankings(db: Session, answers: dict[str, Any]) -> list[dict[str, Any]]:
    question_rows = db.query(TasteQuestion).all()
    dimension_by_question = {(row.test_key, row.key): row.dimension_key for row in question_rows}
    rules = db.query(TasteTypeRule).filter(
        TasteTypeRule.is_active.is_(True), TasteTypeRule.rule_kind == "answer_score"
    ).all()
    target_keys = {row.test_type_key for row in rules}
    if not target_keys:
        return []
    type_rows = db.query(TasteTest).filter(TasteTest.key.in_(target_keys)).all()
    type_info = {row.key: row.title_fa for row in type_rows}
    type_order = {row.key: row.sort_order for row in type_rows}
    mapping_rules = db.query(TasteTypeRule).filter(
        TasteTypeRule.is_active.is_(True),
        TasteTypeRule.rule_kind == "product_mapping",
        TasteTypeRule.test_type_key.in_(target_keys),
    ).all()
    mapped_types_by_target: dict[str, set[str]] = {}
    for rule in mapping_rules:
        if rule.product_type_key:
            mapped_types_by_target.setdefault(rule.test_type_key, set()).add(rule.product_type_key)
    mapped_product_types = {key for values in mapped_types_by_target.values() for key in values}
    in_stock_counts = {key: 0 for key in target_keys}
    if mapped_product_types:
        products = db.query(Product).filter(
            Product.product_type.in_(mapped_product_types), Product.is_active.is_(True),
            Product.deleted_at.is_(None), Product.is_demo.is_(False),
        ).all()
        summaries = offer_summary(db, [product.id for product in products], "retail")
        for product in products:
            if summaries.get(product.id, {}).get("available", 0) <= 0:
                continue
            for target, product_types in mapped_types_by_target.items():
                if product.product_type in product_types:
                    in_stock_counts[target] += 1
    option_labels = {}
    for question, option in db.query(TasteQuestion, TasteOption).join(
        TasteOption, TasteOption.question_id == TasteQuestion.id
    ).filter(TasteOption.is_active.is_(True)):
        option_labels[(question.test_key, question.key, option.value)] = option.label_fa
    rankings = []
    for target in target_keys:
        matched: list[tuple[TasteTypeRule, str]] = []
        for rule in rules:
            if rule.test_type_key != target:
                continue
            for test_key, question_key, value in _iter_answer_keys(answers):
                values = value if isinstance(value, list) else [value]
                if (dimension_by_question.get((test_key, question_key)) == rule.dimension_key
                        and rule.option_value in values):
                    matched.append((rule, option_labels.get((test_key, question_key, str(rule.option_value)), str(rule.option_value))))
        rankings.append({
            "test_type_key": target,
            "label_fa": type_info.get(target, target),
            "score": sum(float(rule.score or 0) for rule, _ in matched),
            "reasons": _unique([label for _, label in matched]),
        })
    return sorted(rankings, key=lambda row: (
        -row["score"], -in_stock_counts.get(row["test_type_key"], 0),
        type_order.get(row["test_type_key"], 2**31), row["label_fa"], row["test_type_key"],
    ))


def _iter_answer_keys(answers: dict[str, Any]):
    # The caller annotates question keys as "test_key:question_key" when combining results.
    for key, value in answers.items():
        if ":" in key:
            test_key, question_key = key.split(":", 1)
            yield test_key, question_key, value


def _unique(values: list[str]) -> list[str]:
    return list(dict.fromkeys(value for value in values if value))


def _product_tags(db: Session, products: list[Product]) -> dict[int, dict[str, dict[str, str]]]:
    if not products:
        return {}
    ids = [row.id for row in products]
    tags: dict[int, dict[str, dict[str, str]]] = {product_id: {} for product_id in ids}
    for row in db.query(TasteProductTag).filter(
        TasteProductTag.product_id.in_(ids), TasteProductTag.is_active.is_(True)
    ):
        tags[row.product_id].setdefault(row.dimension_key, {})[row.tag_key] = row.label_fa
    product_types = {row.product_type for row in products}
    maps = db.query(TasteTagMap).filter(
        TasteTagMap.product_type_key.in_(product_types), TasteTagMap.is_active.is_(True)
    ).all()
    by_type_field_value: dict[tuple[str, str, str], list[TasteTagMap]] = {}
    for mapping in maps:
        by_type_field_value.setdefault(
            (mapping.product_type_key, mapping.source_field_key, mapping.source_value.strip()), []
        ).append(mapping)
    for product in products:
        specs = _json_value(product.specs_json, {})
        if not isinstance(specs, dict):
            continue
        for field_key, raw in specs.items():
            values = raw if isinstance(raw, list) else [raw]
            for value in values:
                if value is None or isinstance(value, (dict, list)):
                    continue
                for mapping in by_type_field_value.get((product.product_type, field_key, str(value).strip()), []):
                    tags[product.id].setdefault(mapping.dimension_key, {})[mapping.tag_key] = mapping.label_fa
    return tags


def _budget_ranges(db: Session) -> list[dict[str, Any]]:
    row = db.query(TasteSetting).filter(
        TasteSetting.key == "budget_ranges", TasteSetting.is_active.is_(True)
    ).first()
    raw = _json_value(row.value_json, []) if row else []
    if isinstance(raw, dict):
        raw = raw.get("ranges", [])
    if not isinstance(raw, list):
        return []
    result = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        key = item.get("key")
        if not isinstance(key, str) or not key.strip():
            continue
        minimum, maximum = item.get("min_toman", 0), item.get("max_toman")
        if isinstance(minimum, bool) or not isinstance(minimum, int) or minimum < 0:
            continue
        if maximum is not None and (isinstance(maximum, bool) or not isinstance(maximum, int) or maximum < minimum):
            continue
        result.append({
            "key": key, "label_fa": str(item.get("label_fa") or key),
            "min_toman": minimum, "max_toman": maximum,
        })
    return result


def _validate_budget_values(db: Session, values: list[str]) -> None:
    allowed = {row["key"] for row in _budget_ranges(db)}
    if not allowed:
        raise HTTPException(status_code=422, detail={
            "code": "budget_ranges_unavailable",
            "message_fa": "ابتدا بازه‌های بودجهٔ معتبر را در تنظیمات تعریف و فعال کنید.",
        })
    if any(value not in allowed for value in values):
        raise HTTPException(status_code=422, detail={
            "code": "budget_range_not_configured",
            "message_fa": "گزینه‌های فعال باید با بازه‌های بودجه مطابقت داشته باشند؛ گزینه‌های نامعتبر را غیرفعال یا حذف کنید.",
        })


def _validate_budget_option_value(db: Session, question: TasteQuestion, value: str) -> None:
    if question.dimension_key == "budget":
        _validate_budget_values(db, [value])


def _selected_budget_range(db: Session, answers: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(answers, dict):
        return None
    budget_questions = db.query(TasteQuestion).filter(
        TasteQuestion.dimension_key == "budget", TasteQuestion.is_active.is_(True)
    ).all()
    selected = None
    for question in budget_questions:
        if question.key not in answers:
            continue
        value = answers[question.key]
        values = value if isinstance(value, list) else [value]
        selected = next((item for item in values if isinstance(item, str) and item != "unsure"), None)
        if selected:
            break
    if selected is None:
        return None
    return next((row for row in _budget_ranges(db) if row["key"] == selected), None)


def _recommendations(
    db: Session, test_key: str, effects: list[dict[str, Any]], answers: dict[str, Any] | None = None,
) -> dict[str, Any]:
    product_mappings = db.query(TasteTypeRule).filter(
        TasteTypeRule.is_active.is_(True), TasteTypeRule.rule_kind == "product_mapping"
    ).all()
    if test_key != "general":
        product_mappings = [row for row in product_mappings if row.test_type_key == test_key]
    mapped_types = {row.product_type_key for row in product_mappings if row.product_type_key}
    grouped: dict[str, list[dict[str, Any]]] = {}
    for effect in effects:
        grouped.setdefault(effect["dimension_key"], []).append(effect)
    configured_limit_row = db.query(TasteSetting).filter(
        TasteSetting.key == "recommendation_limit", TasteSetting.is_active.is_(True)
    ).first()
    try:
        limit = int(_json_value(configured_limit_row.value_json, 0)) if configured_limit_row else 0
    except (TypeError, ValueError):
        limit = 0
    if limit <= 0 or not mapped_types or not grouped:
        return {"configured": bool(limit > 0 and mapped_types), "by_dimension": []}
    budget = _selected_budget_range(db, answers)
    products = db.query(Product).filter(
        Product.product_type.in_(mapped_types), Product.is_active.is_(True),
        Product.deleted_at.is_(None), Product.is_demo.is_(False),
    ).order_by(Product.id).all()
    summaries = offer_summary(db, [row.id for row in products], "retail")
    products = [row for row in products if summaries.get(row.id, {}).get("available", 0) > 0]
    tags = _product_tags(db, products)
    output = []
    for dimension, dimension_effects in grouped.items():
        hard = {row["tag_key"] for row in dimension_effects if row["mode"] == "hard"}
        soft = {row["tag_key"] for row in dimension_effects if row["mode"] == "soft"}
        candidates = []
        for product in products:
            product_tags = tags.get(product.id, {}).get(dimension, {})
            matched_hard = hard.intersection(product_tags)
            if hard and not matched_hard:
                continue
            matched_soft = soft.intersection(product_tags)
            if not matched_soft and not matched_hard:
                continue
            summary = summaries.get(product.id, {})
            price = summary.get("price_toman")
            price = int(price) if price and price > 0 and not product.price_on_request else None
            if budget is not None and (
                price is None or price < budget["min_toman"]
                or (budget["max_toman"] is not None and price > budget["max_toman"])
            ):
                continue
            reasons = _unique([
                row["reason_fa"] for row in dimension_effects
                if row["tag_key"] in matched_hard.union(matched_soft)
            ])
            candidates.append({
                "id": product.id, "name_fa": product.name_fa, "slug": product.slug,
                "image_path": product.image_path, "product_type": product.product_type,
                "price_toman": price, "available": int(summary.get("available") or 0),
                "reasons": reasons, "score": len(matched_soft),
            })
        candidates.sort(key=lambda row: (-row["score"], row["price_toman"] is None,
                                         row["price_toman"] if row["price_toman"] is not None else math.inf,
                                         row["id"]))
        output.append({"dimension_key": dimension, "items": candidates[:limit]})
    return {"configured": True, "by_dimension": output}


def _build_result_data(db: Session, test_key: str, answers: dict[str, Any], profile: dict[str, Any]) -> dict[str, Any]:
    effects = _effects_for_answers(db, test_key, answers)
    # Prefix keys so questions shared by different tests remain distinct when ranking types.
    rank_answers = {f"{test_key}:{key}": value for key, value in answers.items()}
    recommendations = _recommendations(db, test_key, effects, answers)
    if test_key == "general":
        target_keys = sorted({row.test_type_key for row in db.query(TasteTypeRule).filter(
            TasteTypeRule.is_active.is_(True), TasteTypeRule.rule_kind == "product_mapping"
        )})
        recommendations["by_type"] = [{
            "test_type_key": target,
            "by_dimension": _recommendations(db, target, effects, answers)["by_dimension"],
        } for target in target_keys]
    return {
        "profile": profile,
        "type_rankings": _type_rankings(db, rank_answers),
        "recommendations": recommendations,
    }


def _result_out(row: TasteResult) -> dict[str, Any]:
    return {
        "id": row.id, "test_key": row.test_key,
        "answers": _json_value(row.answers_json, {}),
        "profile": _json_value(row.profile_json, {}),
        "recommendations": _json_value(row.recs_snapshot_json, {}),
        "is_active": bool(row.is_active), "created_at": row.created_at.isoformat() if row.created_at else None,
    }


@public_router.post("/tests/{test_key}/result")
def create_result(
    test_key: str,
    payload: ResultCreate,
    db: Session = Depends(get_db),
    auth: dict | None = Depends(optional_auth),
    x_guest_token: str | None = Header(default=None, alias="X-Guest-Token"),
):
    _public_test(db, test_key)
    user_id, guest_token = _owner(auth, _guest_token(x_guest_token))
    answers_input = dict(payload.answers)
    prefill = _prefill_answers(db, test_key, user_id, guest_token)
    for question in db.query(TasteQuestion).filter(
        TasteQuestion.test_key == test_key, TasteQuestion.is_active.is_(True),
        TasteQuestion.skip_if_answered.is_(True),
    ):
        if question.key not in answers_input and question.dimension_key in prefill and _question_visible(db, question, answers_input):
            answers_input[question.key] = prefill[question.dimension_key]
    answers, profile = _normalize_answers(db, test_key, answers_input)
    calculated = _build_result_data(db, test_key, answers, profile)
    now = datetime.now(timezone.utc)
    for attempt in range(2):
        query = db.query(TasteResult).filter(TasteResult.user_realm == "customer", TasteResult.test_key == test_key, TasteResult.is_active.is_(True))
        existing = _owner_filter(query, user_id, guest_token).first()
        if existing:
            existing.is_active = False
            existing.replaced_at = now
        row = TasteResult(
            user_id=user_id, user_realm="customer", guest_token=guest_token, test_key=test_key,
            answers_json=_encode(answers), profile_json=_encode(calculated["profile"]),
            recs_snapshot_json=_encode({key: value for key, value in calculated.items() if key != "profile"}),
            is_active=True, created_at=now,
        )
        db.add(row)
        try:
            db.commit()
            db.refresh(row)
            out = _result_out(row)
            if user_id is None:
                out["guest_token"] = guest_token
            return out
        except IntegrityError:
            db.rollback()
            if attempt:
                raise HTTPException(status_code=409, detail={"code": "taste_result_conflict"})
    raise HTTPException(status_code=409, detail={"code": "taste_result_conflict"})


@public_router.get("/me/results")
def list_my_results(
    db: Session = Depends(get_db), auth: dict | None = Depends(optional_auth),
    x_guest_token: str | None = Header(default=None, alias="X-Guest-Token"),
):
    _feature_enabled()
    user_id = _user_id(auth)
    token = _guest_token(x_guest_token)
    if user_id is None and token is None:
        return []
    query = db.query(TasteResult).filter(TasteResult.is_active.is_(True))
    rows = _owner_filter(query, user_id, token).order_by(TasteResult.created_at.desc(), TasteResult.id.desc()).all()
    return [_result_out(row) for row in rows]


@public_router.delete("/me/results/{test_key}")
def delete_my_result(
    test_key: str, db: Session = Depends(get_db), auth: dict | None = Depends(optional_auth),
    x_guest_token: str | None = Header(default=None, alias="X-Guest-Token"),
):
    _feature_enabled()
    user_id = _user_id(auth)
    token = _guest_token(x_guest_token)
    if user_id is None and token is None:
        raise HTTPException(status_code=404, detail="نتیجه پیدا نشد")
    query = db.query(TasteResult).filter(TasteResult.test_key == test_key, TasteResult.is_active.is_(True))
    row = _owner_filter(query, user_id, token).first()
    if row is None:
        raise HTTPException(status_code=404, detail="نتیجه پیدا نشد")
    row.is_active = False
    row.replaced_at = datetime.now(timezone.utc)
    _commit(db, row)
    return {"deleted": True}


def _utc(value: datetime | None) -> datetime:
    if value is None:
        return datetime.min.replace(tzinfo=timezone.utc)
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


@public_router.post("/results/claim")
def claim_guest_results(
    db: Session = Depends(get_db), auth: dict | None = Depends(optional_auth),
    x_guest_token: str | None = Header(default=None, alias="X-Guest-Token"),
):
    _feature_enabled()
    user_id = _user_id(auth)
    guest_token = _guest_token(x_guest_token)
    if user_id is None:
        raise HTTPException(status_code=401, detail="برای پیوند نتیجه‌ها وارد حساب شوید")
    if guest_token is None:
        return {"claimed_count": 0, "superseded_count": 0}
    guests = db.query(TasteResult).filter(
        TasteResult.user_id.is_(None), TasteResult.guest_token == guest_token,
        TasteResult.is_active.is_(True),
    ).order_by(TasteResult.created_at, TasteResult.id).all()
    claimed = 0
    superseded = 0
    now = datetime.now(timezone.utc)
    for guest in guests:
        current = db.query(TasteResult).filter(
            TasteResult.user_realm == "customer", TasteResult.user_id == user_id, TasteResult.test_key == guest.test_key,
            TasteResult.is_active.is_(True),
        ).first()
        if current and (_utc(current.created_at), current.id) >= (_utc(guest.created_at), guest.id):
            guest.is_active = False
            guest.replaced_at = now
            superseded += 1
        elif current:
            current.is_active = False
            current.replaced_at = now
            claimed += 1
        else:
            claimed += 1
        guest.user_id = user_id
        guest.guest_token = None
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(status_code=409, detail={"code": "taste_result_claim_conflict"}) from exc
    return {"claimed_count": claimed, "superseded_count": superseded}


@public_router.get("/me/recommendations")
def my_recommendations(
    db: Session = Depends(get_db), auth: dict | None = Depends(optional_auth),
    x_guest_token: str | None = Header(default=None, alias="X-Guest-Token"),
):
    _feature_enabled()
    user_id = _user_id(auth)
    token = _guest_token(x_guest_token)
    if user_id is None and token is None:
        return {"tests": []}
    query = db.query(TasteResult).filter(TasteResult.is_active.is_(True))
    rows = _owner_filter(query, user_id, token).order_by(TasteResult.created_at.desc(), TasteResult.id.desc()).all()
    return {"tests": [{
        "test_key": row.test_key,
        "profile": _json_value(row.profile_json, {}),
        "recommendations": _build_result_data(
            db, row.test_key, _json_value(row.answers_json, {}), _json_value(row.profile_json, {})
        )["recommendations"],
        "created_at": row.created_at.isoformat() if row.created_at else None,
    } for row in rows]}


@public_router.get("/settings")
def public_settings(db: Session = Depends(get_db)):
    _feature_enabled()
    rows = {row.key: row for row in db.query(TasteSetting).filter(TasteSetting.is_active.is_(True))}
    retake = _json_value(rows["retake_after_days"].value_json, None) if "retake_after_days" in rows else None
    limit = _json_value(rows["recommendation_limit"].value_json, None) if "recommendation_limit" in rows else None
    budget_ranges = _budget_ranges(db)
    if isinstance(retake, bool) or not isinstance(retake, int) or retake <= 0:
        retake = None
    if isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0:
        limit = None
    return {"retake_after_days": retake, "recommendation_limit": limit, "budget_ranges": budget_ranges}
