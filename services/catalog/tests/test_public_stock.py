from conftest import INTERNAL_HEADERS
import os
os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "test-secret")

from fastapi.testclient import TestClient
import jwt

from app.db import Base, get_db
from app.main import app
from app import models  # noqa
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base.metadata.create_all(bind=engine)


def override_db():
    db = TestingSession()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_db
client = TestClient(app)


def admin_headers():
    token = jwt.encode({"sub": "1", "role": "admin", "type": "access"}, "test-secret", algorithm="HS256")
    return {"Authorization": f"Bearer {token}"}


def _make(sku, stock):
    h = admin_headers()
    c = client.post("/admin/categories", json={"slug": f"ps-{sku}", "name_fa": sku}, headers=h)
    assert c.status_code == 200, c.text
    s = client.post("/admin/subcategories", json={"category_id": c.json()["id"], "slug": f"ps-s-{sku}", "name_fa": sku}, headers=h)
    assert s.status_code == 200, s.text
    r = client.post("/admin/products", json={
        "subcategory_id": s.json()["id"], "sku": sku, "name_fa": sku,
        "price_toman": 1000, "stock": stock, "is_active": True,
    }, headers=h)
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_threshold_default_and_public_payload():
    h = admin_headers()
    r = client.get("/admin/display-settings", headers=h)
    assert r.status_code == 200
    assert r.json()["public_low_stock_threshold"] == 5
    p10 = _make("PS-10", 10)
    p5 = _make("PS-5", 5)
    p1 = _make("PS-1", 1)
    p0 = _make("PS-0", 0)
    d10 = client.get(f"/products/{p10}").json()
    assert d10["stock_status"] == "in_stock"
    assert d10.get("remaining") is None
    assert "stock" not in d10 and "on_hand" not in d10 and "reserved" not in d10
    d5 = client.get(f"/products/{p5}").json()
    assert d5["stock_status"] == "low" and d5["remaining"] == 5
    assert "stock" not in d5
    d1 = client.get(f"/products/{p1}").json()
    assert d1["stock_status"] == "low" and d1["remaining"] == 1
    d0 = client.get(f"/products/{p0}").json()
    assert d0["stock_status"] == "out" and d0["remaining"] == 0
    internal = client.get(f"/internal/products/{p10}", headers=INTERNAL_HEADERS).json()
    assert internal["stock"] == 10 and internal["on_hand"] == 10
    r = client.put("/admin/display-settings", json={"public_low_stock_threshold": 5}, headers=h)
    assert r.json()["public_low_stock_threshold"] == 5


def test_internal_routes_need_token_p1():
    assert client.get("/internal/products/1").status_code == 403
    assert client.post("/internal/inventory/reserve", json={"order_id": 1, "items": []}).status_code == 403
    assert client.get("/docs").status_code == 404
