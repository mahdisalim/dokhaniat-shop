"""Orders hands customer/staff notices to the notifications service."""
import os

import pytest
from test_orders import client, auth, _admin, checkout_with_saved_address
from conftest import INTERNAL_HEADERS
from app import notif_client


@pytest.fixture
def sent():
    log = []
    notif_client.recorders.append(log.append)
    yield log
    notif_client.recorders.remove(log.append)


def events(log):
    return [p["event"] for p in log]


def test_order_paid_and_status_change(sent):
    ah = _admin()
    client.put("/admin/shop-settings", json={"sales_phones": ["09120000001"]}, headers=ah)
    h = auth()
    assert client.post("/cart/items", json={"product_id": 1, "qty": 1}, headers=h).status_code == 200
    oid = checkout_with_saved_address(client, "/checkout", json={"shipping_address": "تهران"}, headers=h).json()["id"]
    assert events(sent) == []  # nothing before payment (#13)
    client.post(f"/internal/mark-paid/{oid}", headers=INTERNAL_HEADERS)
    staff = [p for p in sent if p["event"] == "staff_new_order"][0]
    assert staff["staff"] is True and staff["extra_staff_phones"] == ["09120000001"]
    assert staff["data"]["order_id"] == oid and staff["data"]["admin_url"].endswith(f"/orders/{oid}")
    cust = [p for p in sent if p["event"] == "order_placed"][0]
    assert cust["user_id"] == 7 and cust["idempotency_key"] == f"order:{oid}:placed"
    sent.clear()
    assert client.patch(f"/admin/orders/{oid}", json={"status": "accepted"}, headers=ah).status_code == 200
    assert client.patch(f"/admin/orders/{oid}/status", json={"status": "preparing"}, headers=ah).status_code == 200
    st = [p for p in sent if p["event"] == "order_status"]
    assert [p["data"]["status"] for p in st] == ["accepted", "preparing"]
    assert st[0]["data"]["status_fa"] and st[0]["user_id"] == 7
    assert len({p["idempotency_key"] for p in st}) == 2
    sent.clear()
    # no-op patch (same status) sends nothing
    client.patch(f"/admin/orders/{oid}", json={"status": "preparing"}, headers=ah)
    assert "order_status" not in events(sent)
    client.put("/admin/shop-settings", json={"sales_phones": []}, headers=ah)


def test_consultation_notifies_staff_and_customer(sent):
    h = auth()
    r = client.post("/consultations", json={
        "contact_name": "مریم", "phone": "09121234567", "email": "maryam@example.com",
        "project_type": "general", "details": {"topic": "روشنایی", "city": "تهران"}, "note_fa": "عصرها تماس بگیرید",
    }, headers=h)
    assert r.status_code == 200, r.text
    cid = r.json()["id"]
    staff = [p for p in sent if p["event"] == "staff_new_consult"][0]
    d = staff["data"]
    assert d["consult_id"] == cid and d["contact_name"] == "مریم" and d["phone"] == "+989121234567"
    assert "تهران" in d["details"] and d["note"] == "عصرها تماس بگیرید"
    cust = [p for p in sent if p["event"] == "consult_received"][0]
    assert {"channel": "email", "address": "maryam@example.com"} in cust["to"]
    notes = client.get("/admin/notifications", headers=_admin()).json()["items"]
    assert any(n["entity_type"] == "consultation" and str(n["entity_id"]) == str(cid) for n in notes)


def test_ticket_created_and_admin_reply(sent):
    os.environ["ORDERS_MEDIA_ROOT"] = "/tmp/marketplace-ticket-media"
    h = auth()
    r = client.post("/tickets", data={"subject": "سؤال", "category": "technical", "message": "متن تیکت آزمایشی"}, headers=h)
    tid = r.json()["id"]
    assert {"staff_new_ticket", "ticket_created"} <= set(events(sent))
    st = [p for p in sent if p["event"] == "staff_new_ticket"][0]
    assert st["data"]["excerpt"] == "متن تیکت آزمایشی" and st["data"]["category_fa"] == "فنی و نصب"
    sent.clear()
    client.post(f"/admin/tickets/{tid}/replies", data={"message": "پاسخ پشتیبانی", "status": "answered"}, headers=_admin())
    rep = [p for p in sent if p["event"] == "ticket_replied"][0]
    assert rep["user_id"] == 7 and rep["data"]["reply_excerpt"] == "پاسخ پشتیبانی"
    sent.clear()
    client.post(f"/tickets/{tid}/replies", data={"message": "ممنون"}, headers=h)
    assert events(sent) == ["staff_alert"]


def test_admin_proxy_requires_admin_and_reports_down(monkeypatch):
    monkeypatch.delenv("NOTIFICATIONS_SERVICE_URL", raising=False)
    assert client.get("/admin/notify/status").status_code == 401
    assert client.get("/admin/notify/status", headers=auth()).status_code == 403
    r = client.get("/admin/notify/status", headers=_admin())
    assert r.status_code == 503


def test_admin_proxy_forwards_with_internal_token(monkeypatch):
    calls = []

    class R:
        status_code = 200

        def json(self):
            return {"id": 5, "channel": "email", "address": "a@b.co", "events": ["*"]}

    def fake_request(method, url, json=None, params=None, headers=None, timeout=None):
        calls.append((method, url, json, headers))
        return R()

    monkeypatch.setenv("NOTIFICATIONS_SERVICE_URL", "http://notifications:8000")
    monkeypatch.setattr(notif_client.httpx, "request", fake_request)
    r = client.post("/admin/notify/recipients", json={"channel": "email", "address": "a@b.co"}, headers=_admin())
    assert r.status_code == 200 and r.json()["id"] == 5
    assert calls[0][1] == "http://notifications:8000/internal/admin/recipients"
    assert calls[0][3] == INTERNAL_HEADERS
