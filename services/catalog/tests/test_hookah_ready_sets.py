"""Admin-managed hookah-ready set persistence, publication, and offer snapshots."""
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
from app.main import app
from app.models import Offer, Product, Vendor
from app.hookah_builder.models import BuilderSlot, HookahBuild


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
    monkeypatch.setattr(settings, "feature_hookah_ready_sets", False)
    yield
    if previous is None:
        app.dependency_overrides.pop(get_db, None)
    else:
        app.dependency_overrides[get_db] = previous


def _admin_headers():
    token = jwt.encode({"sub": "1", "role": "admin", "type": "access"}, settings.jwt_secret, algorithm="HS256")
    return {"Authorization": f"Bearer {token}"}


def _customer_headers(sub="7"):
    token = jwt.encode({"sub": str(sub), "role": "customer", "type": "access"}, settings.jwt_secret, algorithm="HS256")
    return {"Authorization": f"Bearer {token}"}


def _seed_set_data():
    db = Session()
    vendor = Vendor(id=1, slug="platform", name_fa="فروشگاه", kind="platform", status="active")
    product = Product(sku="HOOKAH-READY-1", name_fa="محصول واقعی تست", is_active=True, price_toman=999999)
    offer = Offer(vendor=vendor, vendor_id=1, product=product, price_toman=125000, stock=5, reserved=0, sale_mode="retail", is_active=True)
    db.add_all([vendor, product, offer, BuilderSlot(key="stem", label_fa="بدنه", kind="product", is_active=True)])
    db.commit()
    ids = (product.id, offer.id)
    db.close()
    return ids


def test_admin_create_published_set_uses_retail_offer_and_publication_gate(monkeypatch):
    product_id, offer_id = _seed_set_data()
    headers = _admin_headers()
    assert client.post("/admin/hookah-builder/sets", json={}).status_code == 401

    response = client.post("/admin/hookah-builder/sets", headers=headers, json={
        "title_fa": "ست آمادهٔ تست",
        "is_public": True,
        "status": "published",
        "slots": [{"slot": "stem", "product_id": product_id, "offer_id": offer_id, "qty": 2}],
    })
    assert response.status_code == 200, response.text
    created = response.json()
    assert created["price_snapshot_toman"] == 250000
    assert created["slots"][0]["qty"] == 2
    assert created["slots"][0]["offer_id"] == offer_id

    assert client.get("/hookah-ready-sets").status_code == 404
    monkeypatch.setattr(settings, "feature_hookah_ready_sets", True)
    public = client.get("/hookah-ready-sets")
    assert public.status_code == 200, public.text
    assert len(public.json()) == 1
    row = public.json()[0]
    assert row["slots"][0]["product"]["name_fa"] == "محصول واقعی تست"
    assert row["slots"][0]["price_toman"] == 125000
    assert row["slots"][0]["in_stock"] is True
    assert "guest_token" not in row and "user_id" not in row

    detail = client.get(f"/hookah-ready-sets/{created['share_code']}")
    assert detail.status_code == 200
    assert client.patch(f"/admin/hookah-builder/sets/{created['id']}", headers=headers, json={"status": "draft"}).status_code == 200
    assert client.get(f"/hookah-ready-sets/{created['share_code']}").status_code == 404


def test_admin_set_rejects_non_retail_or_unknown_slot():
    product_id, offer_id = _seed_set_data()
    headers = _admin_headers()
    bad_slot = client.post("/admin/hookah-builder/sets", headers=headers, json={
        "title_fa": "ست", "slots": [{"slot": "not-configured", "product_id": product_id, "qty": 1}],
    })
    assert bad_slot.status_code == 422

    db = Session()
    offer = db.get(Offer, offer_id)
    offer.sale_mode = "wholesale"
    db.commit()
    db.close()
    wholesale_only = client.post("/admin/hookah-builder/sets", headers=headers, json={
        "title_fa": "ست", "slots": [{"slot": "stem", "product_id": product_id, "offer_id": offer_id, "qty": 1}],
    })
    assert wholesale_only.status_code == 422


