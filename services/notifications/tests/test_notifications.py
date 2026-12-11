import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from conftest import INTERNAL_HEADERS
import app.db as dbmod
from app.db import Base, get_db
from app import contacts, main as main_mod, outbox, providers
from app.main import app
from app.models import Message
from app.providers.base import DeliveryError, Result

engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base.metadata.create_all(bind=engine)
main_mod.SessionLocal = TestingSession


def override_db():
    db = TestingSession()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_db
client = TestClient(app)
H = INTERNAL_HEADERS


@pytest.fixture(autouse=True)
def clean():
    db = TestingSession()
    for t in reversed(Base.metadata.sorted_tables):
        db.execute(t.delete())
    db.commit()
    db.close()
    yield


def test_internal_only():
    assert client.get("/health").status_code == 200
    assert client.post("/internal/send", json={"event": "test"}).status_code == 403
    assert client.get("/internal/admin/templates", headers={"X-Internal-Token": "nope"}).status_code == 403


def test_otp_email_devlog_delivered_and_redacted(monkeypatch, capsys):
    monkeypatch.setenv("MAIL_PROVIDER", "devlog")
    r = client.post("/internal/send", headers=H, json={
        "event": "otp_signup", "to": [{"channel": "email", "address": "QA@Isense.ir"}],
        "data": {"code": "654321", "ttl_min": 5}, "idempotency_key": "otp:1", "priority": 1,
        "expires_in_sec": 300, "sensitive": True,
    })
    assert r.status_code == 200, r.text
    mid = r.json()["messages"][0]["id"]
    out = capsys.readouterr().out
    assert "[MAIL:DevLog] to=qa@isense.ir" in out and "••••••" in out
    assert "654321" not in out
    d = client.get(f"/internal/admin/messages/{mid}", headers=H).json()
    assert d["status"] == "sent" and d["provider"] == "devlog" and d["attempts"] == 1
    assert d["data"]["code"] != "654321"
    db = TestingSession()
    assert "654321" not in db.get(Message, mid).data_json
    db.close()
    # same idempotency key -> no second message
    r2 = client.post("/internal/send", headers=H, json={
        "event": "otp_signup", "to": [{"channel": "email", "address": "qa@isense.ir"}],
        "data": {"code": "654321"}, "idempotency_key": "otp:1", "priority": 1, "sensitive": True,
    })
    assert r2.json()["deduplicated"] == 1 and r2.json()["messages"] == []


def test_sensitive_enqueue_skips_when_provider_is_off_and_redacts(monkeypatch):
    monkeypatch.setenv("MAIL_PROVIDER", "auto")
    for key in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "MAIL_FROM"):
        monkeypatch.delenv(key, raising=False)
    payload = {
        "event": "otp_signup",
        "to": [{"channel": "email", "address": "qa@isense.ir"}],
        "data": {"code": "638417", "ttl_min": 5},
        "sensitive": True,
    }
    response = client.post("/internal/send", headers=H, json=payload)
    assert response.status_code == 200
    queued = response.json()["messages"]
    assert len(queued) == 1 and queued[0]["status"] == "skipped"
    message = client.get(f"/internal/admin/messages/{queued[0]['id']}", headers=H).json()
    assert message["last_error"] == "provider off"
    assert message["data"]["code"] == outbox.REDACTED

    # The provider-off shortcut applies only to sensitive messages.
    ordinary = client.post("/internal/send", headers=H, json={
        "event": "order_placed", "to": [{"channel": "email", "address": "qa@isense.ir"}],
        "data": {"order_id": 17, "tracking_code": "IS-000017"},
    })
    assert ordinary.status_code == 200
    assert ordinary.json()["messages"][0]["status"] == "queued"


