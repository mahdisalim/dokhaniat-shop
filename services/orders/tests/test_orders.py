from conftest import INTERNAL_HEADERS, checkout_with_saved_address  # noqa: F401 - re-exported for sibling tests
import os
os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "test-secret")

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
import jwt
from app.db import Base, get_db
from app.main import app
from app import models  # noqa
import app.main as main_mod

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

class FakeResp:
    def __init__(self, data, code=200):
        self._data = data
        self.status_code = code
        self.text = str(data)
    def json(self):
        return self._data

class FakeClient:
    catalog = {1: {"id": 1, "sku": "DEMO", "name_fa": "نمونه", "price_toman": 1000, "stock": 10, "on_hand": 10, "reserved": 0, "is_active": True, "deleted_at": None}}

    def __init__(self, *a, **k): pass
    def __enter__(self): return self
    def __exit__(self, *a): pass
    def get(self, url, params=None, **kw):
        u = str(url or "")
        if "quote-state" in u:
            return FakeResp({"ok": True, "state": "none", "items": []})
        if "/internal/products" in u:
            ids = []
            if params and params.get("ids"):
                ids = [int(x) for x in str(params.get("ids")).split(",") if str(x).strip().isdigit()]
            elif "?" in u and "ids=" in u:
                qs = u.split("ids=", 1)[1].split("&", 1)[0]
                ids = [int(x) for x in qs.split(",") if x.strip().isdigit()]
            else:
                tail = u.rstrip("/").split("/")[-1]
                if tail.isdigit():
                    ids = [int(tail)]
            rows = []
            for i in ids or list(FakeClient.catalog):
                row = dict(FakeClient.catalog.get(i) or {})
                if row:
                    rows.append(row)
            if tail_is_single(u, params):
                if not rows:
                    return FakeResp({"detail": "not found"}, 404)
                return FakeResp(rows[0])
            return FakeResp(rows)
        pid = 1
        row = dict(FakeClient.catalog.get(pid) or {"id": 1, "sku": "DEMO", "name_fa": "نمونه", "price_toman": 1000, "stock": 10, "is_active": True})
        return FakeResp(row)
    def post(self, url, json=None, **kw):
        u = str(url or "")
        if "quote-" in u:
            action = u.rstrip("/").split("/")[-1]
            state = "held" if action in ("quote-hold", "quote-adjust") else ("transferred" if action == "quote-transfer" else "released")
            if action == "quote-transfer":
                return FakeResp({"ok": True, "held": False, "state": "none", "items": []})
            return FakeResp({"ok": True, "state": state, "items": (json or {}).get("items") or []})
        return FakeResp({"ok": True})

def tail_is_single(url, params):
    if params and params.get("ids"):
        return False
    if "ids=" in str(url):
        return False
    tail = str(url).rstrip("/").split("/")[-1]
    return tail.isdigit()

main_mod.httpx.Client = FakeClient
import app.inventory_client as inv_mod
inv_mod.httpx.Client = FakeClient
import app.quotes_api as quotes_api_mod
quotes_api_mod.httpx.Client = FakeClient
import app.catalog_client as catalog_client_mod
catalog_client_mod.httpx.Client = FakeClient
import app.quote_inventory as quote_inv_mod
quote_inv_mod.httpx.Client = FakeClient

def auth():
    token = jwt.encode({"sub": "7", "role": "customer", "type": "access"}, "test-secret", algorithm="HS256")
    return {"Authorization": f"Bearer {token}"}

def test_health():
    assert client.get("/health").json()["service"] == "orders"

def test_cart_checkout_mark_paid():
    h = auth()
    r = client.post("/cart/items", json={"product_id": 1, "qty": 2}, headers=h)
    assert r.status_code == 200
    assert r.json()["total_toman"] == 2000
    r = checkout_with_saved_address(client, "/checkout", json={"shipping_address": "تهران"}, headers=h)
    assert r.status_code == 200
    order_id = r.json()["id"]
    r = client.post(f"/internal/mark-paid/{order_id}", headers=INTERNAL_HEADERS)
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "pending"
    assert body.get("paid_at")


