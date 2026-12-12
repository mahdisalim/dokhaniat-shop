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


def test_notify_me_flow_and_restock_notifies(monkeypatch):
    import httpx
    from app import stock_alerts
    from app.config import settings

    monkeypatch.setattr(stock_alerts._stock_alert_pool, "submit", lambda fn, *args: fn(*args))
    calls = []
    monkeypatch.setattr(settings, "notifications_service_url", "http://notifications:8000")
    monkeypatch.setenv("NOTIF_SMS_NON_OTP_ENABLED", "false")

    class Response:
        status_code = 200

        def __init__(self, channel):
            self.channel = channel

        def json(self):
            status = "skipped" if self.channel == "sms" and os.environ.get("NOTIF_SMS_NON_OTP_ENABLED") != "true" else "queued"
            return {"messages": [{"channel": self.channel, "status": status}]}

    def fake_post(url, *, json, **kwargs):
        channel = json["to"][0]["channel"]
        calls.append((url, channel, json["idempotency_key"]))
        return Response(channel)

    monkeypatch.setattr(httpx, "post", fake_post)
    c = _client()
    db = TS()
    p = Product(sku="SA-1", name_fa="کالای ناموجود", price_toman=1000, stock=0, reserved=0, is_active=True)
    db.add(p); db.commit(); db.refresh(p); pid = p.id; db.close()
    assert c.post(f"/products/{pid}/notify-me", json={}).status_code == 422
    assert c.post(f"/products/{pid}/notify-me", json={"email": "bad"}).status_code == 422
    assert c.post(f"/products/{pid}/notify-me", json={"phone": "123"}).status_code == 422
    r = c.post(f"/products/{pid}/notify-me", json={"phone": "۰۹۱۲۱۲۳۴۵۶۷"})
    assert r.status_code == 200 and r.json()["ok"] and "ایمیل ثبت کنید" in r.json()["message_fa"]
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
    assert rows and sum(a.notified_at is not None for a in rows) == 1
    assert next(a for a in rows if a.channel == "email").notified_at is not None
    assert next(a for a in rows if a.channel == "sms").notified_at is None
    # Disabled non-OTP SMS is filtered locally; it never reaches notifications.
    assert {call[1] for call in calls} == {"email"}
    # When SMS is later enabled, the still-pending alert gets a fresh idempotency key.
    monkeypatch.setenv("NOTIF_SMS_NON_OTP_ENABLED", "true")
    from app.stock_alerts import notify_products
    db.close()
    db = TS()
    assert notify_products(db, [pid]) == 1
    sms_keys = [call[2] for call in calls if call[1] == "sms"]
    assert len(sms_keys) == 1
    db.close()
    db.close()
    # in stock now -> no new alert stored
    r = c.post(f"/products/{pid}/notify-me", json={"email": "qa2@example.test"})
    assert r.json().get("already_in_stock") is True
    app.dependency_overrides.pop(get_db, None)


def test_empty_category_notifies_once_after_a_product_becomes_available(monkeypatch):
    from app.models import Category, CategoryStockAlert, Subcategory
    from app import stock_alerts
    import httpx
    from app.config import settings

    monkeypatch.setattr(stock_alerts._stock_alert_pool, "submit", lambda fn, *args: fn(*args))
    monkeypatch.setattr(settings, "notifications_service_url", "http://notifications:8000")
    calls = []

    def fake_post(url, *, json, **kwargs):
        channel = json["to"][0]["channel"]
        calls.append((channel, json["idempotency_key"]))
        status = "skipped" if channel == "sms" and os.environ.get("NOTIF_SMS_NON_OTP_ENABLED") != "true" else "queued"
        return type("Response", (), {"status_code": 200,
            "json": lambda self: {"messages": [{"channel": channel, "status": status}]}})()

    monkeypatch.setenv("NOTIF_SMS_NON_OTP_ENABLED", "false")
    monkeypatch.setattr(httpx, "post", fake_post)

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
    sms = c.post(path, json={"phone": "+989121234567"}).json()
    assert "ایمیل ثبت کنید" in sms["message_fa"]
    with TS.begin() as db:
        db.add(Product(sku="CATEGORY-ALERT", name_fa="نمونه", subcategory_id=sub_id, stock=4))
    with TS() as db:
        pending = db.query(CategoryStockAlert).filter_by(category_id=category_id).all()
        assert len(pending) == 1 and pending[0].channel == "sms"
    monkeypatch.setenv("NOTIF_SMS_NON_OTP_ENABLED", "true")
    from app.stock_alerts import notify_categories
    with TS() as db:
        notify_categories(db)
        assert db.query(CategoryStockAlert).filter_by(category_id=category_id).count() == 0
    sms_keys = [key for channel, key in calls if channel == "sms"]
    assert len(sms_keys) == 1
    assert c.post(path, json=body).json()["already_in_stock"]
    app.dependency_overrides.pop(get_db, None)


def test_stock_notifications_are_queued_after_commit_only_on_availability_transition(monkeypatch):
    import httpx
    from app import stock_alerts
    from app.config import settings

    monkeypatch.setattr(settings, "notifications_service_url", "http://notifications:8000")
    monkeypatch.setenv("NOTIF_SMS_NON_OTP_ENABLED", "false")
    queued = []
    calls = []
    monkeypatch.setattr(stock_alerts._stock_alert_pool, "submit", lambda fn, *args: queued.append((fn, args)))

    class Response:
        status_code = 200

        def json(self):
            return {"messages": [{"channel": "email", "status": "queued"}]}

    def fake_post(url, *, json, **kwargs):
        calls.append(json["to"][0]["channel"])
        return Response()

    monkeypatch.setattr(httpx, "post", fake_post)
    c = _client()
    with TS.begin() as db:
        product = Product(sku="ASYNC-1", name_fa="نمونه", price_toman=1000, stock=0, reserved=0, is_active=True)
        db.add(product)
        db.flush()
        product_id = product.id
    assert c.post(f"/products/{product_id}/notify-me", json={"email": "async@example.test"}).json()["ok"]

    with TS() as db:
        LocalDbInventory().set_on_hand(db, product_id, 3, reason="manual_adjust", note="restock")
    product_jobs = [(job, args) for job, args in queued if args[1] == (product_id,)]
    assert len(product_jobs) == 1 and calls == []
    job, args = product_jobs[0]
    queued.remove(product_jobs[0])
    job(*args)
    assert calls == ["email"]
    with TS() as db:
        alert = db.query(StockAlert).filter_by(product_id=product_id).one()
        assert alert.notified_at is not None

    with TS() as db:
        LocalDbInventory().set_on_hand(db, product_id, 5, reason="manual_adjust", note="increase")
    assert not any(args[1] == (product_id,) for _, args in queued)
    app.dependency_overrides.pop(get_db, None)