@pytest.mark.parametrize(("event", "code", "template_body"), [
    ("vendor_email_verify", "638417", "کد تأیید ایمیل: {code}"),
    ("club_reward_code", "GIFT-AB12CD", "کد جایزه: {code}"),
])
def test_devlog_masks_sensitive_codes_for_non_otp_events(monkeypatch, capsys, event, code, template_body):
    monkeypatch.setenv("MAIL_PROVIDER", "devlog")
    configured = client.put(f"/internal/admin/templates/{event}/email", headers=H, json={
        "enabled": True, "subject": "کد تأیید", "body_text": template_body, "body_html": "",
    })
    assert configured.status_code == 200, configured.text
    payload = {
        "event": event,
        "to": [{"channel": "email", "address": "qa@isense.ir"}],
        "data": {"code": code, "ttl_min": 5, "reward_title": "جایزه"},
        "priority": 1,
        "sensitive": True,
    }
    response = client.post("/internal/send", headers=H, json=payload)
    assert response.status_code == 200, response.text
    output = capsys.readouterr().out
    assert code not in output
    assert "••••••" in output


def test_customer_wallet_topup_notice_is_registered_and_idempotent():
    payload = {
        "event": "wallet_topup", "user_id": 73,
        "data": {"amount": "۲٬۵۰۰", "wallet_url": "https://shop.example/account/wallet"},
        "idempotency_key": "wallet-topup:payment-901",
    }
    first = client.post("/internal/send", headers=H, json=payload)
    assert first.status_code == 200, first.text
    assert {item["channel"] for item in first.json()["messages"]} == {"email", "sms"}
    repeated = client.post("/internal/send", headers=H, json=payload)
    assert repeated.status_code == 200
    assert repeated.json()["deduplicated"] == 2
    assert repeated.json()["messages"] == []


def test_retry_backoff_then_dead(monkeypatch):
    class Boom(providers.Provider):
        name = "boom"

        def send(self, msg):
            raise DeliveryError("smtp down")

    monkeypatch.setattr(outbox.providers, "provider_for", lambda ch: Boom())
    r = client.post("/internal/send", headers=H, json={
        "event": "test", "to": [{"channel": "email", "address": "a@b.co"}], "data": {"message": "x"}})
    mid = r.json()["messages"][0]["id"]
    db = TestingSession()
    m = outbox.process_one(db, mid)
    assert m.status == "failed" and m.attempts == 1 and "smtp down" in m.last_error
    assert outbox.as_utc(m.next_attempt_at) > outbox.now()
    # not due yet
    assert mid not in outbox.due_ids(db)
    for _ in range(10):
        m.next_attempt_at = outbox.now()
        db.commit()
        outbox.process_one(db, mid)
        db.refresh(m)
        if m.status == "dead":
            break
    assert m.status == "dead" and m.attempts == m.max_attempts
    detail = client.get(f"/internal/admin/messages/{mid}", headers=H).json()
    assert len(detail["attempts_log"]) == m.max_attempts
    db.close()
    # admin retry re-queues
    monkeypatch.setattr(outbox.providers, "provider_for", lambda ch: providers.DevLogProvider())
    rr = client.post(f"/internal/admin/messages/{mid}/retry", headers=H)
    assert rr.status_code == 200
    assert client.get(f"/internal/admin/messages/{mid}", headers=H).json()["status"] == "sent"


def test_user_resolution_and_staff_fanout(monkeypatch):
    monkeypatch.setenv("MAIL_PROVIDER", "devlog")
    monkeypatch.setattr(contacts, "user_contact", lambda uid: {"email": "c@x.io", "phone": "", "full_name": "علی", "is_active": True})
    client.post("/internal/admin/recipients", headers=H, json={"channel": "email", "address": "Sales@Isense.ir", "events": ["staff_new_order"]})
    client.post("/internal/admin/recipients", headers=H, json={"channel": "email", "address": "tickets@isense.ir", "events": ["staff_new_ticket"]})
    r = client.post("/internal/send", headers=H, json={"event": "order_placed", "user_id": 7,
                    "data": {"order_id": 12, "total": "100", "tracking_code": "IS-000012"}, "idempotency_key": "order:12:placed"})
    ids = {m["channel"]: m["id"] for m in r.json()["messages"]}
    assert set(ids) == {"email", "sms"}
    db = TestingSession()
    e = outbox.process_one(db, ids["email"])
    assert e.status == "sent" and e.resolved_to == "c@x.io" and "#12" in e.subject
    s = outbox.process_one(db, ids["sms"])
    assert s.status == "skipped"  # no verified phone
    db.close()
    r = client.post("/internal/send", headers=H, json={"event": "staff_new_order", "staff": True,
                    "extra_staff_phones": ["09121112233", "bad"], "data": {"order_id": 12}})
    rec = sorted((m["channel"], m["recipient"]) for m in r.json()["messages"])
    assert rec == [("email", "sales@isense.ir"), ("sms", "+989121112233")]


