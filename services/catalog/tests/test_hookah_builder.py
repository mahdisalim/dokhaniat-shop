"""Hookah fit data seed, admin CRUD, coverage and pair-status precedence."""
import json
import os
from datetime import datetime, timezone
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "test-secret")

import jwt
import pytest
import yaml
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import Base, get_db
from app.hookah_builder.api import pair_status
from app.hookah_builder.models import (
    BuilderSlot,
    CompatOverride,
    FitInterface,
    FitInterfaceValue,
    SlotRule,
)
from app.hookah_builder.seed import seed_hookah_builder
from app.main import app
from app.models import Category, Product, ProductType, ProductTypeField


ROOT = Path(__file__).resolve().parents[3]
SCHEMA = ROOT / "services/catalog/content/verticals/tobacco/product-schema.yaml"
MIGRATION_035 = ROOT / "services/catalog/alembic/versions/035_hookah_bowl_hmd_mouthpiece.py"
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


def _run_migration_035(direction: str) -> None:
    spec = spec_from_file_location("catalog_migration_035_test", MIGRATION_035)
    assert spec is not None and spec.loader is not None
    migration = module_from_spec(spec)
    spec.loader.exec_module(migration)
    with engine.begin() as connection:
        with Operations.context(MigrationContext.configure(connection)):
            getattr(migration, direction)()


def test_migration_035_leaves_empty_database_for_seed_order(monkeypatch):
    from app.config import settings

    _run_migration_035("upgrade")
    try:
        db = Session()
        try:
            assert db.query(BuilderSlot).count() == 0
            seed_hookah_builder(db)
            db.commit()
        finally:
            db.close()
        monkeypatch.setattr(settings, "feature_hookah_builder", True)
        response = client.get("/hookah-builder/slots")
        assert response.status_code == 200, response.text
        keys = [row["key"] for row in response.json()]
        assert keys[0] == "stem"
        assert keys.index("mouthpiece") > keys.index("bowl")
    finally:
        _run_migration_035("downgrade")


def test_migration_035_inserts_mouthpiece_after_bowl_for_existing_slots():
    db = Session()
    try:
        seed_hookah_builder(db)
        db.commit()
        mouthpiece_id = db.query(BuilderSlot).filter_by(key="mouthpiece").one().id
        db.query(SlotRule).filter(
            (SlotRule.slot_a_id == mouthpiece_id) | (SlotRule.slot_b_id == mouthpiece_id)
        ).delete(synchronize_session=False)
        db.query(BuilderSlot).filter_by(key="mouthpiece").delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()

    _run_migration_035("upgrade")
    try:
        db = Session()
        try:
            ordered = db.query(BuilderSlot).order_by(BuilderSlot.sort_order, BuilderSlot.id).all()
            keys = [row.key for row in ordered]
            assert keys.index("mouthpiece") > keys.index("bowl")
            assert db.query(BuilderSlot).filter_by(key="mouthpiece").one().sort_order == 40
        finally:
            db.close()
    finally:
        _run_migration_035("downgrade")


def _product(sku: str, product_type: str, specs: dict, *, active: bool = True, deleted_at=None) -> Product:
    return Product(
        sku=sku,
        name_fa=f"محصول {sku}",
        product_type=product_type,
        specs_json=json.dumps(specs, ensure_ascii=False),
        is_active=active,
        deleted_at=deleted_at,
    )


