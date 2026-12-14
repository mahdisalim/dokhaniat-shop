"""Taste schema keys, admin-managed data, type rules and coverage reporting."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "test-secret")

import jwt
import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import settings
from app.db import Base, get_db
from app.main import app
from app.models import Category, Offer, Product, ProductType, ProductTypeField, Vendor
from app.taste.models import (
    TasteDimension, TasteOption, TasteProductTag, TasteQuestion, TasteResult,
    TasteSetting, TasteTagMap, TasteTest, TasteTypeRule,
)
from app.taste.seed import DIMENSIONS, seed_taste_data, seed_taste_tests


ROOT = Path(__file__).resolve().parents[3]
SCHEMA = ROOT / "services/catalog/content/verticals/tobacco/product-schema.yaml"
engine = create_engine(
    "sqlite+pysqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
client = TestClient(app)


def _db():
    db = Session()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(autouse=True)
def fresh_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    previous = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = _db
    yield
    if previous is None:
        app.dependency_overrides.pop(get_db, None)
    else:
        app.dependency_overrides[get_db] = previous


def _headers():
    token = jwt.encode(
        {"sub": "1", "role": "admin", "type": "access"},
        os.environ["JWT_SECRET"],
        algorithm="HS256",
    )
    return {"Authorization": f"Bearer {token}"}


def _customer_headers():
    token = jwt.encode(
        {"sub": "1", "role": "customer", "type": "access"},
        os.environ["JWT_SECRET"],
        algorithm="HS256",
    )
    return {"Authorization": f"Bearer {token}"}


def _product(sku: str, product_type: str, specs: dict, *, active: bool = True, deleted_at=None, demo=False):
    return Product(
        sku=sku,
        name_fa=f"محصول {sku}",
        product_type=product_type,
        specs_json=json.dumps(specs, ensure_ascii=False),
        is_active=active,
        is_demo=demo,
        deleted_at=deleted_at,
    )


def _add_type(db, key="hookah-tobacco"):
    if not db.query(ProductType).filter_by(key=key).first():
        db.add(ProductType(key=key, label_fa=key, is_active=True, sort_order=1))
        db.flush()
    for field_key, kind in (("flavor", "enum"), ("flavor_notes", "multi")):
        if not db.query(ProductTypeField).filter_by(type_key=key, key=field_key).first():
            db.add(ProductTypeField(
                type_key=key,
                key=field_key,
                label_fa=field_key,
                kind=kind,
                options_json="[]",
                group_fa="طعم",
                filterable=True,
            ))


def test_schema_adds_strength_and_empty_admin_vocabulary_for_flavor_notes(monkeypatch):
    monkeypatch.setenv("PRODUCT_SCHEMA_PATH", str(SCHEMA))
    from app.plan_seed import seed_schema

    db = Session()
    try:
        db.add(Category(slug="hookah", name_fa="قلیان", sort_order=1))
        db.commit()
        seed_schema(db)
        fields = {(field.type_key, field.key): field for field in db.query(ProductTypeField).all()}
        assert fields[("hookah-tobacco", "strength")].kind == "enum"
        assert fields[("hookah-tobacco", "strength")].options_json == "[]"

        schema = yaml.safe_load(SCHEMA.read_text(encoding="utf-8"))
        flavor_types = next(field["types"] for field in schema["fields"] if field["key"] == "flavor")
        flavor_notes = next(field for field in schema["fields"] if field["key"] == "flavor_notes")
        assert flavor_notes["types"] == flavor_types
        assert flavor_notes["kind"] == "multi"
        assert flavor_notes["options"] == []
        assert fields[("hookah-tobacco", "flavor_notes")].kind == "multi"
        assert fields[("hookah-tobacco", "flavor_notes")].options_json == "[]"
    finally:
        db.close()


def test_seed_adds_dimension_keys_only_and_preserves_admin_edits():
    db = Session()
    try:
        assert seed_taste_data(db) == {"dimensions_created": len(DIMENSIONS)}
        db.commit()
        assert {row.key for row in db.query(TasteDimension).all()} == {key for key, _ in DIMENSIONS}
        assert db.query(TasteTagMap).count() == 0
        assert db.query(TasteProductTag).count() == 0
        assert db.query(TasteTypeRule).count() == 0
        assert db.query(TasteSetting).count() == 0

        row = db.query(TasteDimension).filter_by(key="flavor_notes").one()
        row.label_fa = "عنوان ویرایش‌شده"
        row.is_active = False
        db.commit()
        assert seed_taste_data(db) == {"dimensions_created": 0}
        db.commit()
        saved = db.query(TasteDimension).filter_by(key="flavor_notes").one()
        assert (saved.label_fa, saved.is_active) == ("عنوان ویرایش‌شده", False)
    finally:
        db.close()


def test_admin_crud_for_all_taste_data_and_admin_guard():
    headers = _headers()
    assert client.get("/admin/taste/dimensions").status_code == 401
    db = Session()
    try:
        _add_type(db)
        seed_taste_data(db)
        db.commit()
    finally:
        db.close()

    dimension = client.post("/admin/taste/dimensions", headers=headers, json={
        "key": "admin_dimension", "label_fa": "بُعد مدیر",
    })
    assert dimension.status_code == 200, dimension.text
    dimension_id = dimension.json()["id"]
    assert client.get(f"/admin/taste/dimensions/{dimension_id}", headers=headers).status_code == 200
    assert client.patch(f"/admin/taste/dimensions/{dimension_id}", headers=headers, json={
        "label_fa": "عنوان تازه",
    }).json()["label_fa"] == "عنوان تازه"

    mapped = client.post("/admin/taste/tag-maps", headers=headers, json={
        "product_type_key": "hookah-tobacco", "source_field_key": "flavor",
        "source_value": "example-source-value", "dimension_key": "flavor_family",
        "tag_key": "example-family", "label_fa": "خانواده نمونه",
    })
    assert mapped.status_code == 200, mapped.text
    map_id = mapped.json()["id"]
    assert client.get(f"/admin/taste/tag-maps/{map_id}", headers=headers).status_code == 200
    assert client.patch(f"/admin/taste/tag-maps/{map_id}", headers=headers, json={
        "label_fa": "خانواده ویرایش‌شده",
    }).json()["label_fa"] == "خانواده ویرایش‌شده"

    db = Session()
    product = _product("TASTE-CRUD", "hookah-tobacco", {"flavor": "example-source-value"})
    db.add(product)
    db.commit()
    product_id = product.id
    db.close()
    product_tag = client.post("/admin/taste/product-tags", headers=headers, json={
        "product_id": product_id, "dimension_key": "strength", "tag_key": "example-strength",
        "label_fa": "قدرت نمونه",
    })
    assert product_tag.status_code == 200, product_tag.text
    tag_id = product_tag.json()["id"]
    assert client.get(f"/admin/taste/product-tags/{tag_id}", headers=headers).status_code == 200
    assert client.patch(f"/admin/taste/product-tags/{tag_id}", headers=headers, json={
        "is_active": False,
    }).json()["is_active"] is False

    rule = client.post("/admin/taste/type-rules", headers=headers, json={
        "test_type_key": "hookah", "rule_kind": "product_mapping", "product_type_key": "hookah-tobacco",
    })
    assert rule.status_code == 200, rule.text
    rule_id = rule.json()["id"]
    assert client.get(f"/admin/taste/type-rules/{rule_id}", headers=headers).status_code == 200
    assert client.patch(f"/admin/taste/type-rules/{rule_id}", headers=headers, json={
        "is_active": False,
    }).json()["is_active"] is False
    scored = client.post("/admin/taste/type-rules", headers=headers, json={
        "test_type_key": "hookah", "rule_kind": "answer_score", "dimension_key": "type",
        "option_value": "hookah", "score": 1,
    })
    assert scored.status_code == 200, scored.text
    assert scored.json()["score"] == 1
    assert client.get("/admin/taste/type-rules", headers=headers).status_code == 200

    setting = client.post("/admin/taste/settings", headers=headers, json={
        "key": "retake_after_days", "value": None, "is_active": False,
    })
    assert setting.status_code == 200, setting.text
    assert client.get("/admin/taste/settings/retake_after_days", headers=headers).json()["value"] is None
    assert client.patch("/admin/taste/settings/retake_after_days", headers=headers, json={
        "value": 60, "is_active": True,
    }).json() == {"key": "retake_after_days", "value": 60, "is_active": True}

    for path in (
        f"/admin/taste/tag-maps/{map_id}", f"/admin/taste/product-tags/{tag_id}",
        f"/admin/taste/type-rules/{rule_id}", "/admin/taste/type-rules/2",
        "/admin/taste/settings/retake_after_days", f"/admin/taste/dimensions/{dimension_id}",
    ):
        response = client.delete(path, headers=headers)
        assert response.status_code == 200, (path, response.text)


def test_coverage_counts_active_manual_and_mapped_tags_by_product_type():
    headers = _headers()
    db = Session()
    try:
        _add_type(db)
        seed_taste_data(db)
        db.add_all([
            _product("TASTE-MAPPED", "hookah-tobacco", {"flavor_notes": ["example-source-value"]}),
            _product("TASTE-MANUAL", "hookah-tobacco", {}),
            _product("TASTE-MISSING", "hookah-tobacco", {}),
            _product("TASTE-INACTIVE", "hookah-tobacco", {}, active=False),
            _product("TASTE-DELETED", "hookah-tobacco", {}, deleted_at=datetime.now(timezone.utc)),
            _product("TASTE-DEMO", "hookah-tobacco", {}, demo=True),
        ])
        db.commit()
        manual = db.query(Product).filter_by(sku="TASTE-MANUAL").one()
        db.add_all([
            TasteTagMap(
                product_type_key="hookah-tobacco", source_field_key="flavor_notes",
                source_value="example-source-value", dimension_key="flavor_family",
                tag_key="example-family", label_fa="خانواده نمونه", is_active=True,
            ),
            TasteProductTag(
                product_id=manual.id, dimension_key="strength", tag_key="example-strength",
                label_fa="قدرت نمونه", is_active=True,
            ),
            TasteTypeRule(
                test_type_key="hookah", rule_kind="product_mapping",
                product_type_key="hookah-tobacco", is_active=True,
            ),
        ])
        db.commit()
    finally:
        db.close()

    response = client.get("/admin/taste/coverage", headers=headers)
    assert response.status_code == 200, response.text
    row = next(item for item in response.json()["product_types"] if item["product_type_key"] == "hookah-tobacco")
    assert row["test_type_keys"] == ["hookah"]
    assert row["active_products"] == 3
    assert row["tagged_products"] == 2
    assert row["products_missing_tags"] == 1
    assert row["manual_tagged_products"] == 1
    assert row["mapped_tagged_products"] == 1
    assert row["coverage_percent"] == pytest.approx(66.7)
    dimensions = {item["dimension_key"]: item for item in row["dimensions"]}
    assert dimensions["flavor_family"]["products_tagged"] == 1
    assert dimensions["strength"]["products_tagged"] == 1


def _seed_taste_test_shells(*, enabled=("general", "hookah")):
    db = Session()
    try:
        seed_taste_data(db)
        seed_taste_tests(db)
        for key in enabled:
            db.query(TasteTest).filter_by(key=key).one().enabled = True
        db.commit()
    finally:
        db.close()


def test_taste_test_seed_is_disabled_idempotent_and_preserves_admin_edits():
    db = Session()
    try:
        seed_taste_data(db)
        first = seed_taste_tests(db)
        db.commit()
        assert first["tests_created"] == 5
        assert {row.key for row in db.query(TasteTest).all()} == {"general", "hookah", "pipe", "vape", "cigarette"}
        assert db.query(TasteTest).filter(TasteTest.enabled.is_(True)).count() == 0
        assert db.query(TasteQuestion).filter(TasteQuestion.allow_unsure.is_(False)).count() == 0

        test = db.query(TasteTest).filter_by(key="general").one()
        question = db.query(TasteQuestion).filter_by(test_key="general", key="social").one()
        test.enabled = True
        test.title_fa = "عنوان ویرایش‌شده"
        question.label_fa = "پرسش ویرایش‌شده"
        db.commit()

        assert seed_taste_tests(db) == {"tests_created": 0, "questions_created": 0, "options_created": 0}
        db.commit()
        assert test.enabled is True and test.title_fa == "عنوان ویرایش‌شده"
        assert question.label_fa == "پرسش ویرایش‌شده"
    finally:
        db.close()


def test_taste_api_feature_gate_and_admin_guard(monkeypatch):
    _seed_taste_test_shells()
    monkeypatch.setattr(settings, "feature_taste_test", False)
    assert client.get("/taste/tests/general").status_code == 404
    assert client.get("/admin/taste/tests").status_code == 401
    assert client.get("/admin/taste/tests", headers=_headers()).status_code == 200

    monkeypatch.setattr(settings, "feature_taste_test", True)
    public = client.get("/taste/tests/general")
    assert public.status_code == 200, public.text
    assert public.json()["enabled"] is True


def test_taste_builder_event_counters_are_aggregated_and_reject_personal_fields(monkeypatch):
    monkeypatch.setattr(settings, "feature_taste_test", True)
    monkeypatch.setattr(settings, "feature_hookah_builder", False)
    event = {"event": "taste_start", "test_key": "general", "entry_key": "test_page"}
    assert client.post("/taste-builder/events", json=event).status_code == 202
    assert client.post("/taste-builder/events", json=event).status_code == 202
    assert client.post("/taste-builder/events", json={**event, "email": "private@example.test"}).status_code == 422
    assert client.post("/taste-builder/events", json={"event": "builder_start"}).status_code == 404

    assert client.get("/admin/taste-builder/events").status_code == 401
    report = client.get("/admin/taste-builder/events", headers=_headers())
    assert report.status_code == 200, report.text
    payload = report.json()
    assert payload["summary"] == [{"event": "taste_start", "count": 2}]
    assert payload["items"][0]["test_key"] == "general"
    assert payload["items"][0]["entry_key"] == "test_page"
    assert "private@example.test" not in report.text


def test_taste_builder_events_are_rate_limited_per_client(monkeypatch):
    from app.taste import events_api

    monkeypatch.setattr(settings, "feature_taste_test", True)
    monkeypatch.setattr(events_api, "EVENT_RATE_LIMIT", 2)
    event = {"event": "taste_start", "test_key": "general", "entry_key": "test_page"}
    headers = {"X-Real-IP": "198.51.100.27"}

    assert client.post("/taste-builder/events", json=event, headers=headers).status_code == 202
    assert client.post("/taste-builder/events", json=event, headers=headers).status_code == 202
    limited = client.post("/taste-builder/events", json=event, headers=headers)
    assert limited.status_code == 429
    assert limited.json()["detail"]["code"] == "rate_limited"
    assert int(limited.headers["Retry-After"]) > 0


def test_admin_taste_preview_uses_scorer_without_persisting_customer_result():
    _seed_taste_test_shells()
    response = client.post("/admin/taste/preview/general", headers=_headers(), json={"answers": {}})
    assert response.status_code == 200, response.text
    assert response.json()["saved"] is False
    assert response.json()["test_key"] == "general"
    db = Session()
    try:
        assert db.query(TasteResult).count() == 0
    finally:
        db.close()


def test_delete_test_with_results_disables_it_and_preserves_results():
    _seed_taste_test_shells()
    db = Session()
    try:
        db.add(TasteResult(
            guest_token="00000000-0000-4000-8000-000000000007",
            test_key="hookah",
            answers_json="{}",
            profile_json="{}",
            recs_snapshot_json="{}",
        ))
        db.commit()
    finally:
        db.close()

    response = client.delete("/admin/taste/tests/hookah", headers=_headers())
    assert response.status_code == 200, response.text
    assert response.json() == {"deleted": False, "disabled": True}
    db = Session()
    try:
        assert db.query(TasteResult).filter_by(test_key="hookah").count() == 1
        assert db.query(TasteTest).filter_by(key="hookah").one().enabled is False
        assert db.query(TasteQuestion).filter_by(test_key="hookah").count() > 0
    finally:
        db.close()


def test_guest_results_replace_claim_newest_and_can_be_deleted(monkeypatch):
    _seed_taste_test_shells(enabled=("general",))
    monkeypatch.setattr(settings, "feature_taste_test", True)
    guest_token = "84f181e8-f02c-495a-92e8-4db837f9c2be"
    guest_headers = {"X-Guest-Token": guest_token}
    account_headers = _customer_headers()

    first_user = client.post("/taste/tests/general/result", headers=account_headers,
                             json={"answers": {"type": "vape", "session": "long"}})
    assert first_user.status_code == 200, first_user.text
    first_guest = client.post("/taste/tests/general/result", headers=guest_headers,
                              json={"answers": {"type": "hookah", "session": "short"}})
    assert first_guest.status_code == 200, first_guest.text
    latest_guest = client.post("/taste/tests/general/result", headers=guest_headers,
                               json={"answers": {"type": "pipe", "session": "medium"}})
    assert latest_guest.status_code == 200, latest_guest.text
    assert latest_guest.json()["guest_token"] == guest_token
    assert latest_guest.json()["answers"]["type"] == "pipe"
    assert len(client.get("/taste/me/results", headers=guest_headers).json()) == 1

    claimed = client.post("/taste/results/claim", headers={**account_headers, **guest_headers})
    assert claimed.status_code == 200, claimed.text
    assert claimed.json() == {"claimed_count": 1, "superseded_count": 0}
    assert client.get("/taste/me/results", headers=guest_headers).json() == []
    account_results = client.get("/taste/me/results", headers=account_headers)
    assert account_results.status_code == 200
    assert len(account_results.json()) == 1
    assert account_results.json()[0]["answers"]["type"] == "pipe"

    db = Session()
    try:
        rows = db.query(TasteResult).filter_by(test_key="general").all()
        assert sum(row.is_active for row in rows if row.user_id == 1) == 1
        assert sum(row.is_active for row in rows) == 1
    finally:
        db.close()

    deleted = client.delete("/taste/me/results/general", headers=account_headers)
    assert deleted.status_code == 200, deleted.text
    assert client.get("/taste/me/results", headers=account_headers).json() == []


def test_shared_answer_prefill_stays_visible_and_is_used_by_result(monkeypatch):
    _seed_taste_test_shells()
    monkeypatch.setattr(settings, "feature_taste_test", True)
    guest_headers = {"X-Guest-Token": "a4a70435-27d7-416e-9b04-7c4fc30677ab"}
    general = client.post("/taste/tests/general/result", headers=guest_headers,
                          json={"answers": {"social": "group"}})
    assert general.status_code == 200, general.text

    specialized = client.get("/taste/tests/hookah", headers=guest_headers)
    assert specialized.status_code == 200, specialized.text
    data = specialized.json()
    assert data["prefill_answers"]["social"] == "group"
    assert any(question["key"] == "social" for question in data["questions"])

    result = client.post("/taste/tests/hookah/result", headers=guest_headers, json={
        "answers": {"purchase_path": "first", "occasion": "home"},
    })
    assert result.status_code == 200, result.text
    assert result.json()["answers"]["social"] == "group"
    assert result.json()["profile"]["social"][0]["label_fa"] == "جمعی"


def test_branch_json_filters_strength_by_selected_type_on_api(monkeypatch):
    _seed_taste_test_shells(enabled=("general",))
    monkeypatch.setattr(settings, "feature_taste_test", True)
    db = Session()
    try:
        db.add(ProductType(key="hookah-tobacco", label_fa="تنباکوی قلیان", is_active=True, sort_order=1))
        db.add(ProductTypeField(
            type_key="hookah-tobacco", key="strength", label_fa="قدرت", kind="enum",
            options_json='["light","medium","strong"]', group_fa="طعم", filterable=True,
        ))
        db.add(TasteTypeRule(
            test_type_key="hookah", rule_kind="product_mapping", product_type_key="hookah-tobacco",
        ))
        db.commit()
    finally:
        db.close()

    baseline = client.get("/taste/tests/general")
    hookah = client.post("/taste/tests/general/questions", json={"answers": {"type": "hookah"}})
    pipe = client.post("/taste/tests/general/questions", json={"answers": {"type": "pipe"}})
    unsure = client.post("/taste/tests/general/questions", json={"answers": {"type": "unsure"}})
    assert baseline.status_code == hookah.status_code == pipe.status_code == unsure.status_code == 200
    def question_keys(response):
        return {row["key"] for row in response.json()["questions"]}

    assert "strength" not in question_keys(baseline)
    assert "strength" in question_keys(hookah)
    assert "strength" not in question_keys(pipe)
    assert "strength" not in question_keys(unsure)

    invalid = client.post("/taste/tests/general/result", json={
        "answers": {"type": "pipe", "strength": "medium"},
    })
    assert invalid.status_code == 422
    assert invalid.json()["detail"]["code"] == "question_not_applicable"


def test_taste_engine_uses_admin_rules_and_only_recommends_tagged_retail_products(monkeypatch):
    _seed_taste_test_shells(enabled=("general",))
    monkeypatch.setattr(settings, "feature_taste_test", True)
    db = Session()
    try:
        db.add(ProductType(key="hookah-tobacco", label_fa="تنباکوی قلیان", is_active=True, sort_order=1))
        question = TasteQuestion(
            test_key="general", key="flavor", dimension_key="flavor_family",
            label_fa="خانوادهٔ طعم", answer_kind="single", allow_unsure=True, is_active=True,
        )
        db.add(question)
        db.flush()
        db.add(TasteOption(
            question_id=question.id, value="bright", label_fa="روشن و میوه‌ای", is_active=True,
            effects_json=json.dumps([
                {"dimension_key": "flavor_family", "tag_key": "fruit", "mode": "soft", "reason_fa": "طعم میوه‌ای"},
                {"dimension_key": "flavor_family", "tag_key": "fresh", "mode": "hard", "reason_fa": "حس تازه"},
            ], ensure_ascii=False),
        ))
        db.add_all([
            TasteTypeRule(test_type_key="hookah", rule_kind="answer_score", dimension_key="type", option_value="hookah", score=2),
            TasteTypeRule(test_type_key="general", rule_kind="product_mapping", product_type_key="hookah-tobacco"),
            TasteSetting(key="recommendation_limit", value_json="2", is_active=True),
            TasteSetting(key="budget_ranges", value_json=json.dumps([
                {"key": "under_100k", "label_fa": "تا صد هزار تومان", "min_toman": 0, "max_toman": 100000},
            ], ensure_ascii=False), is_active=True),
            Vendor(id=1, slug="taste-platform", name_fa="فروشگاه اصلی", kind="platform", status="active"),
            Vendor(id=2, slug="taste-retailer", name_fa="فروشندهٔ تست", kind="third_party", status="active"),
        ])
        budget_question = db.query(TasteQuestion).filter_by(test_key="general", key="budget").one()
        db.add(TasteOption(
            question_id=budget_question.id, value="under_100k", label_fa="تا صد هزار تومان", is_active=True,
        ))
        db.flush()
        candidates = [
            Product(sku="TASTE-EXPENSIVE", slug="taste-expensive", name_fa="محصول گران‌تر", product_type="hookah-tobacco", specs_json="{}", is_active=True),
            Product(sku="TASTE-CHEAP", slug="taste-cheap", name_fa="محصول ارزان‌تر", product_type="hookah-tobacco", specs_json="{}", is_active=True),
            Product(sku="TASTE-NO-HARD-TAG", slug="taste-no-hard-tag", name_fa="بدون برچسب سخت", product_type="hookah-tobacco", specs_json="{}", is_active=True),
            Product(sku="TASTE-WHOLESALE", slug="taste-wholesale", name_fa="فقط عمده", product_type="hookah-tobacco", specs_json="{}", is_active=True),
            Product(sku="TASTE-DEMO", slug="taste-demo", name_fa="دمو", product_type="hookah-tobacco", specs_json="{}", is_active=True, is_demo=True),
        ]
        prices = (125000, 90000, 50000, 30000, 20000)
        for product, price in zip(candidates, prices):
            db.add(product)
            db.flush()
            db.add(TasteProductTag(product_id=product.id, dimension_key="flavor_family", tag_key="fruit", label_fa="میوه‌ای", is_active=True))
            if product.sku in {"TASTE-EXPENSIVE", "TASTE-CHEAP", "TASTE-DEMO"}:
                db.add(TasteProductTag(product_id=product.id, dimension_key="flavor_family", tag_key="fresh", label_fa="تازه", is_active=True))
                db.add(Offer(product_id=product.id, vendor_id=2, price_toman=price, stock=5, reserved=0,
                             sale_mode="retail", is_active=True, mirrors_product=False))
            elif product.sku == "TASTE-WHOLESALE":
                db.add(TasteProductTag(product_id=product.id, dimension_key="flavor_family", tag_key="fresh", label_fa="تازه", is_active=True))
                db.add(Offer(product_id=product.id, vendor_id=2, price_toman=price, stock=5, reserved=0,
                             sale_mode="wholesale", is_active=True, mirrors_product=False))
            elif product.sku == "TASTE-NO-HARD-TAG":
                db.add(Offer(product_id=product.id, vendor_id=2, price_toman=price, stock=5, reserved=0,
                             sale_mode="retail", is_active=True, mirrors_product=False))
        db.commit()
    finally:
        db.close()

    response = client.post("/taste/tests/general/result", json={"answers": {"type": "hookah", "flavor": "bright"}})
    assert response.status_code == 200, response.text
    result = response.json()
    rankings = result["recommendations"]["type_rankings"]
    assert rankings[0]["test_type_key"] == "hookah"
    assert rankings[0]["score"] == 2
    by_dimension = result["recommendations"]["recommendations"]["by_dimension"]
    assert len(by_dimension) == 1
    items = by_dimension[0]["items"]
    assert [item["slug"] for item in items] == ["taste-cheap", "taste-expensive"]
    assert items[0]["reasons"] == ["طعم میوه‌ای", "حس تازه"]

    guest_headers = {"X-Guest-Token": result["guest_token"]}
    budgeted = client.post("/taste/tests/general/result", headers=guest_headers, json={
        "answers": {"type": "hookah", "flavor": "bright", "budget": "under_100k"},
    })
    assert budgeted.status_code == 200, budgeted.text
    budget_items = budgeted.json()["recommendations"]["recommendations"]["by_dimension"][0]["items"]
    assert [item["slug"] for item in budget_items] == ["taste-cheap"]
    assert client.get("/taste/settings").json()["budget_ranges"] == [{
        "key": "under_100k", "label_fa": "تا صد هزار تومان", "min_toman": 0, "max_toman": 100000,
    }]

    live = client.get("/taste/me/recommendations", headers=guest_headers)
    assert [item["slug"] for item in live.json()["tests"][0]["recommendations"]["by_dimension"][0]["items"]] == ["taste-cheap"]
    db = Session()
    cheap_offer = db.query(Offer).join(Product).filter(Product.slug == "taste-cheap", Offer.vendor_id == 2).one()
    expensive_offer = db.query(Offer).join(Product).filter(Product.slug == "taste-expensive", Offer.vendor_id == 2).one()
    cheap_offer.price_toman = 140000
    expensive_offer.price_toman = 80000
    db.commit()
    db.close()

    refreshed = client.get("/taste/me/recommendations", headers=guest_headers)
    refreshed_items = refreshed.json()["tests"][0]["recommendations"]["by_dimension"][0]["items"]
    assert [(item["slug"], item["price_toman"]) for item in refreshed_items] == [("taste-expensive", 80000)]

    db = Session()
    db.query(Offer).join(Product).filter(Product.slug == "taste-expensive", Offer.vendor_id == 2).one().stock = 0
    db.commit()
    db.close()
    out_of_stock = client.get("/taste/me/recommendations", headers=guest_headers)
    assert out_of_stock.json()["tests"][0]["recommendations"]["by_dimension"][0]["items"] == []


def test_type_ranking_breaks_score_ties_by_stock_then_admin_order():
    _seed_taste_test_shells()
    from app.taste.engine_api import _type_rankings

    db = Session()
    try:
        db.add_all([
            ProductType(key="hookah-tobacco", label_fa="Hookah", is_active=True, sort_order=1),
            ProductType(key="pipe-tobacco", label_fa="Pipe", is_active=True, sort_order=2),
            Vendor(id=777, slug="ranking-vendor", name_fa="Ranking vendor", kind="third_party", status="active"),
        ])
        db.flush()
        db.query(TasteTest).filter_by(key="hookah").one().sort_order = 10
        db.query(TasteTest).filter_by(key="pipe").one().sort_order = 20
        db.add_all([
            TasteTypeRule(test_type_key="hookah", rule_kind="answer_score", dimension_key="type", option_value="hookah", score=1),
            TasteTypeRule(test_type_key="pipe", rule_kind="answer_score", dimension_key="type", option_value="hookah", score=1),
            TasteTypeRule(test_type_key="hookah", rule_kind="product_mapping", product_type_key="hookah-tobacco"),
            TasteTypeRule(test_type_key="pipe", rule_kind="product_mapping", product_type_key="pipe-tobacco"),
        ])
        for product_type, sku, stock in (
            ("hookah-tobacco", "RANK-HOOKAH", 1),
            ("pipe-tobacco", "RANK-PIPE-1", 1),
            ("pipe-tobacco", "RANK-PIPE-2", 1),
        ):
            product = Product(sku=sku, name_fa=sku, product_type=product_type, specs_json="{}", is_active=True)
            db.add(product)
            db.flush()
            db.add(Offer(
                product_id=product.id, vendor_id=777, price_toman=1000,
                stock=stock, reserved=0, sale_mode="retail", is_active=True, mirrors_product=False,
            ))
        db.commit()

        rankings = _type_rankings(db, {"general:type": "hookah"})
        assert [row["test_type_key"] for row in rankings[:2]] == ["pipe", "hookah"]

        db.query(Offer).join(Product).filter(Product.sku == "RANK-PIPE-2", Offer.vendor_id == 777).one().stock = 0
        db.commit()
        rankings = _type_rankings(db, {"general:type": "hookah"})
        assert [row["test_type_key"] for row in rankings[:2]] == ["hookah", "pipe"]
    finally:
        db.close()



def test_budget_option_storage_requires_active_ranges_and_keeps_legacy_rows_editable():
    _seed_taste_test_shells(enabled=("general",))
    headers = _headers()
    db = Session()
    try:
        question = db.query(TasteQuestion).filter_by(test_key="general", key="budget").one()
        question_id = question.id
        ranges = [
            {"key": "under_100k", "label_fa": "تا صد هزار", "min_toman": 0, "max_toman": 100_000},
            {"key": "under_200k", "label_fa": "تا دویست هزار", "min_toman": 0, "max_toman": 200_000},
        ]
        db.add(TasteSetting(
            key="budget_ranges", value_json=json.dumps(ranges, ensure_ascii=False), is_active=True,
        ))
        db.commit()
    finally:
        db.close()

    valid = client.post(
        f"/admin/taste/questions/{question_id}/options", headers=headers,
        json={"value": "under_100k", "label_fa": "تا صد هزار", "effects": []},
    )
    assert valid.status_code == 200, valid.text

    # The raw JSON payload used by the advanced editor is validated by the same API.
    advanced_valid = {"value": "under_200k", "label_fa": "تا دویست هزار", "effects": []}
    accepted = client.post(
        f"/admin/taste/questions/{question_id}/options",
        headers={**headers, "Content-Type": "application/json"},
        content=json.dumps(advanced_valid, ensure_ascii=False),
    )
    assert accepted.status_code == 200, accepted.text

    advanced_invalid = {"value": "arbitrary_budget", "label_fa": "دلخواه", "effects": []}
    rejected = client.post(
        f"/admin/taste/questions/{question_id}/options",
        headers={**headers, "Content-Type": "application/json"},
        content=json.dumps(advanced_invalid, ensure_ascii=False),
    )
    assert rejected.status_code == 422
    assert rejected.json()["detail"]["code"] == "budget_range_not_configured"

    db = Session()
    try:
        setting = db.get(TasteSetting, "budget_ranges")
        setting.is_active = False
        legacy = TasteOption(
            question_id=question_id, value="legacy_removed_range",
            label_fa="گزینهٔ قدیمی", effects_json="[]", is_active=True,
        )
        db.add(legacy)
        db.commit()
        legacy_id = legacy.id
    finally:
        db.close()

    inactive_rejected = client.post(
        f"/admin/taste/questions/{question_id}/options", headers=headers,
        json={"value": "under_100k", "label_fa": "تا صد هزار", "effects": []},
    )
    assert inactive_rejected.status_code == 422
    assert inactive_rejected.json()["detail"]["code"] == "budget_ranges_unavailable"

    # Existing rows remain manageable while the range setting is disabled.
    legacy_edit = client.patch(
        f"/admin/taste/options/{legacy_id}", headers=headers,
        json={"label_fa": "گزینهٔ قدیمیِ ویرایش‌شده"},
    )
    assert legacy_edit.status_code == 200, legacy_edit.text
    assert legacy_edit.json()["value"] == "legacy_removed_range"
    assert legacy_edit.json()["label_fa"] == "گزینهٔ قدیمیِ ویرایش‌شده"

    db = Session()
    try:
        db.delete(db.get(TasteSetting, "budget_ranges"))
        db.commit()
    finally:
        db.close()
    missing_rejected = client.post(
        f"/admin/taste/questions/{question_id}/options", headers=headers,
        json={"value": "under_100k", "label_fa": "تا صد هزار", "effects": []},
    )
    assert missing_rejected.status_code == 422
    assert missing_rejected.json()["detail"]["code"] == "budget_ranges_unavailable"


def test_question_conversion_to_budget_validates_active_options_and_allows_legacy_recovery():
    _seed_taste_test_shells(enabled=("general",))
    headers = _headers()
    db = Session()
    try:
        question = TasteQuestion(test_key="general", key="budget_conversion", dimension_key="type",
                                 label_fa="نوع", answer_kind="single", is_active=True)
        db.add(question)
        db.flush()
        bad = TasteOption(question_id=question.id, value="hookah", label_fa="قلیان",
                          effects_json="[]", is_active=True)
        good = TasteOption(question_id=question.id, value="valid_budget", label_fa="بودجه",
                           effects_json="[]", is_active=True)
        db.add_all([bad, good])
        db.commit()
        question_id, bad_id, good_id = question.id, bad.id, good.id
    finally:
        db.close()

    path = f"/admin/taste/questions/{question_id}"
    def convert():
        return client.patch(path, headers=headers, json={"dimension_key": "budget"})

    missing = convert()
    assert missing.status_code == 422
    assert missing.json()["detail"]["code"] == "budget_ranges_unavailable"
    db = Session()
    try:
        db.add(TasteSetting(key="budget_ranges", value_json=json.dumps([
            {"key": "valid_budget", "min_toman": 0, "max_toman": 100000},
        ]), is_active=False))
        db.commit()
    finally:
        db.close()
    inactive = convert()
    assert inactive.status_code == 422
    assert inactive.json()["detail"]["code"] == "budget_ranges_unavailable"
    db = Session()
    try:
        db.get(TasteSetting, "budget_ranges").is_active = True
        db.commit()
    finally:
        db.close()
    invalid = convert()
    assert invalid.status_code == 422
    assert invalid.json()["detail"]["code"] == "budget_range_not_configured"
    assert "غیرفعال" in invalid.json()["detail"]["message_fa"]
    questions = client.get("/admin/taste/tests/general", headers=headers).json()["questions"]
    assert next(item for item in questions if item["id"] == question_id)["dimension_key"] == "type"

    disabled = client.patch(f"/admin/taste/options/{bad_id}", headers=headers, json={"is_active": False})
    assert disabled.status_code == 200
    converted = convert()
    assert converted.status_code == 200, converted.text
    options = {o["value"]: o for o in converted.json()["options"]}
    assert options["hookah"]["is_active"] is False
    assert options["valid_budget"]["is_active"] is True
    relabel = client.patch(f"/admin/taste/options/{bad_id}", headers=headers, json={"label_fa": "قدیمی"})
    assert relabel.status_code == 200
    assert relabel.json()["value"] == "hookah"
    rejected = client.patch(f"/admin/taste/options/{bad_id}", headers=headers, json={"is_active": True})
    assert rejected.status_code == 422
    assert rejected.json()["detail"]["code"] == "budget_range_not_configured"
    assert client.patch(f"/admin/taste/options/{good_id}", headers=headers, json={"is_active": False}).status_code == 200
    assert client.patch(f"/admin/taste/options/{good_id}", headers=headers, json={"is_active": True}).status_code == 200

    # Existing active invalid rows can still be relabelled and disabled for repair.
    db = Session()
    try:
        db.get(TasteOption, bad_id).is_active = True
        db.commit()
    finally:
        db.close()
    assert client.patch(f"/admin/taste/options/{bad_id}", headers=headers, json={"label_fa": "اصلاح‌شده"}).status_code == 200
    assert client.patch(f"/admin/taste/options/{bad_id}", headers=headers, json={"is_active": False}).status_code == 200