def test_saved_address_normalizes_postal_and_checkout_ignores_client_address():
    h = auth()
    address = client.post("/addresses", json={
        "full_name": "گیرندهٔ آزمون", "phone": "۰۹۱۲-۳۴۵۶۷۸۹", "province": "تهران", "city": "تهران",
        "line1": "خیابان آزمون، پلاک ۱", "postal_code": "۱۲۳۴۵-۶۷۸۹۰", "is_default": True,
    }, headers=h)
    assert address.status_code == 200, address.text
    saved = address.json()
    assert saved["phone"] == "09123456789"
    assert saved["postal_code"] == "1234567890"

    assert client.post("/cart/items", json={"product_id": 1, "qty": 1}, headers=h).status_code == 200
    missing = client.post("/checkout", json={"shipping_address": "آدرس جعلی"}, headers=h)
    assert missing.status_code == 422
    assert missing.json()["detail"]["code"] == "address_required"

    order = client.post("/checkout", json={
        "address_id": saved["id"], "shipping_address": "آدرس جعلی", "shipping_method": "standard",
    }, headers=h)
    assert order.status_code == 200, order.text
    out = order.json()
    assert out["shipping_address"] == "گیرندهٔ آزمون | 09123456789 | تهران | خیابان آزمون، پلاک ۱ | 1234567890"
    assert out["address_id"] == saved["id"]
    assert out["ship_name"] == "گیرندهٔ آزمون"
    assert out["ship_phone"] == "09123456789"
    assert out["ship_city"] == "تهران"
    assert out["ship_postal_code"] == "1234567890"
    invoice = client.get(f"/admin/orders/{out['id']}/invoice", headers=_admin())
    assert invoice.status_code == 200 and invoice.json()["shipping_to"]["postal_code"] == "1234567890"
    invoice_html = client.get(f"/admin/orders/{out['id']}/invoice.html", headers=_admin())
    assert invoice_html.status_code == 200 and "گیرندهٔ آزمون" in invoice_html.text and "1234567890" in invoice_html.text


def test_address_rejects_bad_postal_but_old_address_stays_listable():
    h = auth()
    for postal in ("123456789", "12345678901"):
        response = client.post("/addresses", json={
            "full_name": "گیرنده", "phone": "09123456789", "city": "تهران", "line1": "نشانی آزمون",
            "postal_code": postal,
        }, headers=h)
        assert response.status_code == 422
        assert response.json()["detail"]["code"] == "postal_code_required"

    from app.models import Address
    db = TestingSession()
    legacy = Address(user_id=7, full_name="", phone="", city="تهران", line1="آدرس قدیمی", postal_code="")
    db.add(legacy); db.commit(); legacy_id = legacy.id; db.close()
    listed = client.get("/addresses", headers=h)
    assert listed.status_code == 200
    assert any(row["id"] == legacy_id and row["postal_code"] == "" for row in listed.json())
    patched = client.patch(f"/addresses/{legacy_id}", json={"city": "کرج"}, headers=h)
    assert patched.status_code == 200 and patched.json()["postal_code"] == ""
    invalid_patch = client.patch(f"/addresses/{legacy_id}", json={"postal_code": "123456789"}, headers=h)
    assert invalid_patch.status_code == 422
    assert invalid_patch.json()["detail"]["code"] == "postal_code_required"


def test_checkout_rejects_an_address_owned_by_another_user():
    other = {"Authorization": "Bearer " + jwt.encode(
        {"sub": "991", "role": "customer", "type": "access"}, "test-secret", algorithm="HS256")}
    created = client.post("/addresses", json={
        "full_name": "گیرندهٔ دیگر", "phone": "09123456789", "city": "تهران", "line1": "نشانی دیگر",
        "postal_code": "1234567890",
    }, headers=other)
    assert created.status_code == 200, created.text
    h = auth()
    assert client.post("/cart/items", json={"product_id": 1, "qty": 1}, headers=h).status_code == 200
    response = client.post("/checkout", json={"address_id": created.json()["id"]}, headers=h)
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "address_invalid"