def test_schema_and_seed_add_keys_without_products_or_interface_values(monkeypatch):
    monkeypatch.setenv("PRODUCT_SCHEMA_PATH", str(SCHEMA))
    db = Session()
    try:
        category = Category(slug="hookah", name_fa="قلیان", sort_order=1)
        db.add(category)
        db.commit()

        from app.plan_seed import seed_schema

        seed_schema(db)
        types = {row.key: row for row in db.query(ProductType).all()}
        assert {
            "hookah", "hookah-stem", "hookah-base", "hookah-bowl", "hookah-grommet",
            "hookah-hmd", "hookah-hose", "hookah-mouthpiece", "hookah-tongs",
            "hookah-burner", "complete-hookah",
        } <= set(types)
        assert types["hookah"].category_id == category.id
        assert types["complete-hookah"].category_id == category.id

        fields = {
            (row.type_key, row.key): row
            for row in db.query(ProductTypeField).all()
        }
        assert fields[("hookah-stem", "base_joint")].kind == "enum"
        assert json.loads(fields[("hookah-stem", "base_joint")].options_json) == []
        assert fields[("hookah-stem", "downstem_depth")].kind == "number"
        assert fields[("hookah-stem", "downstem_depth")].unit == "mm"
        assert fields[("complete-hookah", "included_slots")].kind == "multi"
        assert fields[("complete-hookah", "included_slots")].options_json == "[]"

        first = seed_hookah_builder(db)
        db.commit()
        assert first == {"interfaces_created": 5, "slots_created": 11}
        interfaces = {row.key: row for row in db.query(FitInterface).all()}
        assert all(interfaces[key].kind == "enum" and interfaces[key].unit == "" for key in (
            "bowl_seat", "base_joint", "hose_port", "hmd_seat",
        ))
        assert interfaces["downstem_depth"].kind == "number"
        assert interfaces["downstem_depth"].unit == "mm"
        assert db.query(FitInterfaceValue).count() == 0
        assert db.query(Product).count() == 0
        slots = {row.key: row for row in db.query(BuilderSlot).all()}
        assert slots["tobacco"].kind == "flavor_suggest"
        assert slots["tobacco"].is_optional is True
        assert slots["mouthpiece"].is_optional is True
        assert json.loads(slots["bowl"].required_interface_keys_json) == ["bowl_seat", "hmd_seat"]

        stem = slots["stem"]
        stem.label_fa = "برچسب ویرایش‌شده"
        slots["bowl"].required_interface_keys_json = '["bowl_seat"]'
        db.commit()
        assert seed_hookah_builder(db) == {"interfaces_created": 0, "slots_created": 0}
        db.commit()
        assert db.get(BuilderSlot, stem.id).label_fa == "برچسب ویرایش‌شده"
        assert json.loads(db.get(BuilderSlot, slots["bowl"].id).required_interface_keys_json) == ["bowl_seat", "hmd_seat"]
    finally:
        db.close()


