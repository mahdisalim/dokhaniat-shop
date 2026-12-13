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
