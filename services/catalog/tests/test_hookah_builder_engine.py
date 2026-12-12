"""Retail-only hookah candidate and build planning APIs."""
import json
import os

os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "test-secret")

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import settings
from app.db import Base, get_db
from app.hookah_builder.api import pair_status
from app.hookah_builder.models import BuilderSlot, CompatOverride
from app.main import app
from app.models import Offer, Product, Vendor


engine = create_engine(
    "sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool,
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
def fresh_database(monkeypatch):
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    previous = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = _db
    monkeypatch.setattr(settings, "feature_hookah_builder", False)
    yield
    if previous is None:
        app.dependency_overrides.pop(get_db, None)
    else:
        app.dependency_overrides[get_db] = previous


def _admin_headers():
    token = jwt.encode({"sub": "1", "role": "admin", "type": "access"}, settings.jwt_secret, algorithm="HS256")
    return {"Authorization": f"Bearer {token}"}


def _seed(*, slots, products):
    db = Session()
    db.add_all([
        Vendor(id=1, slug="platform", name_fa="فروشگاه اصلی", kind="platform", status="active"),
        Vendor(id=2, slug="seller-two", name_fa="فروشنده دوم", kind="third_party", status="active"),
    ])
    for key, product_type, optional in slots:
        db.add(BuilderSlot(
            key=key, label_fa=key, product_type_key=product_type, kind="product",
            is_optional=optional, is_active=True,
        ))
    db.flush()
    product_ids = {}
    for key, product_type, specs, offers in products:
        product = Product(
            sku=f"SKU-{key}", slug=f"product-{key}", name_fa=f"محصول {key}",
            product_type=product_type, specs_json=json.dumps(specs, ensure_ascii=False),
            price_toman=0, stock=0, reserved=0, is_active=True,
        )
        for vendor_id, price, stock in offers:
            product.offers.append(Offer(
                vendor_id=vendor_id, price_toman=price, stock=stock, reserved=0,
                sale_mode="retail", is_active=True, mirrors_product=False,
            ))
        db.add(product)
        product_ids[key] = product
    db.commit()
    ids = {key: row.id for key, row in product_ids.items()}
    db.close()
    return ids


def test_candidate_filter_and_product_compatibility_override_are_used():
    ids = _seed(
        slots=[("stem", "hookah-stem", False), ("base", "hookah-base", False)],
        products=[
            ("stem", "hookah-stem", {"base_joint": "x"}, [(1, 100, 4)]),
            ("base", "hookah-base", {"base_joint": "y"}, [(1, 150, 3)]),
        ],
    )
    db = Session()
    low, high = sorted((ids["stem"], ids["base"]))
    db.add(CompatOverride(product_a_id=low, product_b_id=high, status="compatible", reason_fa="override test"))
    db.commit()
    result = pair_status(db, ids["stem"], ids["base"])
    db.close()
    assert (result["status"], result["source"]) == ("compatible", "compat_override")

    settings.feature_hookah_builder = True
    response = client.post("/hookah-builder/candidates", json={
        "slot": "base",
        "current_build": [{"slot": "stem", "product_id": ids["stem"]}],
        "filters": {"base_joint": "y", "max_price_toman": 200},
        "only_compatible": True,
    })
    assert response.status_code == 200, response.text
    candidates = response.json()["candidates"]
    assert [row["id"] for row in candidates] == [ids["base"]]
    assert candidates[0]["compatibility"]["pairs"][0]["source"] == "compat_override"


def test_vendor_plans_choose_cheapest_split_or_fewer_shipments():
    ids = _seed(
        slots=[("stem", "hookah-stem", False), ("base", "hookah-base", False)],
        products=[
            ("stem", "hookah-stem", {}, [(1, 100, 5), (2, 110, 5)]),
            ("base", "hookah-base", {}, [(1, 200, 5), (2, 90, 5)]),
        ],
    )
    settings.feature_hookah_builder = True
    items = [
        {"slot": "stem", "product_id": ids["stem"], "qty": 1},
        {"slot": "base", "product_id": ids["base"], "qty": 1},
    ]
    cheapest = client.post("/hookah-builder/vendor-plan", json={"mode": "cheapest", "items": items})
    fewest = client.post("/hookah-builder/vendor-plan", json={"mode": "fewest_shipments", "items": items})
    assert cheapest.status_code == 200, cheapest.text
    assert fewest.status_code == 200, fewest.text
    assert cheapest.json()["shipment_count"] == 2
    assert cheapest.json()["total_toman"] == 190
    assert fewest.json()["shipment_count"] == 1
    assert fewest.json()["total_toman"] == 200
    assert fewest.json()["vendors"][0]["vendor_id"] == 2


def test_validation_returns_an_available_substitute_for_an_unavailable_item():
    ids = _seed(
        slots=[("stem", "hookah-stem", False)],
        products=[
            ("unavailable", "hookah-stem", {}, [(2, 80, 0)]),
            ("replacement", "hookah-stem", {}, [(2, 100, 4)]),
        ],
    )
    settings.feature_hookah_builder = True
    response = client.post("/hookah-builder/validate", json={
        "items": [{"slot": "stem", "product_id": ids["unavailable"], "qty": 1}],
    })
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["can_publish"] is False
    assert result["items"][0]["status"] == "insufficient_stock"
    assert [row["id"] for row in result["items"][0]["substitutes"]] == [ids["replacement"]]


def test_unknown_compatibility_policy_is_admin_configurable():
    ids = _seed(
        slots=[("stem", "hookah-stem", False), ("base", "hookah-base", False)],
        products=[
            ("stem", "hookah-stem", {}, [(1, 100, 2)]),
            ("base", "hookah-base", {}, [(1, 100, 2)]),
        ],
    )
    settings.feature_hookah_builder = True
    items = [
        {"slot": "stem", "product_id": ids["stem"]},
        {"slot": "base", "product_id": ids["base"]},
    ]
    blocked = client.post("/hookah-builder/validate", json={"items": items}).json()
    assert blocked["can_publish"] is False
    assert any(row["code"] == "compatibility_unknown" for row in blocked["errors"])

    headers = _admin_headers()
    assert client.patch("/admin/hookah-builder/settings", headers=headers, json={
        "unknown_policy": "allow_with_warning", "min_slot_coverage_for_publish": 100,
    }).status_code == 200
    allowed = client.post("/hookah-builder/validate", json={"items": items}).json()
    assert allowed["can_publish"] is True
    assert allowed["slot_coverage_percent"] == 100
    assert any(row["code"] == "compatibility_unknown" for row in allowed["warnings"])

    partial = client.post("/hookah-builder/validate", json={"items": [items[0]]}).json()
    assert partial["can_publish"] is False
    assert partial["slot_coverage_percent"] == 50
    assert any(row["code"] == "minimum_slot_coverage_not_met" for row in partial["errors"])
    assert client.patch("/admin/hookah-builder/settings", headers=headers, json={
        "min_slot_coverage_for_publish": 50,
    }).status_code == 200
    partial_allowed = client.post("/hookah-builder/validate", json={"items": [items[0]]}).json()
    assert partial_allowed["can_publish"] is True
    assert any(row["code"] == "required_slot_missing" for row in partial_allowed["warnings"])


def test_published_ready_set_obeys_admin_coverage_policy():
    ids = _seed(
        slots=[("stem", "hookah-stem", False), ("base", "hookah-base", False)],
        products=[
            ("stem", "hookah-stem", {}, [(1, 100, 2)]),
            ("base", "hookah-base", {}, [(1, 100, 2)]),
        ],
    )
    headers = _admin_headers()
    payload = {
        "title_fa": "ست آزمایشی",
        "status": "published",
        "is_public": True,
        "slots": [{"slot": "stem", "product_id": ids["stem"], "qty": 1}],
    }
    blocked = client.post("/admin/hookah-builder/sets", headers=headers, json=payload)
    assert blocked.status_code == 422
    assert blocked.json()["detail"]["code"] == "hookah_build_not_publishable"

    assert client.patch("/admin/hookah-builder/settings", headers=headers, json={
        "min_slot_coverage_for_publish": 50,
    }).status_code == 200
    allowed = client.post("/admin/hookah-builder/sets", headers=headers, json=payload)
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["status"] == "published"


def test_engine_routes_are_disabled_by_default_and_settings_require_admin():
    _seed(slots=[("stem", "hookah-stem", False)], products=[])
    assert client.post("/hookah-builder/candidates", json={"slot": "stem"}).status_code == 404
    assert client.get("/hookah-builder/slots").status_code == 404
    assert client.post("/hookah-builder/builds", json={}).status_code == 404
    assert client.get("/hookah-builder/ready-sets").status_code == 404
    assert client.get("/admin/hookah-builder/settings").status_code == 401
    headers = _admin_headers()
    response = client.get("/admin/hookah-builder/settings", headers=headers)
    assert response.status_code == 200
    assert response.json() == {"unknown_policy": "block", "min_slot_coverage_for_publish": 100}


def test_public_slots_expose_admin_configured_builder_stages():
    _seed(slots=[("stem", "hookah-stem", False)], products=[])
    db = Session()
    db.add(BuilderSlot(
        key="tobacco", label_fa="تنباکو", product_type_key="hookah-tobacco",
        kind="flavor_suggest", is_optional=True, is_active=True,
    ))
    db.commit()
    db.close()
    settings.feature_hookah_builder = True
    response = client.get("/hookah-builder/slots")
    assert response.status_code == 200
    assert [row["key"] for row in response.json()] == ["stem", "tobacco"]
    assert response.json()[0]["kind"] == "product"
    assert response.json()[1]["kind"] == "flavor_suggest"
    assert response.json()[0]["product_type_key"] == "hookah-stem"
    assert response.json()[1]["is_optional"] is True


def test_optional_tobacco_candidates_skip_compatibility_scoring():
    ids = _seed(
        slots=[("stem", "hookah-stem", False)],
        products=[
            ("stem", "hookah-stem", {"bowl_seat": "x"}, [(1, 200, 3)]),
            ("tobacco", "hookah-tobacco", {"flavor": ["fruit"], "strength": "medium"}, [(1, 100, 4)]),
        ],
    )
    db = Session()
    db.add(BuilderSlot(
        key="tobacco", label_fa="تنباکو", product_type_key="hookah-tobacco",
        kind="flavor_suggest", is_optional=True, is_active=True,
    ))
    db.commit()
    db.close()

    settings.feature_hookah_builder = True
    response = client.post("/hookah-builder/flavor-candidates", json={
        "slot": "tobacco",
        "current_build": [{"slot": "stem", "product_id": ids["stem"]}],
    })
    assert response.status_code == 200, response.text
    candidates = response.json()["candidates"]
    assert [row["id"] for row in candidates] == [ids["tobacco"]]
    assert candidates[0]["compatibility"]["status"] == "compatible"
    assert candidates[0]["specs"]["flavor"] == ["fruit"]
