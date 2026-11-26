"""Vendor service: onboarding → approval (catalog + auth sync) → offers → events → status write-back."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "test-secret")

import jwt
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from conftest import INTERNAL_HEADERS
from app import core
from app.db import Base, get_db
from app.main import app

engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base.metadata.create_all(bind=engine)


def _db():
    db = Session()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = _db
client = TestClient(app)


class FakeCore:
    def __init__(self):
        self.calls = []
        self.offers = []
        self.notified = []

    def __call__(self, method, base, path, *, json=None, params=None):
        self.calls.append((method, path, json))
        if path == "/internal/vendors" and method == "POST":
            return 200, {"id": 9, "slug": json["slug"], "status": json["status"]}
        if path.startswith("/internal/vendors/9/offers") and method == "POST":
            o = {"id": 50, **json, "reserved": 0}
            self.offers.append(o)
            return 200, o
        if path == "/internal/vendors/9/offers":
            return 200, self.offers
        if path.startswith("/internal/vendors/9") and method == "PATCH":
            return 200, {"id": 9, **(json or {})}
        if path.startswith("/internal/users/"):
            return 200, {"user_id": int(path.split("/")[3]), "role": json["role"]}
        if path == "/products":
            return 200, [{"id": 1, "sku": "A1", "name_fa": "تنباکو", "slug": "t", "image_path": None, "price_toman": 1000}]
        if path.startswith("/internal/products/"):
            return (200, {"id": 1}) if path.endswith("/1") else (404, {"detail": "no"})
        if path == "/internal/send":
            self.notified.append(json)
            return 200, {"ok": True}
        if path.startswith("/internal/vendor-orders/") and path.endswith("/status"):
            return 200, {**SNAP, "status": json["status"], "tracking_code": json.get("tracking_code"), "version": 3}
        if path == "/internal/vendor-orders":
            return 200, [SNAP]
        return 404, {"detail": "unexpected"}


SNAP = {"id": 700, "order_id": 70, "vendor_id": 9, "status": "new", "payment_status": "unpaid",
        "fulfillment_mode": "vendor_shipping", "subtotal_toman": 1600, "tracking_code": None, "version": 1,
        "items": [{"product_id": 1, "offer_id": 50, "name_fa": "تنباکو", "qty": 2, "unit_price_toman": 800}]}


def tok(sub, role="customer"):
    return {"Authorization": "Bearer " + jwt.encode({"sub": str(sub), "role": role, "type": "access"}, "test-secret", algorithm="HS256")}


def test_full_vendor_flow(monkeypatch):
    fake = FakeCore()
    monkeypatch.setattr(core, "request", fake)
    u, admin = tok(31), tok(1, "super_admin")
    assert client.get("/me", headers=u).status_code == 404
    app_body = {"shop_name_fa": "فروشگاه نمونه", "slug": "sample-shop", "phone": "09120000000", "email": "v@example.test",
                "sales_mode": "both", "delivery_modes": ["vendor_shipping", "in_person_pickup"]}
    assert client.post("/applications", json=app_body, headers=u).status_code == 422  # pickup address required
    app_body["pickup_address"] = "تهران، خیابان نمونه"
    assert client.post("/applications", json={**app_body, "slug": "Bad Slug"}, headers=u).status_code == 422
    assert client.post("/applications", json={**app_body, "sales_mode": "wholesale"}, headers=u).status_code == 422
    r = client.post("/applications", json=app_body, headers=u)
    assert r.status_code == 200 and r.json()["status"] == "pending"
    assert client.post("/applications", json=app_body, headers=tok(32)).status_code == 409  # slug taken
    # not approved yet
    assert client.get("/offers", headers=u).status_code == 403
    assert client.post("/me/documents", json={"title": "جواز کسب"}, headers=u).status_code == 200
    # admin
    assert client.get("/admin/vendors", headers=u).status_code == 403
    rows = client.get("/admin/vendors", headers=admin).json()
    pid = rows[0]["id"]
    r = client.post(f"/admin/vendors/{pid}/approve", headers=admin, json={"note": ""})
    assert r.status_code == 200 and r.json()["status"] == "approved" and r.json()["catalog_vendor_id"] == 9
    assert ("POST", "/internal/users/31/role", {"role": "vendor"}) in fake.calls
    # offers
    assert client.get("/products/search", params={"q": "تن"}, headers=u).json()[0]["id"] == 1
    r = client.post("/offers", json={"product_id": 1, "price_toman": 800, "stock": 5}, headers=u)
    assert r.status_code == 200 and r.json()["sale_mode"] == "both"
    assert r.json()["fulfillment_modes"] == ["vendor_shipping", "in_person_pickup"]
    assert len(client.get("/offers", headers=u).json()) == 1
    # product request
    rq = client.post("/product-requests", json={"name_fa": "طعم جدید"}, headers=u).json()
    assert client.post(f"/admin/product-requests/{rq['id']}/approve", json={"catalog_product_id": 99}, headers=admin).status_code == 422
    assert client.post(f"/admin/product-requests/{rq['id']}/approve", json={"catalog_product_id": 1}, headers=admin).json()["status"] == "approved"
    # events (dedupe + version + notify on paid)
    ev = {"event_id": "ev-00000001", "type": "suborder.upsert", "data": SNAP}
    assert client.post("/internal/events", json=ev).status_code == 403
    assert client.post("/internal/events", json=ev, headers=INTERNAL_HEADERS).json()["applied"] is True
    assert client.post("/internal/events", json=ev, headers=INTERNAL_HEADERS).json()["duplicate"] is True
    assert not fake.notified
    paid = {**SNAP, "payment_status": "paid", "version": 2}
    client.post("/internal/events", json={"event_id": "ev-00000002", "type": "suborder.upsert", "data": paid}, headers=INTERNAL_HEADERS)
    stale = {**SNAP, "status": "cancelled", "version": 1}
    client.post("/internal/events", json={"event_id": "ev-00000003", "type": "suborder.upsert", "data": stale}, headers=INTERNAL_HEADERS)
    client.post("/internal/events", json={"event_id": "ev-00000004", "type": "suborder.upsert", "data": {**paid, "version": 2}}, headers=INTERNAL_HEADERS)
    assert len(fake.notified) == 1 and fake.notified[0]["event"] == "vendor_new_suborder"
    inbox = client.get("/suborders", headers=u).json()
    assert len(inbox) == 1 and inbox[0]["status"] == "new" and inbox[0]["payment_status"] == "paid"
    assert client.get("/suborders/700", headers=tok(32)).status_code == 404
    r = client.post("/suborders/700/status", json={"status": "accepted"}, headers=u)
    assert r.status_code == 200 and r.json()["status"] == "accepted"
    dash = client.get("/dashboard", headers=u).json()
    assert dash["offers"]["total"] == 1 and dash["suborders"]["open"] == 1
    # suspend → offers blocked, role back to customer; reactivate
    assert client.post(f"/admin/vendors/{pid}/suspend", json={"note": "x"}, headers=admin).json()["status"] == "suspended"
    assert ("POST", "/internal/users/31/role", {"role": "customer"}) in fake.calls
    assert client.get("/offers", headers=u).status_code == 403
    assert client.post(f"/admin/vendors/{pid}/reactivate", headers=admin).json()["status"] == "approved"
    detail = client.get(f"/admin/vendors/{pid}", headers=admin).json()
    assert detail["offers"] and detail["suborders"] and detail["documents"]


def test_core_down_is_502(monkeypatch):
    monkeypatch.setattr(core, "request", lambda *a, **k: (503, {"detail": "core_unreachable"}))
    u, admin = tok(41), tok(1, "super_admin")
    client.post("/applications", json={"shop_name_fa": "دوم", "slug": "second-shop"}, headers=u)
    pid = next(v["id"] for v in client.get("/admin/vendors", headers=admin).json() if v["slug"] == "second-shop")
    assert client.post(f"/admin/vendors/{pid}/approve", json={}, headers=admin).status_code == 502
    assert client.get("/me", headers=u).json()["status"] == "pending"
