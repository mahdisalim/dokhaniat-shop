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

from app.db import Base, get_db
from app.main import app
from app.models import Category, Product, ProductType, ProductTypeField
from app.taste.models import TasteDimension, TasteProductTag, TasteSetting, TasteTagMap, TasteTypeRule
from app.taste.seed import DIMENSIONS, seed_taste_data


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
        mapped = db.query(Product).filter_by(sku="TASTE-MAPPED").one()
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
        mapped_id = mapped.id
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
