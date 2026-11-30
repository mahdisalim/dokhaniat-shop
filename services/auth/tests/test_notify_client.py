"""OTP delivery goes through the notifications service, with a devlog fallback."""
from test_auth import client, TestingSession  # noqa: F401 - shared app/DB setup
from conftest import INTERNAL_HEADERS
import httpx

from app import notify_client
from app.models import User
from app.otp import now_utc


class _R:
    def __init__(self, code):
        self.status_code = code


def test_signup_code_goes_through_notifications(monkeypatch, capsys):
    calls = []

    def fake_post(url, json=None, headers=None, timeout=None):
        calls.append((url, json, headers))
        return _R(200)

    monkeypatch.setenv("NOTIFICATIONS_SERVICE_URL", "http://notifications:8000")
    monkeypatch.setattr(notify_client.httpx, "post", fake_post)
    r = client.post("/_test/legacy-register", json={"email": "notif-qa@example.com", "password": "password123", "full_name": "تست"})
    assert r.status_code in (200, 201), r.text
    assert len(calls) == 1
    url, body, headers = calls[0]
    assert url == "http://notifications:8000/internal/send"
    assert body["event"] == "otp_signup" and body["to"] == [{"channel": "email", "address": "notif-qa@example.com"}]
    assert body["sensitive"] is True and body["priority"] == 1 and body["idempotency_key"].startswith("otp:")
    assert len(body["data"]["code"]) == 6
    assert headers == INTERNAL_HEADERS
    assert "[MAIL:DevLog]" not in capsys.readouterr().out  # not sent twice


def test_falls_back_to_devlog_when_notifications_down(monkeypatch, capsys):
    def boom(*a, **k):
        raise httpx.ConnectError("down")

    monkeypatch.setenv("NOTIFICATIONS_SERVICE_URL", "http://notifications:8000")
    monkeypatch.setattr(notify_client.httpx, "post", boom)
    r = client.post("/_test/legacy-register", json={"email": "notif-qa2@example.com", "password": "password123", "full_name": "تست"})
    assert r.status_code in (200, 201), r.text
    assert "[MAIL:DevLog] to=notif-qa2@example.com" in capsys.readouterr().out


def test_internal_user_contact():
    db = TestingSession()
    u = User(email="contact-qa@example.com", phone="+989121231234", full_name="رضا",
             email_verified_at=now_utc(), role="customer", is_active=True)
    db.add(u)
    db.commit()
    uid = u.id
    db.close()
    assert client.get(f"/internal/users/{uid}/contact").status_code == 403
    r = client.get(f"/internal/users/{uid}/contact", headers=INTERNAL_HEADERS)
    assert r.status_code == 200
    d = r.json()
    assert d["email"] == "contact-qa@example.com" and d["email_verified"] is True
    assert d["phone_verified"] is False and "password_hash" not in d
    assert client.get("/internal/users/999999/contact", headers=INTERNAL_HEADERS).status_code == 404
