import os
os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "test-secret")

import jwt
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from conftest import INTERNAL_HEADERS
from app.db import Base, get_db
from app.main import app
from app import models  # noqa
from app.marketplace import ensure_platform_offers

engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base.metadata.create_all(bind=engine)


def override_db():
    db = TestingSession()
    try:
        yield db
    finally:
        db.close()


def tok(role, sub="1"):
    return {"Authorization": "Bearer " + jwt.encode({"sub": sub, "role": role, "type": "access"}, "test-secret", algorithm="HS256")}


def _client():
    app.dependency_overrides[get_db] = override_db
    return TestClient(app)


def test_site_projection_keeps_saved_admin_copy(monkeypatch):
    from app import pickup_content
    client = _client()
    original = "ارسال از انبار بازارچه، ارسال توسط فروشنده یا تحویل از فروشگاه."
    payload = {"site": {"name": "فروشگاه حضوری", "tagline": "ویرایش ادمین"},
               "home": {"why_us": {"items": [{"body": original}]}}}
    assert client.put("/admin/site", json={"payload": payload}, headers=tok("super_admin")).status_code == 200
    monkeypatch.setattr(pickup_content, "pickup_available", lambda: False)
    assert client.get("/site").json()["home"]["why_us"]["items"][0]["body"] != original
    assert client.get("/site").json()["site"]["name"] == "فروشگاه حضوری"
    assert client.get("/site").json()["site"]["tagline"] == "ویرایش ادمین"
    assert client.get("/admin/site").status_code in (401, 403)
    saved = client.get("/admin/site", headers=tok("super_admin")).json()
    assert saved["home"]["why_us"]["items"][0]["body"] == original
    monkeypatch.setattr(pickup_content, "pickup_available", lambda: True)
    assert client.get("/site").json()["home"]["why_us"]["items"][0]["body"] == original
    monkeypatch.setattr(pickup_content, "pickup_available", lambda: False)
    assert client.get("/site").json()["home"]["why_us"]["items"][0]["body"] != original
    assert client.get("/admin/site", headers=tok("super_admin")).json() == saved


def test_platform_vendor_and_auto_offer():
    client = _client()
    db = TestingSession()
    ensure_platform_offers(db)
    db.commit()
    db.close()
    h = tok("super_admin")
    r = client.post("/admin/products", json={"sku": "MP-1", "name_fa": "کالای مرجع", "price_toman": 5000, "stock": 4}, headers=h)
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    offers = client.get(f"/products/{pid}/offers").json()
    assert len(offers) == 1
    o = offers[0]
    assert o["vendor"]["id"] == 1 and o["vendor"]["kind"] == "platform"
    assert o["price_toman"] == 5000 and o["in_stock"] is True
    assert "stock" not in o  # public payload hides exact counts
    internal = client.get(f"/internal/products/{pid}", headers=INTERNAL_HEADERS).json()
    assert internal["vendor_id"] == 1 and internal["offer_id"] == o["id"]


def test_internal_product_includes_campaign_category():
    client = _client()
    db = TestingSession()
    category = models.Category(slug="campaign-category", name_fa="دسته کمپین")
    db.add(category)
    db.flush()
    subcategory = models.Subcategory(category_id=category.id, slug="campaign-subcategory", name_fa="زیر دسته کمپین")
    db.add(subcategory)
    db.commit()
    subcategory_id, category_id = subcategory.id, category.id
    db.close()

    product = client.post("/admin/products", json={"sku": "CAMPAIGN-CAT-1", "name_fa": "کالای کمپین",
        "price_toman": 1000, "stock": 1, "subcategory_id": subcategory_id}, headers=tok("super_admin"))
    assert product.status_code == 200, product.text
    internal = client.get(f"/internal/products/{product.json()['id']}", headers=INTERNAL_HEADERS)
    assert internal.status_code == 200, internal.text
    assert internal.json()["category_id"] == category_id


def test_admin_vendor_crud_and_rbac():
    client = _client()
    assert client.post("/admin/vendors", json={"slug": "v-a", "name_fa": "الف"}, headers=tok("customer")).status_code == 403
    assert client.post("/admin/vendors", json={"slug": "v-a", "name_fa": "الف"}, headers=tok("vendor")).status_code == 403
    r = client.post("/admin/vendors", json={"slug": "v-a", "name_fa": "الف", "owner_user_id": 42,
                                            "fulfillment_modes": ["in_person_pickup", "vendor_shipping"]}, headers=tok("admin"))
    assert r.status_code == 200, r.text
    vid = r.json()["id"]
    assert r.json()["status"] == "pending"
    assert client.post("/admin/vendors", json={"slug": "v-b", "name_fa": "ب", "fulfillment_modes": ["drone"]},
                       headers=tok("super_admin")).status_code == 422
    # wholesale is a sales channel / pricing model, not a delivery mode
    assert client.post("/admin/vendors", json={"slug": "v-c", "name_fa": "ج", "fulfillment_modes": ["wholesale"]},
                       headers=tok("super_admin")).status_code == 422
    # pending vendors are not public
    assert all(v["slug"] != "v-a" for v in client.get("/vendors").json())
    assert client.patch(f"/admin/vendors/{vid}", json={"status": "active"}, headers=tok("super_admin")).status_code == 200
    assert any(v["slug"] == "v-a" for v in client.get("/vendors").json())
    # platform vendor cannot be suspended
    assert client.patch("/admin/vendors/1", json={"status": "suspended"}, headers=tok("super_admin")).status_code == 409
    # the vendor sees only its own shop
    me = client.get("/vendor/me", headers=tok("vendor", sub="42"))
    assert me.status_code == 200 and me.json()["vendor"]["slug"] == "v-a"
    assert client.get("/vendor/me", headers=tok("customer", sub="42")).status_code == 403
    assert client.get("/vendor/me", headers=tok("vendor", sub="43")).status_code == 404


def test_platform_store_toggle_is_admin_only_persistent_and_audited():
    import json

    client = _client()
    admin = tok("super_admin", sub="73")
    v = client.post("/admin/vendors", json={"slug": "platform-mark-test", "name_fa": "فروشگاه"}, headers=admin).json()
    assert v["is_platform_store"] is False
    path = f"/admin/vendors/{v['id']}"
    body = {"is_platform_store": True}
    assert client.patch(path, json=body, headers=tok("vendor")).status_code == 403
    assert client.patch(path, json=body, headers=admin).json()["is_platform_store"] is True
    assert client.patch(path, json=body, headers=admin).status_code == 200
    rows = client.get("/admin/vendors", headers=admin).json()
    assert next(row for row in rows if row["id"] == v["id"])["is_platform_store"] is True

    with TestingSession() as db:
        event = db.query(models.AuditLog).filter_by(action="set_platform_store", entity_id=str(v["id"])).one()
        assert event.actor_user_id == 73
        assert event.created_at is not None
        assert json.loads(event.before_json) == {"is_platform_store": False}
        assert json.loads(event.after_json) == {"is_platform_store": True}
        assert db.get(models.Vendor, v["id"]).kind == "third_party"
        db.delete(event)
        db.delete(db.get(models.Vendor, v["id"]))
        db.commit()
