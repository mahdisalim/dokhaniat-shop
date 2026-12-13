"""Seed stable taste dimensions and disabled, editable test drafts."""
import json
from pathlib import Path

from app.taste.models import TasteDimension, TasteOption, TasteQuestion, TasteTest


DIMENSIONS = (
    ("type", "نوع محصول"),
    ("session", "سبک مصرف"),
    ("social", "جمع یا تنهایی"),
    ("intensity", "شدت"),
    ("convenience", "سهولت"),
    ("ritual", "آیین مصرف"),
    ("flavor_family", "خانوادهٔ طعم"),
    ("flavor_notes", "یادداشت طعم"),
    ("strength", "قدرت"),
    ("budget", "بودجه"),
    ("format", "فرمت"),
)


def seed_taste_data(db) -> dict[str, int]:
    """Insert missing dimension keys without replacing administrator changes."""
    created = 0
    for sort_order, (key, label_fa) in enumerate(DIMENSIONS, start=1):
        row = db.query(TasteDimension).filter(TasteDimension.key == key).first()
        if row is None:
            db.add(TasteDimension(key=key, label_fa=label_fa, is_active=True, sort_order=sort_order * 10))
            created += 1
    db.flush()
    return {"dimensions_created": created}


def seed_taste_tests(db, content_path: Path | None = None) -> dict[str, int]:
    """Insert missing disabled tests/questions/options without replacing admin edits."""
    import yaml

    path = content_path or Path(__file__).resolve().parents[2] / "content" / "verticals" / "tobacco" / "taste-tests.yaml"
    if not path.is_file():
        return {"tests_created": 0, "questions_created": 0, "options_created": 0}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    created = {"tests_created": 0, "questions_created": 0, "options_created": 0}
    for test_data in data.get("tests", []):
        test_key = str(test_data.get("key") or "").strip()
        if not test_key:
            continue
        test = db.query(TasteTest).filter(TasteTest.key == test_key).first()
        if test is None:
            test = TasteTest(
                key=test_key,
                title_fa=str(test_data.get("title_fa") or test_key),
                description_fa=str(test_data.get("description_fa") or ""),
                enabled=False,
                sort_order=int(test_data.get("sort_order") or 0),
            )
            db.add(test)
            db.flush()
            created["tests_created"] += 1
        for question_data in test_data.get("questions", []):
            question_key = str(question_data.get("key") or "").strip()
            if not question_key:
                continue
            question = db.query(TasteQuestion).filter(
                TasteQuestion.test_key == test_key, TasteQuestion.key == question_key,
            ).first()
            if question is None:
                question = TasteQuestion(
                    test_key=test_key,
                    key=question_key,
                    dimension_key=str(question_data.get("dimension_key") or "type"),
                    label_fa=str(question_data.get("label_fa") or question_key),
                    answer_kind=str(question_data.get("answer_kind") or "single"),
                    skip_if_answered=bool(question_data.get("skip_if_answered", False)),
                    allow_unsure=bool(question_data.get("allow_unsure", True)),
                    help_fa=str(question_data.get("help_fa") or ""),
                    branch_json=json.dumps(question_data.get("branch_json") or {}, ensure_ascii=False),
                    is_active=True,
                    sort_order=int(question_data.get("sort_order") or 0),
                )
                db.add(question)
                db.flush()
                created["questions_created"] += 1
            for option_data in question_data.get("options", []):
                value = str(option_data.get("value") or "").strip()
                if not value:
                    continue
                existing = db.query(TasteOption.id).filter(
                    TasteOption.question_id == question.id, TasteOption.value == value,
                ).first()
                if existing:
                    continue
                db.add(TasteOption(
                    question_id=question.id,
                    value=value,
                    label_fa=str(option_data.get("label_fa") or value),
                    effects_json=json.dumps(option_data.get("effects") or [], ensure_ascii=False),
                    is_active=True,
                    sort_order=int(option_data.get("sort_order") or 0),
                ))
                created["options_created"] += 1
    db.flush()
    return created