def test_admin_crud_for_interfaces_values_slots_rules_and_overrides():
    headers = _headers()
    assert client.get("/admin/hookah-builder/interfaces").status_code == 401
    seed_db = Session()
    seed_hookah_builder(seed_db)
    seed_db.commit()
    base_joint = seed_db.query(FitInterface).filter_by(key="base_joint").one()
    base_joint_id = base_joint.id
    seed_db.close()
    assert client.delete(f"/admin/hookah-builder/interfaces/{base_joint_id}", headers=headers).status_code == 409

    interface = client.post("/admin/hookah-builder/interfaces", headers=headers, json={
        "key": "fit_test", "label_fa": "رابط آزمایش", "kind": "enum", "unit": "",
    })
    assert interface.status_code == 200, interface.text
    interface_id = interface.json()["id"]
    assert client.get(f"/admin/hookah-builder/interfaces/{interface_id}", headers=headers).status_code == 200
    assert client.patch(f"/admin/hookah-builder/interfaces/{interface_id}", headers=headers, json={
        "label_fa": "رابط ویرایش‌شده",
    }).json()["label_fa"] == "رابط ویرایش‌شده"

    value_a = client.post("/admin/hookah-builder/values", headers=headers, json={
        "interface_id": interface_id, "code": "fit-a", "label_fa": "گزینه الف",
    }).json()
    value_b = client.post("/admin/hookah-builder/values", headers=headers, json={
        "interface_id": interface_id, "code": "fit-b", "label_fa": "گزینه ب",
    }).json()
    assert len(client.get("/admin/hookah-builder/values", headers=headers, params={"interface_id": interface_id}).json()) == 2
    assert client.get(f"/admin/hookah-builder/values/{value_a['id']}", headers=headers).status_code == 200
    value_a = client.patch(f"/admin/hookah-builder/values/{value_a['id']}", headers=headers, json={
        "label_fa": "گزینه الف ویرایش‌شده",
    }).json()
    assert value_a["label_fa"] == "گزینه الف ویرایش‌شده"

    slot_a = client.post("/admin/hookah-builder/slots", headers=headers, json={
        "key": "fit_slot_a", "label_fa": "اسلات الف", "product_type_key": "fit-type-a",
        "required_interface_keys": ["fit_test"],
    }).json()
    slot_b = client.post("/admin/hookah-builder/slots", headers=headers, json={
        "key": "fit_slot_b", "label_fa": "اسلات ب", "product_type_key": "fit-type-b",
        "required_interface_keys": ["fit_test"],
    }).json()
    all_slots = client.get("/admin/hookah-builder/slots", headers=headers).json()
    assert {slot_a["id"], slot_b["id"]}.issubset({row["id"] for row in all_slots})
    assert client.get(f"/admin/hookah-builder/slots/{slot_a['id']}", headers=headers).status_code == 200
    assert client.patch(f"/admin/hookah-builder/slots/{slot_a['id']}", headers=headers, json={
        "label_fa": "اسلات ویرایش‌شده",
    }).json()["label_fa"] == "اسلات ویرایش‌شده"

    db = Session()
    product_a = _product("FIT-A", "fit-type-a", {})
    product_b = _product("FIT-B", "fit-type-b", {})
    db.add_all([product_a, product_b])
    db.commit()
    product_a_id, product_b_id = product_a.id, product_b.id
    db.close()

    rule = client.post("/admin/hookah-builder/rules", headers=headers, json={
        "slot_a_id": slot_a["id"], "value_a_id": value_a["id"],
        "slot_b_id": slot_b["id"], "value_b_id": value_b["id"],
        "status": "compatible", "reason_fa": "آزمون قانون",
    })
    assert rule.status_code == 200, rule.text
    rule_id = rule.json()["id"]
    assert client.get(f"/admin/hookah-builder/rules/{rule_id}", headers=headers).status_code == 200
    assert len(client.get("/admin/hookah-builder/rules", headers=headers).json()) == 1
    assert client.patch(f"/admin/hookah-builder/rules/{rule_id}", headers=headers, json={
        "status": "needs_adapter",
    }).json()["status"] == "needs_adapter"

    override = client.post("/admin/hookah-builder/overrides", headers=headers, json={
        "product_a_id": product_b_id, "product_b_id": product_a_id,
        "status": "incompatible", "reason_fa": "استثنای آزمون",
    })
    assert override.status_code == 200, override.text
    override_id = override.json()["id"]
    assert override.json()["product_a_id"] < override.json()["product_b_id"]
    assert client.get(f"/admin/hookah-builder/overrides/{override_id}", headers=headers).status_code == 200
    assert len(client.get("/admin/hookah-builder/overrides", headers=headers).json()) == 1
    assert client.patch(f"/admin/hookah-builder/overrides/{override_id}", headers=headers, json={
        "status": "compatible",
    }).json()["status"] == "compatible"
    assert client.delete(f"/admin/hookah-builder/overrides/{override_id}", headers=headers).json() == {"deleted": True}
    assert client.delete(f"/admin/hookah-builder/rules/{rule_id}", headers=headers).json() == {"deleted": True}
    assert client.delete(f"/admin/hookah-builder/slots/{slot_a['id']}", headers=headers).json() == {"deleted": True}
    assert client.delete(f"/admin/hookah-builder/slots/{slot_b['id']}", headers=headers).json() == {"deleted": True}
    assert client.delete(f"/admin/hookah-builder/values/{value_a['id']}", headers=headers).json() == {"deleted": True}
    assert client.delete(f"/admin/hookah-builder/values/{value_b['id']}", headers=headers).json() == {"deleted": True}
    assert client.delete(f"/admin/hookah-builder/interfaces/{interface_id}", headers=headers).json() == {"deleted": True}


