import os
from test_orders import client, auth, TestingSession
import jwt


def admin_auth():
    token = jwt.encode({"sub": "1", "role": "admin", "type": "access"}, "test-secret", algorithm="HS256")
    return {"Authorization": f"Bearer {token}"}


def test_customer_creates_ticket_admin_replies_customer_sees():
    os.environ["ORDERS_MEDIA_ROOT"] = "/tmp/marketplace-ticket-media"
    h = auth()
    r = client.get("/tickets/categories", headers=h)
    assert r.status_code == 200
    assert any(c["id"] == "order" for c in r.json())
    r = client.post(
        "/tickets",
        data={"subject": "سؤال درباره کلید", "category": "technical", "message": "نصب کلید فرمان چطور است؟"},
        headers=h,
    )
    assert r.status_code == 200, r.text
    tid = r.json()["id"]
    assert r.json()["status"] == "open"
    assert r.json()["messages"][0]["body"].startswith("نصب کلید")

    # admin inbox + reply
    ah = admin_auth()
    inbox = client.get("/admin/tickets", headers=ah)
    assert inbox.status_code == 200, inbox.text
    assert any(it["id"] == tid for it in inbox.json()["items"])
    # notification created
    notes = client.get("/admin/notifications", headers=ah)
    assert notes.status_code == 200
    assert any(n.get("entity_type") == "ticket" and str(n.get("entity_id")) == str(tid) for n in notes.json()["items"])

    r = client.post(
        f"/admin/tickets/{tid}/replies",
        data={"message": "با راهنمای نصب پیش می‌رویم.", "status": "answered"},
        headers=ah,
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "answered"

    mine = client.get(f"/tickets/{tid}", headers=h)
    assert mine.status_code == 200
    roles = [m["author_role"] for m in mine.json()["messages"]]
    assert roles == ["customer", "admin"]
    assert mine.json()["status"] == "answered"


def test_ticket_rate_limit(monkeypatch):
    from app import ratelimit
    monkeypatch.setenv("RL_TICKET_USER", "2/3600")
    monkeypatch.setenv("RL_TICKET_IP", "100000/60")
    ratelimit._memory.clear()
    h = auth()
    # TestClient host is typically "testclient"
    for i in range(2):
        r = client.post("/tickets", data={"subject": f"t{i}", "category": "other", "message": "متن کافی برای تیکت"}, headers=h)
        assert r.status_code == 200, r.text
    r = client.post("/tickets", data={"subject": "t2", "category": "other", "message": "متن کافی برای تیکت"}, headers=h)
    assert r.status_code == 429, r.text
    assert r.json()["detail"]["code"] == "rate_limited"
    ratelimit.reset("ticket", "user", "7")
    ratelimit.reset("ticket", "ip", "testclient")
    ratelimit.reset("ticket", "ip", "unknown")
    monkeypatch.setenv("RL_TICKET_USER", "100000/60")