def test_public_set_does_not_expose_unpublished_row(monkeypatch):
    product_id, offer_id = _seed_set_data()
    response = client.post("/admin/hookah-builder/sets", headers=_admin_headers(), json={
        "title_fa": "پیش‌نویس", "slots": [{"slot": "stem", "product_id": product_id, "offer_id": offer_id, "qty": 1}],
    })
    assert response.status_code == 200, response.text
    monkeypatch.setattr(settings, "feature_hookah_ready_sets", True)
    assert client.get("/hookah-ready-sets").json() == []
    db = Session()
    try:
        assert db.query(HookahBuild).count() == 1
    finally:
        db.close()


def test_customer_build_autosave_share_fork_and_ready_set_isolation(monkeypatch):
    product_id, offer_id = _seed_set_data()
    monkeypatch.setattr(settings, "feature_hookah_builder", True)
    monkeypatch.setattr(settings, "feature_hookah_ready_sets", True)
    guest_headers = {"X-Guest-Token": "ef8a3c4d-8b12-43a8-95a5-488eb8ed25b7"}

    created = client.post("/hookah-builder/builds", headers=guest_headers, json={})
    assert created.status_code == 200, created.text
    code = created.json()["share_code"]
    assert created.json()["can_edit"] is True
    assert created.json()["guest_token"] == guest_headers["X-Guest-Token"]

    saved = client.patch(f"/hookah-builder/builds/{code}", headers=guest_headers, json={
        "title_fa": "ست ذخیره‌شده",
        "slots": [{"slot": "stem", "product_id": product_id, "offer_id": offer_id, "qty": 2}],
    })
    assert saved.status_code == 200, saved.text
    assert saved.json()["slots"][0]["product_id"] == product_id
    assert client.get(f"/hookah-builder/builds/{code}").status_code == 404
    assert client.get(f"/hookah-builder/builds/{code}", headers=guest_headers).json()["can_edit"] is True

    shared = client.patch(f"/hookah-builder/builds/{code}/share", headers=guest_headers, json={"is_public": True})
    assert shared.status_code == 200, shared.text
    assert shared.json()["is_public"] is True
    public = client.get(f"/hookah-builder/builds/{code}")
    assert public.status_code == 200
    assert public.json()["can_edit"] is False
    assert public.json()["slots"][0]["is_owned"] is False

    fork_headers = {"X-Guest-Token": "749613fd-b466-4c7f-aa72-c7615db87a7e"}
    forked = client.post(f"/hookah-builder/builds/{code}/fork", headers=fork_headers)
    assert forked.status_code == 200, forked.text
    fork_code = forked.json()["share_code"]
    assert fork_code != code and forked.json()["can_edit"] is True
    assert client.get(f"/hookah-builder/builds/{fork_code}", headers=fork_headers).status_code == 200
    assert client.patch(f"/hookah-builder/builds/{fork_code}", headers=guest_headers, json={"title_fa": "تغییر غیرمجاز"}).status_code == 404
    assert client.get("/hookah-ready-sets").json() == []


def test_user_builds_are_owned_by_the_authenticated_account(monkeypatch):
    monkeypatch.setattr(settings, "feature_hookah_builder", True)
    created = client.post("/hookah-builder/builds", headers=_customer_headers("41"), json={})
    assert created.status_code == 200, created.text
    code = created.json()["share_code"]
    assert created.json().get("guest_token") is None
    assert client.get(f"/hookah-builder/builds/{code}", headers=_customer_headers("42")).status_code == 404
    assert client.patch(f"/hookah-builder/builds/{code}", headers=_customer_headers("41"), json={"title_fa": "به‌روزرسانی"}).status_code == 200


def test_builder_can_list_curated_starters_without_enabling_ready_sets_page(monkeypatch):
    product_id, offer_id = _seed_set_data()
    monkeypatch.setattr(settings, "feature_hookah_builder", True)
    monkeypatch.setattr(settings, "feature_hookah_ready_sets", False)
    created = client.post("/admin/hookah-builder/sets", headers=_admin_headers(), json={
        "title_fa": "ست آماده",
        "is_public": True,
        "status": "published",
        "slots": [{"slot": "stem", "product_id": product_id, "offer_id": offer_id, "qty": 1}],
    })
    assert created.status_code == 200, created.text
    assert client.get("/hookah-ready-sets").status_code == 404
    result = client.get("/hookah-builder/ready-sets")
    assert result.status_code == 200, result.text
    assert [row["share_code"] for row in result.json()] == [created.json()["share_code"]]