def test_checkout_preserves_main_total_when_club_is_unavailable(monkeypatch):
    from app import club_client
    from app.models import Cart, CartItem
    import httpx

    h = auth()
    totals = []
    cases = ("blank", "timeout", "server_error")
    for mode in cases:
        # A pending checkout does not consume the cart; isolate each fallback case.
        db = TestingSession()
        carts = db.query(Cart).filter(Cart.user_id == 7, Cart.channel == "retail").all()
        for cart in carts:
            db.query(CartItem).filter(CartItem.cart_id == cart.id).delete(synchronize_session=False)
        db.commit()
        db.close()
        assert client.post("/cart/items", json={"product_id": 1, "qty": 2}, headers=h).status_code == 200
        if mode == "blank":
            monkeypatch.setattr(club_client.settings, "club_service_url", "")
        elif mode == "timeout":
            monkeypatch.setattr(club_client.settings, "club_service_url", "http://club")

            def timeout(*_args, **_kwargs):
                raise httpx.TimeoutException("club timed out")

            monkeypatch.setattr(club_client.httpx, "post", timeout)
        else:
            monkeypatch.setattr(club_client.settings, "club_service_url", "http://club")

            def server_error(url, **_kwargs):
                request = httpx.Request("POST", url)
                return httpx.Response(500, request=request)

            monkeypatch.setattr(club_client.httpx, "post", server_error)

        response = checkout_with_saved_address(client, "/checkout", json={"shipping_address": "تهران"}, headers=h)
        assert response.status_code == 200
        totals.append(response.json()["total_toman"])

    assert totals[1:] == [totals[0], totals[0]]


def test_order_status_history_invoice_fbt():
    import jwt
    from app.models import Order, OrderItem, OrderStatusHistory, AuditLog
    token = jwt.encode({"sub": "1", "role": "admin", "type": "access"}, "test-secret", algorithm="HS256")
    h = {"Authorization": f"Bearer {token}"}
    db = TestingSession()
    from datetime import datetime, timezone
    o = Order(user_id=1, status="packing", total_toman=5000, shipping_address="x", paid_at=datetime.now(timezone.utc))
    db.add(o); db.flush()
    db.add(OrderItem(order_id=o.id, product_id=1, sku="A", name_fa="A", unit_price_toman=2500, qty=2))
    db.add(OrderItem(order_id=o.id, product_id=2, sku="B", name_fa="B", unit_price_toman=0, qty=1))
    db.commit(); oid = o.id; db.close()
    r = client.patch(f"/admin/orders/{oid}", json={"status": "shipped", "tracking_code": "IS-TEST"}, headers=h)
    assert r.status_code == 200, r.text
    db = TestingSession()
    assert db.query(OrderStatusHistory).filter(OrderStatusHistory.order_id == oid).count() == 1
    assert db.query(AuditLog).count() >= 1
    db.close()
    r = client.get(f"/admin/orders/{oid}/invoice", headers=h)
    assert r.status_code == 200
    r = client.get(f"/admin/orders/{oid}/invoice.html", headers=h)
    assert r.status_code == 200 and "فاکتور" in r.text
    r = client.get("/public/fbt/1")
    assert r.status_code == 200
    assert 2 in r.json()["product_ids"]


def _admin():
    token = jwt.encode({"sub": "1", "role": "admin", "type": "access"}, "test-secret", algorithm="HS256")
    return {"Authorization": f"Bearer {token}"}