def test_templates_edit_disable_reset_and_html_escape(monkeypatch):
    items = client.get("/internal/admin/templates", headers=H).json()["items"]
    assert any(t["event"] == "staff_new_consult" and t["channel"] == "email" for t in items)
    r = client.put("/internal/admin/templates/consult_received/email", headers=H, json={
        "enabled": True, "subject": "مشاوره {consult_id}", "body_text": "سلام {contact_name}", "body_html": "<p>{contact_name}</p>"})
    assert r.status_code == 200 and r.json()["customized"]
    db = TestingSession()
    from app import templates
    out = templates.render(db, "consult_received", "email", {"consult_id": 5, "contact_name": "<script>x</script>"})
    assert out["subject"] == "مشاوره 5" and "<script>" not in out["html"] and "&lt;script&gt;" in out["html"]
    assert 'dir="rtl"' in out["html"]
    db.close()
    client.put("/internal/admin/templates/consult_received/sms", headers=H, json={"enabled": False, "body_text": "x"})
    r = client.post("/internal/send", headers=H, json={"event": "consult_received", "to": [
        {"channel": "sms", "address": "09120000000"}, {"channel": "email", "address": "a@b.co"}], "data": {"consult_id": 5}})
    st = {m["channel"]: m["status"] for m in r.json()["messages"]}
    assert st == {"sms": "skipped", "email": "queued"}
    assert client.delete("/internal/admin/templates/consult_received/email", headers=H).json()["customized"] is False


def test_admin_test_send_and_status(monkeypatch):
    monkeypatch.setenv("MAIL_PROVIDER", "devlog")
    monkeypatch.setenv("SMS_PROVIDER", "devlog")
    r = client.post("/internal/admin/test", headers=H, json={"channel": "sms", "address": "09120000000", "message": "hi"})
    assert r.status_code == 200 and r.json()["status"] == "sent" and r.json()["audience"] == "test"
    st = client.get("/internal/admin/status", headers=H).json()
    assert st["providers"]["email"]["active"] == "devlog" and st["providers"]["sms"]["active"] == "devlog"
    assert "password" not in json.dumps(st).replace("smtp_password_set", "")
    assert client.post("/internal/admin/test", headers=H, json={"channel": "email", "address": "nope"}).status_code == 422