def test_pair_status_prefers_override_then_slot_rule_then_unknown():
    db = Session()
    try:
        seed_hookah_builder(db)
        interface = db.query(FitInterface).filter_by(key="base_joint").one()
        stem_slot = db.query(BuilderSlot).filter_by(key="stem").one()
        base_slot = db.query(BuilderSlot).filter_by(key="base").one()
        stem_value = FitInterfaceValue(interface_id=interface.id, code="stem-fit", label_fa="اتصال ساق")
        base_value = FitInterfaceValue(interface_id=interface.id, code="base-fit", label_fa="اتصال پایه")
        product_stem = _product("PAIR-STEM", "hookah-stem", {"base_joint": "stem-fit"})
        product_base = _product("PAIR-BASE", "hookah-base", {"base_joint": "base-fit"})
        db.add_all([stem_value, base_value, product_stem, product_base])
        db.commit()
        stem_id, base_id = product_stem.id, product_base.id
        value_stem_id, value_base_id = stem_value.id, base_value.id
        slot_stem_id, slot_base_id = stem_slot.id, base_slot.id
        assert pair_status(db, stem_id, base_id)["status"] == "unknown"

        slot_a_id, slot_b_id = sorted((slot_stem_id, slot_base_id))
        value_a_id, value_b_id = (
            (value_stem_id, value_base_id)
            if slot_stem_id == slot_a_id else (value_base_id, value_stem_id)
        )
        rule = SlotRule(
            slot_a_id=slot_a_id, value_a_id=value_a_id,
            slot_b_id=slot_b_id, value_b_id=value_b_id,
            status="compatible", reason_fa="قانون سازگاری آزمون",
        )
        db.add(rule)
        db.commit()
        rule_id = rule.id
        result = pair_status(db, stem_id, base_id)
        assert (result["status"], result["source"]) == ("compatible", "slot_rule")

        product_a_id, product_b_id = sorted((stem_id, base_id))
        override = CompatOverride(
            product_a_id=product_a_id, product_b_id=product_b_id,
            status="incompatible", reason_fa="استثنای محصول آزمون",
        )
        db.add(override)
        db.commit()
        result = pair_status(db, base_id, stem_id)
        assert (result["status"], result["source"]) == ("incompatible", "compat_override")

        override.is_active = False
        db.commit()
        result = pair_status(db, stem_id, base_id)
        assert (result["status"], result["source"]) == ("compatible", "slot_rule")

        rule = db.get(SlotRule, rule_id)
        rule.is_active = False
        db.commit()
        result = pair_status(db, stem_id, base_id)
        assert (result["status"], result["source"]) == ("unknown", "unknown")
        db.close()
        response = client.post("/admin/hookah-builder/pair-test", headers=_headers(), json={
            "product_a_id": stem_id, "product_b_id": base_id,
        })
        assert response.status_code == 200, response.text
        assert (response.json()["status"], response.json()["source"]) == ("unknown", "unknown")
    finally:
        db.close()


def test_coverage_reports_missing_fields_for_active_products_by_slot():
    headers = _headers()
    db = Session()
    try:
        seed_hookah_builder(db)
        db.add_all([
            _product("COVER-STEM-MISSING", "hookah-stem", {"base_joint": "fit-x"}),
            _product("COVER-STEM-COMPLETE", "hookah-stem", {
                "base_joint": "fit-x", "bowl_seat": "fit-y", "downstem_depth": 42,
            }),
            _product("COVER-STEM-INACTIVE", "hookah-stem", {}, active=False),
            _product("COVER-STEM-DELETED", "hookah-stem", {}, deleted_at=datetime.now(timezone.utc)),
        ])
        db.commit()
    finally:
        db.close()

    report = client.get("/admin/hookah-builder/coverage", headers=headers)
    assert report.status_code == 200, report.text
    slots = {row["slot_key"]: row for row in report.json()["slots"]}
    stem = slots["stem"]
    assert stem["products_total"] == 2
    assert stem["products_complete"] == 1
    assert stem["products_missing"] == 1
    assert stem["coverage_percent"] == 50.0
    assert stem["missing_products"][0]["sku"] == "COVER-STEM-MISSING"
    assert set(stem["missing_products"][0]["missing_interfaces"]) == {"bowl_seat", "downstem_depth"}
    assert slots["tobacco"]["kind"] == "flavor_suggest"
    assert slots["tobacco"]["is_optional"] is True