def test_consultation_types_and_validation():
    types = client.get("/consultations/types").json()
    keys = [t["key"] for t in types]
    assert keys == ["product_inquiry", "wholesale", "vendor_lead", "smart_home", "bms", "hotel", "building",
                    "smart_lock", "industrial", "solar", "general"]
    assert all(t["steps"] and t["label_fa"] for t in types)
    base = {"contact_name": "مهدی", "phone": "۰۹۱۲۱۲۳۴۵۶۷"}
    assert client.post("/consultations", json={**base, "project_type": "general", "details": {"topic": "x", "city": "y"}}).status_code == 401
    h = auth()
    # missing required fields
    r = client.post("/consultations", json={**base, "project_type": "bms", "details": {}}, headers=h)
    assert r.status_code == 422
    fields = r.json()["detail"]["fields"]
    assert {"building_type", "floors", "stage", "systems", "city"} <= set(fields)
    # bad option / range / type
    r = client.post("/consultations", json={**base, "project_type": "hotel",
                    "details": {"rooms_count": 0, "stage": "x", "features": ["nope"], "city": "تهران"}}, headers=h)
    assert r.status_code == 422 and {"rooms_count", "stage", "features"} <= set(r.json()["detail"]["fields"])
    assert client.post("/consultations", json={**base, "project_type": "spaceship", "details": {}}, headers=h).status_code == 422
    assert client.post("/consultations", json={**base, "phone": "123", "project_type": "general", "details": {"topic": "x", "city": "y"}}, headers=h).status_code == 422
    assert client.post("/consultations", json={**base, "email": "bad@", "project_type": "general", "details": {"topic": "x", "city": "y"}}, headers=h).status_code == 422
    # valid solar (Persian digits normalised, unknown keys dropped)
    r = client.post("/consultations", json={**base, "project_type": "solar", "section_slug": "solar/solar-hybrid",
                    "details": {"system": "hybrid", "location": "roof", "capacity_kw": "۱۰", "city": "شیراز", "hack": "<x>"}}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["project_type"] == "solar"
    # builder flow: package snapshot → smart_home, details optional (legacy client without project_type)
    r = client.post("/consultations", json={**base, "package_snapshot": {"tier": "standard", "total_toman": 1000, "items": []}}, headers=h)
    assert r.status_code == 200 and r.json()["project_type"] == "smart_home"
    rows = client.get("/admin/consultations?project_type=solar", headers=_admin()).json()
    assert len(rows) == 1
    row = rows[0]
    assert row["project_type_fa"] == "نیروگاه خورشیدی"
    assert row["details"] == {"system": "hybrid", "location": "roof", "capacity_kw": 10, "city": "شیراز"}
    assert {"label_fa": "نوع سامانه", "value_fa": "سیستم خورشیدی هیبریدی", "key": "system"} in row["details_fa"]
    assert row["section_slug"] == "solar/solar-hybrid"
    assert len(client.get("/admin/consultations?project_type=smart_home", headers=_admin()).json()) == 1
    # honeypot silently dropped
    assert client.post("/consultations", json={**base, "honeypot": "bot"}).json()["id"] == 0


def test_account_addresses_consultations_invoice():
    h = auth()  # sub=7
    other = jwt.encode({"sub": "8", "role": "customer", "type": "access"}, "test-secret", algorithm="HS256")
    ho = {"Authorization": f"Bearer {other}"}

    r = client.post("/addresses", json={"label": "خانه", "full_name": "گیرنده", "phone": "09123456789",
                                         "city": "تهران", "line1": "خ آزادی", "postal_code": "1234567890", "is_default": True}, headers=h)
    assert r.status_code == 200, r.text
    aid = r.json()["id"]
    r = client.patch(f"/addresses/{aid}", json={"city": "کرج", "is_default": True}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["city"] == "کرج" and r.json()["is_default"] is True
    assert client.patch(f"/addresses/{aid}", json={"city": "قم"}, headers=ho).status_code == 404

    r = client.post("/consultations", json={
        "contact_name": "مهدی", "phone": "۰۹۱۲۱۲۳۴۵۶۷",
        "project_type": "general", "details": {"topic": "نورپردازی", "city": "تهران"},
    }, headers=h)
    assert r.status_code == 200, r.text
    cid = r.json()["id"]
    mine = client.get("/consultations/mine", headers=h)
    assert mine.status_code == 200, mine.text
    rows = mine.json()
    assert any(x["id"] == cid for x in rows)
    assert all("guest_token" not in x for x in rows)
    assert client.get("/consultations/mine", headers=ho).json() == []

    assert client.post("/cart/items", json={"product_id": 1, "qty": 1}, headers=h).status_code == 200
    o = checkout_with_saved_address(client, "/checkout", json={"shipping_address": "تهران"}, headers=h)
    assert o.status_code == 200, o.text
    oid = o.json()["id"]
    inv = client.get(f"/orders/{oid}/invoice.html", headers=h)
    assert inv.status_code == 200 and "فاکتور" in inv.text
    assert client.get(f"/orders/{oid}/invoice.html", headers=ho).status_code == 403
    hist = client.get(f"/orders/{oid}/history", headers=h)
    assert hist.status_code == 200
    assert isinstance(hist.json(), list)
    assert client.get(f"/orders/{oid}/history", headers=ho).status_code == 403


def test_admin_orders_search():
    h = auth()
    assert client.post("/cart/items", json={"product_id": 1, "qty": 1}, headers=h).status_code == 200
    o = checkout_with_saved_address(client, "/checkout", json={"shipping_address": "قم-جستجوی-ادمین"}, headers=h)
    assert o.status_code == 200, o.text
    oid = o.json()["id"]
    admin = _admin()
    found = client.get("/admin/orders?q=قم-جستجوی-ادمین", headers=admin)
    assert found.status_code == 200 and any(x["id"] == oid for x in found.json())
    by_id = client.get(f"/admin/orders?q={oid}", headers=admin)
    assert by_id.status_code == 200 and any(x["id"] == oid for x in by_id.json())
    none = client.get("/admin/orders?status=delivered", headers=admin)
    assert none.status_code == 200 and all(x["id"] != oid for x in none.json())
    pending = client.get("/admin/orders?status=pending_payment", headers=admin)
    assert pending.status_code == 200 and any(x["id"] == oid for x in pending.json())


def test_lifecycle_api_walk_and_notify():
    h = auth()
    assert client.post("/cart/items", json={"product_id": 1, "qty": 1}, headers=h).status_code == 200
    r = checkout_with_saved_address(client, "/checkout", json={"shipping_address": "تهران"}, headers=h)
    assert r.status_code == 200, r.text
    oid = r.json()["id"]
    assert r.json()["status"] == "pending"
    paid = client.post(f"/internal/mark-paid/{oid}", headers=INTERNAL_HEADERS).json()
    assert paid["status"] == "pending" and paid.get("paid_at")
    ah = _admin()
    assert client.patch(f"/admin/orders/{oid}", json={"status": "preparing"}, headers=ah).status_code == 409
    assert client.patch(f"/admin/orders/{oid}", json={"status": "rejected"}, headers=ah).status_code == 400
    ok = client.patch(f"/admin/orders/{oid}", json={"status": "accepted", "actor_name": "علی"}, headers=ah)
    assert ok.status_code == 200 and ok.json()["status"] == "accepted"
    assert client.patch(f"/admin/orders/{oid}", json={"status": "preparing"}, headers=ah).status_code == 200
    assert client.patch(f"/admin/orders/{oid}", json={"status": "packing"}, headers=ah).status_code == 200
    # mark_paid may have already assigned a tracking code — clear it to test the requirement
    assert client.patch(f"/admin/orders/{oid}", json={"tracking_code": ""}, headers=ah).status_code == 200
    assert client.patch(f"/admin/orders/{oid}", json={"status": "shipped"}, headers=ah).status_code == 400
    assert client.patch(f"/admin/orders/{oid}", json={"status": "shipped", "tracking_code": "TRK-1"}, headers=ah).status_code == 200
    assert client.patch(f"/admin/orders/{oid}", json={"status": "delivered"}, headers=ah).status_code == 200
    hist = client.get(f"/admin/orders/{oid}/history", headers=ah).json()
    assert any(x["to_status"] == "accepted" and x.get("actor_name") == "علی" for x in hist)
    lc = client.get(f"/admin/orders/{oid}/lifecycle", headers=ah).json()
    assert lc["status"] == "delivered" and lc["actions"] == []
    notes = client.get("/admin/notifications", headers=ah).json()
    assert notes["unread_count"] >= 1
    assert any(n["kind"] == "new_order" and str(n["entity_id"]) == str(oid) for n in notes["items"])
    nid = next(n["id"] for n in notes["items"] if str(n["entity_id"]) == str(oid))
    assert client.post(f"/admin/notifications/{nid}/read", headers=ah).status_code == 200


def test_cancel_requires_reason_and_blocks_later():
    h = auth()
    client.post("/cart/items", json={"product_id": 1, "qty": 1}, headers=h)
    oid = checkout_with_saved_address(client, "/checkout", json={"shipping_address": "x"}, headers=h).json()["id"]
    ah = _admin()
    assert client.patch(f"/admin/orders/{oid}", json={"status": "cancelled"}, headers=ah).status_code == 400
    r = client.patch(f"/admin/orders/{oid}", json={"status": "cancelled", "note": "موجودی کافی نبود"}, headers=ah)
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    assert client.patch(f"/admin/orders/{oid}", json={"status": "accepted"}, headers=ah).status_code == 409


def test_shop_settings_sales_phones():
    ah = _admin()
    r = client.put("/admin/shop-settings", json={"sales_phones": ["09120000000", "  "]}, headers=ah)
    assert r.status_code == 200 and r.json()["sales_phones"] == ["09120000000"]
    assert client.get("/admin/shop-settings", headers=ah).json()["sales_phones"] == ["09120000000"]
    client.put("/admin/shop-settings", json={"sales_phones": []}, headers=ah)


def test_cart_stock_cap_and_persian_error():
    h = auth()
    FakeClient.catalog[1] = {"id": 1, "sku": "DEMO", "name_fa": "نمونه", "price_toman": 1000, "stock": 2, "on_hand": 2, "reserved": 0, "is_active": True, "deleted_at": None}
    r = client.post("/cart/items", json={"product_id": 1, "qty": 3}, headers=h)
    assert r.status_code == 400
    detail = r.json().get("detail") or r.json()
    if isinstance(detail, dict):
        assert "فقط" in (detail.get("message_fa") or "")
        assert detail.get("available") == 2
    FakeClient.catalog[1]["stock"] = 10
    FakeClient.catalog[1]["on_hand"] = 10


def test_cart_reconcile_price_clamp_unavailable_and_ack():
    h = auth()
    # clean any leftover cart from previous tests
    client.delete("/cart/items/1", headers=h)
    FakeClient.catalog[1] = {"id": 1, "sku": "DEMO", "name_fa": "نمونه", "price_toman": 1000, "stock": 10, "on_hand": 10, "reserved": 0, "is_active": True, "deleted_at": None}
    r = client.post("/cart/items", json={"product_id": 1, "qty": 4}, headers=h)
    assert r.status_code == 200
    FakeClient.catalog[1]["price_toman"] = 1500
    FakeClient.catalog[1]["stock"] = 2
    r = client.get("/cart", headers=h)
    assert r.status_code == 200
    body = r.json()
    item = body["items"][0]
    assert item["qty"] == 2
    assert item["unit_price_toman"] == 1500
    assert item["old_price_toman"] == 1000
    codes = {n["code"] for n in item["notices"]}
    assert "price_changed" in codes and "stock_clamped" in codes
    assert body["has_changes"] is True
    assert any("قیمت" in (c.get("message_fa") or "") for c in body["changes_summary"])
    # header-style GET must not clear notices
    r2 = client.get("/cart", headers=h)
    assert r2.json()["has_changes"] is True
    r = client.post("/cart/ack", headers=h)
    assert r.status_code == 200
    assert r.json()["has_changes"] is False
    FakeClient.catalog[1]["stock"] = 0
    FakeClient.catalog[1]["is_active"] = True
    r = client.get("/cart", headers=h)
    body = r.json()
    assert body["checkout_blocked"] is True
    assert body["items"][0]["unavailable"] is True
    assert any(n["code"] == "unavailable" for n in body["items"][0]["notices"])
    r = checkout_with_saved_address(client, "/checkout", json={"shipping_address": "تهران"}, headers=h)
    assert r.status_code == 400
    # cleanup
    client.delete("/cart/items/1", headers=h)
    FakeClient.catalog[1] = {"id": 1, "sku": "DEMO", "name_fa": "نمونه", "price_toman": 1000, "stock": 10, "on_hand": 10, "reserved": 0, "is_active": True, "deleted_at": None}


def test_internal_routes_need_token_p1():
    for path in ("/internal/mark-paid/1", "/internal/adopt-legacy-inventory"):
        assert client.post(path).status_code == 403
        assert client.post(path, headers={"X-Internal-Token": "nope"}).status_code == 403
    assert client.get("/internal/fbt/1").status_code == 403
    assert client.get("/public/fbt/1").status_code == 200
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404


def test_new_order_alert_only_after_paid_and_no_customer_warranty():
    from app.models import AdminNotification
    h = auth()
    client.post("/cart/items", json={"product_id": 1, "qty": 1}, headers=h)
    r = checkout_with_saved_address(client, "/checkout", json={"shipping_address": "تهران", "warranty_note": "گارانتی جعلی ۱۰ ساله"}, headers=h)
    assert r.status_code == 200
    order = r.json()
    assert order["warranty_note"] == ""
    db = TestingSession()
    try:
        def alerts():
            return db.query(AdminNotification).filter(
                AdminNotification.kind == "new_order", AdminNotification.entity_id == order["id"]
            ).count()
        assert alerts() == 0
        assert client.post(f"/internal/mark-paid/{order['id']}", headers=INTERNAL_HEADERS).status_code == 200
        db.expire_all()
        assert alerts() == 1
        # idempotent: a second mark-paid does not ring again
        client.post(f"/internal/mark-paid/{order['id']}", headers=INTERNAL_HEADERS)
        db.expire_all()
        assert alerts() == 1
    finally:
        db.close()


def test_guest_cart_and_consult_rate_limits_p2(monkeypatch):
    from app import ratelimit
    monkeypatch.setenv("RL_GUEST_CART_IP", "2/3600")
    ip = {"X-Real-IP": "10.9.9.9"}
    ratelimit.reset("guest_cart", "ip", "10.9.9.9")
    a = client.post("/guest/cart", headers=ip)
    assert a.status_code == 200
    tok = a.json().get("guest_token") or a.json().get("token")
    # reusing an existing cart never counts
    for _ in range(3):
        assert client.post("/guest/cart", headers={**ip, "X-Guest-Token": tok}).status_code == 200
    assert client.post("/guest/cart", headers=ip).status_code == 200
    r = client.post("/guest/cart", headers=ip)
    assert r.status_code == 429 and r.json()["detail"]["code"] == "rate_limited"
    ratelimit.reset("guest_cart", "ip", "10.9.9.9")

    monkeypatch.setenv("RL_CONSULT_USER", "1/3600")
    ratelimit.reset("consult", "user", "7")
    body = {"contact_name": "مهدی", "phone": "۰۹۱۲۱۲۳۴۵۶۷", "project_type": "general",
            "details": {"topic": "qa", "city": "تهران"}}
    first = client.post("/consultations", json=body, headers={**auth(), **ip})
    second = client.post("/consultations", json=body, headers={**auth(), **ip})
    assert second.status_code == 429, (first.status_code, second.text)
    ratelimit.reset("consult", "user", "7")


def _admin_h():
    token = jwt.encode({"sub": "1", "role": "admin", "type": "access", "email": "qa-admin@example.test"}, "test-secret", algorithm="HS256")
    return {"Authorization": f"Bearer {token}"}


def test_commerce_defaults_off_total_unchanged():
    from app import commerce
    cfg = commerce.CommerceSettings()
    b = commerce.compute(cfg, 10000, 1000, "standard")
    assert b["total_toman"] == 9000 and b["shipping_toman"] == 0 and b["vat_toman"] == 0
    r = client.get("/checkout-config")
    assert r.status_code == 200
    assert r.json()["shipping"]["enabled"] is False and r.json()["vat"]["enabled"] is False


def test_commerce_settings_shipping_vat_official_invoice():
    A = _admin_h()
    # enabling shipping without an active method is refused
    r = client.put("/admin/commerce-settings", json={"shipping": {"enabled": True, "methods": []}}, headers=A)
    assert r.status_code == 422
    body = {
        "shipping": {"enabled": True, "methods": [
            {"code": "post", "label_fa": "پست", "fee_toman": 500, "free_over_toman": 100000},
            {"code": "courier", "label_fa": "پیک", "fee_toman": 800, "active": False},
        ]},
        "vat": {"enabled": True, "percent": 10, "apply_to_shipping": True},
        "official_invoice": {"enabled": True, "seller": {"company_name": "شرکت نمونه"}},
    }
    r = client.put("/admin/commerce-settings", json=body, headers=A)
    assert r.status_code == 200, r.text
    pub = client.get("/checkout-config").json()
    assert [m["code"] for m in pub["shipping"]["methods"]] == ["post"]
    assert pub["vat"]["percent"] == 10
    # customer cannot change settings
    assert client.put("/admin/commerce-settings", json=body, headers=auth()).status_code in (401, 403)
    h = auth()
    client.post("/cart/items", json={"product_id": 1, "qty": 2}, headers=h)
    # inactive method -> refused
    r = checkout_with_saved_address(client, "/checkout", json={"shipping_address": "تهران", "shipping_method": "courier"}, headers=h)
    assert r.status_code == 400
    # company invoice with a bad national id -> 422
    r = checkout_with_saved_address(client, "/checkout", json={"shipping_address": "تهران", "shipping_method": "post",
                                       "buyer": {"buyer_type": "company", "company_name": "خریدار", "national_id": "123"}}, headers=h)
    assert r.status_code == 422
    r = checkout_with_saved_address(client, "/checkout", json={"shipping_address": "تهران", "shipping_method": "post",
                                       "buyer": {"buyer_type": "company", "company_name": "خریدار", "national_id": "۱۲۳۴۵۶۷۸۹۰۱"}}, headers=h)
    assert r.status_code == 200, r.text
    o = r.json()
    # 2000 items + 500 shipping, VAT 10% on both = 250
    assert o["shipping_toman"] == 500 and o["vat_toman"] == 250 and o["total_toman"] == 2750
    assert o["buyer_type"] == "company"
    html = client.get(f"/admin/orders/{o['id']}/invoice.html", headers=A).text
    assert "شرکت نمونه" in html and "12345678901" in html and "2,750" in html
    # reset to defaults so other tests see the old behaviour
    assert client.put("/admin/commerce-settings", json={}, headers=A).status_code == 200


def test_admin_orders_paging_dates_export_bulk():
    A = _admin_h()
    h = auth()
    ids = []
    for _ in range(3):
        client.post("/cart/items", json={"product_id": 1, "qty": 1}, headers=h)
        ids.append(checkout_with_saved_address(client, "/checkout", json={"shipping_address": "تهران"}, headers=h).json()["id"])
    r = client.get("/admin/orders?limit=2", headers=A)
    assert r.status_code == 200 and len(r.json()) == 2
    assert int(r.headers["X-Total-Count"]) >= 3
    cur = r.headers.get("X-Next-Cursor")
    assert cur
    r2 = client.get(f"/admin/orders?limit=2&before_id={cur}", headers=A)
    assert all(o["id"] < int(cur) for o in r2.json())
    assert client.get("/admin/orders?date_from=2099-01-01", headers=A).json() == []
    assert client.get("/admin/orders?date_from=bad", headers=A).status_code == 422
    csv = client.get("/admin/orders/export.csv", headers=A)
    assert csv.status_code == 200 and csv.text.startswith("\ufeff") and "شماره سفارش" in csv.text
    assert client.get("/admin/orders/export.csv", headers=h).status_code in (401, 403)
    # bulk: pending -> rejected needs a reason; with a reason all succeed
    r = client.post("/admin/orders/bulk-status", json={"ids": ids[:2], "status": "rejected"}, headers=A)
    assert r.status_code == 200 and len(r.json()["failed"]) == 2
    r = client.post("/admin/orders/bulk-status", json={"ids": ids[:2] + [999999], "status": "rejected", "note": "QA"}, headers=A)
    out = r.json()
    assert sorted(out["ok"]) == sorted(ids[:2]) and out["failed"][0]["id"] == 999999
    audit = client.get("/admin/audit", headers=A).json()["items"]
    assert any(a["actor_email"] == "qa-admin@example.test" for a in audit)


def test_internal_admin_alert_dedupes_and_needs_internal_token():
    body = {"kind": "otp_delivery_failed", "title": "ارسال کد ناموفق", "body": "x", "entity_type": "notification"}
    assert client.post("/internal/admin-alert", json=body).status_code == 403
    first = client.post("/internal/admin-alert", json=body, headers=INTERNAL_HEADERS).json()
    assert first["ok"] and first.get("id")
    assert client.post("/internal/admin-alert", json=body, headers=INTERNAL_HEADERS).json().get("deduped") is True


def test_guest_cart_messages_are_persian():
    r = client.get("/guest/cart")
    assert r.status_code == 400 and "سبد مهمان" in r.json()["detail"]
    r = client.get("/guest/cart", headers={"X-Guest-Token": "no-such-token"})
    assert r.status_code == 404 and "پیدا نشد" in r.json()["detail"]


def test_marketplace_checkout_creates_vendor_sub_order():
    """Phase 0: every order is split into per-vendor sub-orders (platform vendor #1 today)."""
    h = auth()
    assert client.post("/cart/items", json={"product_id": 1, "qty": 3}, headers=h).status_code == 200
    r = checkout_with_saved_address(client, "/checkout", json={"shipping_address": "تهران"}, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["items"][0]["vendor_id"] == 1
    assert len(body["vendor_orders"]) == 1
    vo = body["vendor_orders"][0]
    assert vo["vendor_id"] == 1 and vo["fulfillment_mode"] == "platform_warehouse"
    assert vo["subtotal_toman"] == 3000
    assert body["items"][0]["vendor_order_id"] == vo["id"]


def test_super_admin_role_and_legacy_admin_alias():
    for role in ("super_admin", "admin"):
        tok = jwt.encode({"sub": "1", "role": role, "type": "access"}, "test-secret", algorithm="HS256")
        assert client.get("/admin/orders", headers={"Authorization": f"Bearer {tok}"}).status_code == 200
    tok = jwt.encode({"sub": "9", "role": "vendor", "type": "access"}, "test-secret", algorithm="HS256")
    assert client.get("/admin/orders", headers={"Authorization": f"Bearer {tok}"}).status_code == 403


def test_consult_types_env_selects_marketplace_types(monkeypatch):
    from app.guest.consult_types import public_types, validate_details
    monkeypatch.setenv("CONSULT_TYPES", "vendor_lead,wholesale,bogus")
    assert [t["key"] for t in public_types()] == ["vendor_lead", "wholesale", "general"]
    clean, errs = validate_details("vendor_lead", {"business_name": "فروشگاه نمونه", "business_kind": "retail",
                                                   "license": "yes", "categories_note": "تنباکو", "city": "تهران"})
    assert not errs and clean["business_kind"] == "retail"