def test_provider_auto_selection(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.gmail.com")
    assert providers.mail_provider().name == "off"  # no credentials; never fake a send
    monkeypatch.setenv("SMTP_USER", "u@gmail.com")
    monkeypatch.setenv("SMTP_PASSWORD", "x")
    assert providers.mail_provider().name == "smtp"
    monkeypatch.setenv("MAIL_PROVIDER", "devlog")
    assert providers.mail_provider().name == "devlog"
    monkeypatch.delenv("SMS_PROVIDER", raising=False)
    monkeypatch.delenv("KAVENEGAR_API_KEY", raising=False)
    assert providers.sms_provider().name == "off"
    monkeypatch.setenv("SMS_PROVIDER", "devlog")
    assert providers.sms_provider().name == "devlog"
    monkeypatch.setenv("SMS_PROVIDER", "auto")
    monkeypatch.setenv("KAVENEGAR_API_KEY", "k")
    assert providers.sms_provider().name == "kavenegar"


def test_kavenegar_lookup_and_send(monkeypatch):
    from app.providers.kavenegar import KavenegarProvider
    from app.providers.base import OutMessage
    calls = []

    class R:
        status_code = 200

        def json(self):
            return {"return": {"status": 200, "message": "تایید شد"}, "entries": [{"messageid": 99}]}

    class C:
        def post(self, url, data=None, timeout=None):
            calls.append((url.split("/", 5)[-1], data))
            return R()

    monkeypatch.setenv("KAVENEGAR_API_KEY", "secretkey")
    monkeypatch.setenv("KAVENEGAR_OTP_TEMPLATE", "isense-otp")
    p = KavenegarProvider(client=C())
    res = p.send(OutMessage(channel="sms", to="+989121234567", text="کد: 1", otp_code="111222"))
    assert res.ref == "99"
    assert calls[0][1]["token"].isascii() and calls[0][1]["token"].isdigit()
    assert calls[0][0].endswith("verify/lookup.json") and calls[0][1] == {"receptor": "09121234567", "token": "111222", "template": "isense-otp"}
    p.send(OutMessage(channel="sms", to="+989121234567", text="سلام"))
    assert calls[1][0].endswith("sms/send.json") and calls[1][1]["message"] == "سلام"


def test_expired_otp_not_sent(monkeypatch):
    # This case exercises worker expiry, so keep the channel active; provider-off
    # sensitive messages are now skipped immediately during enqueue.
    monkeypatch.setenv("SMS_PROVIDER", "devlog")
    db = TestingSession()
    msgs, _ = outbox.enqueue(db, event="otp_login", to=[("sms", "09120000000")], data={"code": "1"},
                             expires_in_sec=30, sensitive=True)
    m = msgs[0]
    m.expires_at = outbox.now().replace(year=2000)
    db.commit()
    m = outbox.process_one(db, m.id)
    assert m.status == "expired" and "\"1\"" not in m.data_json
    db.close()


# --- SMS dormant -> live with a mocked Kavenegar ------------------------------------

class _KavC:
    def __init__(self):
        self.calls = []

    def post(self, url, data=None, timeout=None):
        self.calls.append((url.rsplit("/", 2)[-2] + "/" + url.rsplit("/", 1)[-1], dict(data or {})))

        class R:
            status_code = 200

            def json(self_inner):
                return {"return": {"status": 200}, "entries": [{"messageid": len(self.calls)}]}
        return R()


def test_kavenegar_per_event_templates(monkeypatch):
    from app.providers.kavenegar import KavenegarProvider
    from app.providers.base import OutMessage
    c = _KavC()
    monkeypatch.setenv("KAVENEGAR_API_KEY", "k")
    monkeypatch.setenv("KAVENEGAR_OTP_TEMPLATE", "otp-default")
    monkeypatch.setenv("KAVENEGAR_RESET_TEMPLATE", "otp-reset")
    monkeypatch.setenv("KAVENEGAR_SEND_TTL_TOKEN", "1")
    p = KavenegarProvider(client=c)
    p.send(OutMessage(channel="sms", to="+989121234567", text="x", event="otp_reset", otp_code="123456", meta={"ttl_min": 5}))
    p.send(OutMessage(channel="sms", to="+989121234567", text="x", event="otp_signup", otp_code="654321"))
    assert c.calls[0] == ("verify/lookup.json", {"receptor": "09121234567", "token": "123456", "template": "otp-reset", "token2": "5"})
    assert c.calls[1][1]["template"] == "otp-default" and c.calls[1][1]["token"] == "654321"


@pytest.mark.parametrize("status", [402, 413, 416, 431, 432])
def test_kavenegar_configuration_errors_are_permanent(monkeypatch, status):
    from app.providers.kavenegar import KavenegarProvider

    class BadResponse:
        status_code = 200

        def json(self):
            return {"return": {"status": status, "message": "permanent provider error"}}

    class Client:
        def post(self, url, data=None, timeout=None):
            return BadResponse()

    monkeypatch.setenv("KAVENEGAR_API_KEY", "test-key")
    with pytest.raises(DeliveryError) as exc:
        KavenegarProvider(client=Client())._post("verify/lookup.json", {"receptor": "09120000000"})
    assert exc.value.permanent is True


def test_kavenegar_rate_limit_remains_retryable(monkeypatch):
    from app.providers.kavenegar import KavenegarProvider

    class RateLimited:
        status_code = 200

        def json(self):
            return {"return": {"status": 429, "message": "rate limit"}}

    class Client:
        def post(self, url, data=None, timeout=None):
            return RateLimited()

    monkeypatch.setenv("KAVENEGAR_API_KEY", "test-key")
    with pytest.raises(DeliveryError) as exc:
        KavenegarProvider(client=Client())._post("verify/lookup.json", {"receptor": "09120000000"})
    assert exc.value.permanent is False


def test_sms_goes_live_with_key_otp_and_staff(monkeypatch):
    """Without a key SMS is off; with KAVENEGAR_API_KEY the same outbox rows go to Kavenegar."""
    from app.providers import kavenegar as kv
    c = _KavC()
    orig = kv.KavenegarProvider.__init__
    monkeypatch.setattr(kv.KavenegarProvider, "__init__", lambda self, client=None: orig(self, client=c))
    monkeypatch.delenv("KAVENEGAR_API_KEY", raising=False)
    monkeypatch.setenv("SMS_PROVIDER", "auto")
    assert providers.sms_provider().name == "off"
    monkeypatch.setenv("KAVENEGAR_API_KEY", "k")
    monkeypatch.setenv("KAVENEGAR_OTP_TEMPLATE", "otp-default")
    monkeypatch.delenv("KAVENEGAR_SEND_TTL_TOKEN", raising=False)
    db = TestingSession()
    msgs, _ = outbox.enqueue(db, event="otp_signup", to=[("sms", "09121234567")], data={"code": "246810", "ttl_min": 5}, sensitive=True)
    m = outbox.process_one(db, msgs[0].id)
    assert m.status == "sent" and m.provider == "kavenegar"
    assert c.calls[-1] == ("verify/lookup.json", {"receptor": "09121234567", "token": "246810", "template": "otp-default"})
    db.close()
    client.post("/internal/admin/recipients", headers=H, json={"channel": "sms", "address": "09125550000", "events": ["*"]})
    r = client.post("/internal/send", headers=H, json={"event": "staff_new_consult", "staff": True, "data": {"consult_id": 9}})
    sms = [x for x in r.json()["messages"] if x["channel"] == "sms"]
    db = TestingSession()
    m = outbox.process_one(db, sms[0]["id"])
    assert m.status == "sent" and m.provider == "kavenegar"
    assert c.calls[-1][0] == "sms/send.json" and c.calls[-1][1]["receptor"] == "09125550000" and c.calls[-1][1]["message"]
    db.close()


def test_otp_permanent_failure_raises_admin_alert(monkeypatch):
    calls = []
    import httpx
    # Exercise worker expiry/alerting rather than the provider-off fast path.
    monkeypatch.setenv("MAIL_PROVIDER", "devlog")
    monkeypatch.setenv("ORDERS_SERVICE_URL", "http://orders:8000")
    monkeypatch.setattr(httpx, "post", lambda url, **kw: calls.append((url, kw.get("json"))))
    db = TestingSession()
    msgs, _ = outbox.enqueue(db, event="otp_signup", to=[("email", "someone@gmail.com")], data={"code": "123456"},
                             expires_in_sec=300, sensitive=True)
    m = msgs[0]
    m.attempts = 2
    m.last_error = "SMTP error: SMTPServerDisconnected"
    m.expires_at = outbox.now().replace(year=2000)
    db.commit()
    m = outbox.process_one(db, m.id)
    assert m.status == "expired" and "123456" not in m.data_json
    assert len(calls) == 1 and calls[0][0].endswith("/internal/admin-alert")
    body = calls[0][1]
    assert body["kind"] == "otp_delivery_failed" and "so***@gmail.com" in body["body"] and "123456" not in json.dumps(body)
    # non-OTP events never alert
    msgs, _ = outbox.enqueue(db, event="order_placed", to=[("email", "x@gmail.com")], data={}, expires_in_sec=30)
    msgs[0].expires_at = outbox.now().replace(year=2000); db.commit()
    outbox.process_one(db, msgs[0].id)
    assert len(calls) == 1
    db.close()
