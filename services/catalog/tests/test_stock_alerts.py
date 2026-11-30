"""Back-in-stock alerts: subscribe, validation, dedupe, notify on restock via any session."""
import os
os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "test-secret")

import jwt
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import Base, get_db
from app import models  # noqa: F401
from app.models import Product, StockAlert
from app.main import app
from app.inventory.local import LocalDbInventory

engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
TS = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base.metadata.create_all(bind=engine)


def _db():
    db = TS()
    try:
        yield db
    finally:
        db.close()


def _client():
    app.dependency_overrides[get_db] = _db
    return TestClient(app)


def _admin():
    t = jwt.encode({"sub": "1", "role": "admin", "type": "access"}, "test-secret", algorithm="HS256")
    return {"Authorization": f"Bearer {t}"}


def test_notify_me_flow_and_restock_notifies():
    c = _client()
    db = TS()
    p = Product(sku="SA-1", name_fa="کالای ناموجود", price_toman=1000, stock=0, reserved=0, is_active=True)
    db.add(p); db.commit(); db.refresh(p); pid = p.id; db.close()
    assert c.post(f"/products/{pid}/notify-me", json={}).status_code == 422
    assert c.post(f"/products/{pid}/notify-me", json={"email": "bad"}).status_code == 422
    assert c.post(f"/products/{pid}/notify-me", json={"phone": "123"}).status_code == 422
    r = c.post(f"/products/{pid}/notify-me", json={"phone": "۰۹۱۲۱۲۳۴۵۶۷"})
    assert r.status_code == 200 and r.json()["ok"]
    r = c.post(f"/products/{pid}/notify-me", json={"phone": "+989121234567"})
    assert r.json().get("duplicate") is True
    assert c.post(f"/products/{pid}/notify-me", json={"email": "qa@example.test"}).status_code == 200
    assert c.post("/products/999999/notify-me", json={"email": "qa@example.test"}).status_code == 404
    lst = c.get("/admin/stock-alerts", headers=_admin()).json()
    assert len(lst["items"]) == 2 and lst["pending_by_product"][0]["count"] == 2
    assert c.get("/admin/stock-alerts").status_code in (401, 403)
    # restock through the inventory backend (a different code path than the API)
    db = TS()
    LocalDbInventory().set_on_hand(db, pid, 3, reason="manual_adjust", note="QA")
    db.close()
    db = TS()
    rows = db.query(StockAlert).filter(StockAlert.product_id == pid).all()
    assert rows and all(a.notified_at is not None for a in rows)
    db.close()
    # in stock now -> no new alert stored
    r = c.post(f"/products/{pid}/notify-me", json={"email": "qa2@example.test"})
    assert r.json().get("already_in_stock") is True
    app.dependency_overrides.pop(get_db, None)


def test_empty_category_notifies_once_after_a_product_becomes_available():
    from app.models import Category, CategoryStockAlert, Subcategory

    c = _client()
    with TS.begin() as db:
        category = Category(slug="alert-category", name_fa="آزمون")
        sub = Subcategory(slug="alert-sub", name_fa="آزمون", category=category)
        db.add(sub)
        db.flush()
        category_id, sub_id = category.id, sub.id
    path = f"/categories/{category_id}/notify-me"
    body = {"email": "category@example.test"}
    assert c.post(path, json=body).json()["ok"]
    assert c.post(path, json=body).json()["duplicate"]
    with TS.begin() as db:
        db.add(Product(sku="CATEGORY-ALERT", name_fa="نمونه", subcategory_id=sub_id, stock=4))
    with TS() as db:
        assert db.query(CategoryStockAlert).filter_by(category_id=category_id).count() == 0
    assert c.post(path, json=body).json()["already_in_stock"]
    app.dependency_overrides.pop(get_db, None)
