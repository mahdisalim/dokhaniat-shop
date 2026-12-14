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
def allow_reserved_test_email_domain(monkeypatch):
    original = outbox.is_public_email
    monkeypatch.setattr(
        outbox,
        "is_public_email",
        lambda address: original(address) or (address or "").lower().endswith("@marketplace.test"),
    )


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
        "event": "otp_signup", "to": [{"channel": "email", "address": "QA@marketplace.test"}],
        "data": {"code": "654321", "ttl_min": 5}, "idempotency_key": "otp:1", "priority": 1,
        "expires_in_sec": 300, "sensitive": True,
    })
    assert r.status_code == 200, r.text
    mid = r.json()["messages"][0]["id"]
    out = capsys.readouterr().out
    assert "[MAIL:DevLog] to=qa@marketplace.test" in out and "••••••" in out
    assert "654321" not in out
    d = client.get(f"/internal/admin/messages/{mid}", headers=H).json()
    assert d["status"] == "sent" and d["provider"] == "devlog" and d["attempts"] == 1
    assert d["data"]["code"] != "654321"
    db = TestingSession()
    assert "654321" not in db.get(Message, mid).data_json
    db.close()
    # same idempotency key -> no second message
    r2 = client.post("/internal/send", headers=H, json={
        "event": "otp_signup", "to": [{"channel": "email", "address": "qa@marketplace.test"}],
        "data": {"code": "654321"}, "idempotency_key": "otp:1", "priority": 1, "sensitive": True,
    })
    assert r2.json()["deduplicated"] == 1 and r2.json()["messages"] == []


def test_sensitive_enqueue_skips_when_provider_is_off_and_redacts(monkeypatch):
    monkeypatch.setenv("MAIL_PROVIDER", "auto")
    for key in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "MAIL_FROM"):
        monkeypatch.delenv(key, raising=False)
    payload = {
        "event": "otp_signup",
        "to": [{"channel": "email", "address": "qa@marketplace.test"}],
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
        "event": "order_placed", "to": [{"channel": "email", "address": "qa@marketplace.test"}],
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
        "to": [{"channel": "email", "address": "qa@marketplace.test"}],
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
    sms = next(item for item in first.json()["messages"] if item["channel"] == "sms")
    assert sms["status"] == "skipped"
    detail = client.get(f"/internal/admin/messages/{sms['id']}", headers=H).json()
    assert detail["last_error"] == "non-otp sms disabled"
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
    monkeypatch.setattr(contacts, "user_contact", lambda uid, realm="customer": {"email": "c@x.io", "phone": "", "full_name": "علی", "is_active": True})
    client.post("/internal/admin/recipients", headers=H, json={"channel": "email", "address": "Sales@marketplace.test", "events": ["staff_new_order"]})
    client.post("/internal/admin/recipients", headers=H, json={"channel": "email", "address": "tickets@marketplace.test", "events": ["staff_new_ticket"]})
    r = client.post("/internal/send", headers=H, json={"event": "order_placed", "user_id": 7,
                    "data": {"order_id": 12, "total": "100", "tracking_code": "IS-000012"}, "idempotency_key": "order:12:placed"})
    ids = {m["channel"]: m["id"] for m in r.json()["messages"]}
    assert set(ids) == {"email", "sms"}
    db = TestingSession()
    e = outbox.process_one(db, ids["email"])
    assert e.status == "sent" and e.resolved_to == "c@x.io" and "#12" in e.subject
    s = db.get(Message, ids["sms"])
    assert s.status == "skipped" and s.last_error == "non-otp sms disabled"
    db.close()
    r = client.post("/internal/send", headers=H, json={"event": "staff_new_order", "staff": True,
                    "extra_staff_phones": ["09121112233", "bad"], "data": {"order_id": 12}})
    rec = sorted((m["channel"], m["recipient"]) for m in r.json()["messages"])
    assert rec == [("email", "sales@marketplace.test"), ("sms", "+989121112233")]


def test_creator_security_notice_resolves_the_creator_identity_realm(monkeypatch):
    monkeypatch.setenv("MAIL_PROVIDER", "devlog")
    calls = []

    def contact(user_id, realm="customer"):
        calls.append((user_id, realm))
        return {"email": "creator@marketplace.test", "phone": "", "full_name": "Creator", "is_active": True}

    monkeypatch.setattr(contacts, "user_contact", contact)
    response = client.post("/internal/send", headers=H, json={
        "event": "account_security", "user_id": 1, "user_realm": "creator", "channels": ["email"],
        "data": {"action_fa": "تغییر رمز", "time_hm": "12:30"},
        "idempotency_key": "account-security:creator:1:test",
    })
    assert response.status_code == 200, response.text
    message_id = response.json()["messages"][0]["id"]
    db = TestingSession()
    try:
        message = outbox.process_one(db, message_id)
        assert message.user_realm == "creator"
        assert message.resolved_to == "creator@marketplace.test"
        assert calls == [(1, "creator")]
    finally:
        db.close()


def test_templates_edit_disable_reset_and_html_escape(monkeypatch):
    items = client.get("/internal/admin/templates", headers=H).json()["items"]
    assert any(t["event"] == "staff_new_consult" and t["channel"] == "email" for t in items)
    assert any(t["event"] == "account_security" and t["channel"] == "email" for t in items)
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


def test_builtin_email_uses_shared_first_line_and_keeps_action_buttons(monkeypatch):
    from app import templates
    from app.messages import spec_for

    monkeypatch.setattr(templates.settings, "admin_base_url", "https://shop.example.com")
    cases = [
        ("order_placed", {"order_id": 12, "tracking_code": "TR-12", "total": 1000,
                           "order_url": "https://shop.example.com/orders/12"}, "order_url"),
        ("quote_sent", {"quote_number": "Q-12", "version": 2, "consult_id": 9,
                         "quote_url": "https://shop.example.com/quotes/9"}, "quote_url"),
        ("ticket_replied", {"ticket_id": 7, "subject": "پرسش", "reply_excerpt": "پاسخ کوتاه",
                             "status_fa": "باز", "customer_name": "مینا",
                             "ticket_url": "https://shop.example.com/tickets/7"}, "ticket_url"),
    ]
    db = TestingSession()
    try:
        for event, details, link_field in cases:
            data = {"shop_name": "فروشگاه آزمایشی", **details}
            out = templates.render(db, event, "email", data)
            assert out["text"].splitlines()[0] == spec_for(event, data).text.format(**data)
            assert out["text"].splitlines()[1] == data[link_field]
            assert f'href="{data[link_field]}"' in out["html"]

        staff_data = {"shop_name": "فروشگاه آزمایشی", "consult_id": 4, "contact_name": "مینا",
                      "phone": "09120000000", "email": "m@example.com", "project_type_fa": "مشاوره",
                      "section": "فروش", "visit_date": "فردا", "details": "جزئیات درخواست",
                      "note": "یادداشت", "admin_url": "https://shop.example.com/admin/consults/4"}
        staff = templates.render(db, "staff_new_consult", "email", staff_data)
        assert staff["text"].splitlines()[0] == spec_for("staff_new_consult", staff_data).text.format(**staff_data)
        assert "جزئیات درخواست" in staff["text"]
        assert "https://shop.example.com/admin/consults/4" in staff["html"]
    finally:
        db.close()


def test_staff_default_emails_do_not_repeat_legacy_titles_and_keep_action_links(monkeypatch):
    from app import templates
    from app.messages import spec_for

    monkeypatch.setattr(templates.settings, "admin_base_url", "http://admin.shop.dokhaniat.lan")
    url = "http://admin.shop.dokhaniat.lan/wallet"
    cases = [
        ("staff_new_order", {"order_id": 5, "total": "12,000", "customer_name": "مینا", "admin_url": url},
         "سفارش جدید #5", "در انتظار پذیرش"),
        ("staff_new_consult", {"consult_id": 4, "contact_name": "مینا", "phone": "09120000000",
                                "email": "m@example.com", "project_type_fa": "مشاوره", "section": "فروش",
                                "visit_date": "فردا", "details": "جزئیات درخواست", "note": "یادداشت",
                                "admin_url": url}, "درخواست جدید #4", "جزئیات درخواست"),
        ("staff_new_ticket", {"ticket_id": 7, "subject": "پرسش", "category_fa": "فنی",
                               "excerpt": "پاسخ کوتاه", "customer_name": "مینا", "admin_url": url},
         "تیکت جدید #7", "پاسخ کوتاه"),
    ]
    db = TestingSession()
    try:
        for event, data, legacy_heading, detail in cases:
            out = templates.render(db, event, "email", data)
            canonical = spec_for(event, data).text.format(**data)
            assert out["text"].splitlines()[0] == canonical
            assert legacy_heading not in "\n".join(out["text"].splitlines()[1:])
            assert detail in out["text"]
            assert detail in out["html"]
            assert f'href="{url}"' in out["html"]

        alert = templates.render(db, "staff_alert", "email",
                                 {"title": "اعلان مشترک", "body": "متن جزئیات", "admin_url": url})
        assert alert["text"].count("اعلان مشترک") == 1
        assert alert["html"].count("متن جزئیات") == 1
        assert f'href="{url}"' in alert["html"]

        withdrawal = templates.render(db, "staff_withdrawal_request", "email", {
            "amount_toman": 12500, "holder_type_fa": "فروشنده", "holder_id": "vendor-9",
            "withdrawal_id": 71, "admin_url": url,
        })
        assert f'href="{url}"' in withdrawal["html"]
        assert "بررسی درخواست برداشت در پنل" in withdrawal["html"]
    finally:
        db.close()


def test_staff_vendor_application_keeps_only_safe_admin_action_link(monkeypatch):
    from app import templates

    admin_base_url = "http://admin.shop.dokhaniat.lan"
    monkeypatch.setattr(templates.settings, "admin_base_url", admin_base_url)
    db = TestingSession()
    try:
        safe = templates.render(db, "staff_vendor_application", "email", {
            "shop_name_vendor": "فروشگاه آزمایشی", "vendor_id": 3, "admin_url": "/vendors/3",
        })
        canonical_sentence = "درخواست فروشگاه تازه از فروشگاه آزمایشی برای بررسی ثبت شد."
        assert safe["text"].count(canonical_sentence) == 1
        assert safe["text"].endswith(f"{admin_base_url}/vendors/3")
        assert safe["html"].count("درخواست فروشگاه تازه از ") == 1
        assert f'href="{admin_base_url}/vendors/3"' in safe["html"]
        assert "بررسی درخواست فروشگاه در پنل" in safe["html"]

        for unsafe_url in ("//evil.example", "javascript:alert(1)"):
            unsafe = templates.render(db, "staff_vendor_application", "email", {
                "shop_name_vendor": "فروشگاه آزمایشی", "vendor_id": 3, "admin_url": unsafe_url,
            })
            assert "evil.example" not in unsafe["html"]
            assert "href=\"javascript:" not in unsafe["html"]
    finally:
        db.close()


def test_admin_test_send_and_status(monkeypatch):
    monkeypatch.setenv("MAIL_PROVIDER", "devlog")
    monkeypatch.setenv("SMS_PROVIDER", "devlog")
    r = client.post("/internal/admin/test", headers=H, json={"channel": "sms", "address": "09120000000", "message": "hi"})
    # Arbitrary test text is not an approved Kavenegar Lookup template, and
    # non-OTP SMS stays disabled by default even when a dev provider is set.
    assert r.status_code == 200 and r.json()["status"] == "skipped" and r.json()["audience"] == "test"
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
    monkeypatch.setenv("KAVENEGAR_OTP_TEMPLATE", "marketplace-otp")
    monkeypatch.delenv("KAVENEGAR_EVENT_TEMPLATES_JSON", raising=False)
    p = KavenegarProvider(client=C())
    res = p.send(OutMessage(channel="sms", to="+989121234567", text="کد: 1", otp_code="111222"))
    assert res.ref == "99"
    assert calls[0][1]["token"].isascii() and calls[0][1]["token"].isdigit()
    assert calls[0][0].endswith("verify/lookup.json") and calls[0][1] == {"receptor": "09121234567", "token": "111222", "template": "marketplace-otp"}
    p.send(OutMessage(channel="sms", to="+989121234567", text="متن آزاد نادیده گرفته می‌شود",
                      event="wallet_topup", meta={"data": {"amount": "2 500"}}))
    assert calls[1][0].endswith("verify/lookup.json")
    assert calls[1][1] == {"receptor": "09121234567", "template": "wallet-topup", "token": "2-500"}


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
    m = db.get(Message, sms[0]["id"])
    assert m.status == "skipped" and m.last_error == "non-otp sms disabled"
    assert len(c.calls) == 1  # only the OTP used Kavenegar
    db.close()


def test_non_otp_sms_requires_flag_and_uses_only_verify_lookup(monkeypatch):
    from app.config import settings
    from app.providers import kavenegar as kv
    c = _KavC()
    orig = kv.KavenegarProvider.__init__
    monkeypatch.setattr(kv.KavenegarProvider, "__init__", lambda self, client=None: orig(self, client=c))
    monkeypatch.setenv("MAIL_PROVIDER", "devlog")
    monkeypatch.setenv("SMS_PROVIDER", "auto")
    monkeypatch.setenv("KAVENEGAR_API_KEY", "test-key")
    monkeypatch.delenv("KAVENEGAR_EVENT_TEMPLATES_JSON", raising=False)
    monkeypatch.setattr(settings, "notif_sms_non_otp_enabled", True)
    r = client.post("/internal/send", headers=H, json={
        "event": "wallet_topup", "to": [
            {"channel": "email", "address": "qa@marketplace.test"},
            {"channel": "sms", "address": "09121234567"},
        ], "data": {"amount": "25000"}, "idempotency_key": "wallet:qa:25k",
    })
    assert r.status_code == 200
    items = {m["channel"]: m for m in r.json()["messages"]}
    assert items["email"]["status"] == items["sms"]["status"] == "queued"
    db = TestingSession()
    outbox.process_one(db, items["email"]["id"])
    sms = outbox.process_one(db, items["sms"]["id"])
    assert sms.status == "sent" and sms.provider == "kavenegar"
    assert c.calls == [("verify/lookup.json", {
        "receptor": "09121234567", "template": "wallet-topup", "token": "25000",
    })]
    db.close()


def test_enabled_non_otp_without_mapping_is_skipped(monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "notif_sms_non_otp_enabled", True)
    monkeypatch.setenv("KAVENEGAR_EVENT_TEMPLATES_JSON", "{}")
    r = client.post("/internal/send", headers=H, json={
        "event": "consult_received", "to": [{"channel": "sms", "address": "09121234567"}],
        "data": {"consult_id": 4},
    })
    assert r.status_code == 200 and r.json()["messages"][0]["status"] == "skipped"
    full = client.get(f"/internal/admin/messages/{r.json()['messages'][0]['id']}", headers=H).json()
    assert full["last_error"] == "no sms template" and full["attempts"] == 0


def test_sms_queued_before_switch_off_is_skipped_before_provider(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "notif_sms_non_otp_enabled", True)
    r = client.post("/internal/send", headers=H, json={
        "event": "wallet_topup", "to": [{"channel": "sms", "address": "09121234567"}],
        "data": {"amount": "25000"}, "idempotency_key": "wallet:toggle-off:1",
    })
    assert r.status_code == 200 and r.json()["messages"][0]["status"] == "queued"
    monkeypatch.setattr(settings, "notif_sms_non_otp_enabled", False)
    db = TestingSession()
    message = outbox.process_one(db, r.json()["messages"][0]["id"])
    assert message.status == "skipped" and message.last_error == "non-otp sms disabled"
    assert message.attempts == 0 and message.provider == ""
    db.close()


def test_missing_verified_email_is_skipped_without_retry(monkeypatch):
    monkeypatch.setenv("MAIL_PROVIDER", "devlog")
    monkeypatch.setattr(contacts, "user_contact", lambda uid, realm="customer": {
        "email": "", "phone": "+989121234567", "full_name": "علی", "is_active": True,
    })
    r = client.post("/internal/send", headers=H, json={
        "event": "wallet_topup", "user_id": 91, "channels": ["email"],
        "data": {"amount": "25000"}, "idempotency_key": "wallet:no-email:1",
    })
    mid = r.json()["messages"][0]["id"]
    db = TestingSession()
    m = outbox.process_one(db, mid)
    assert m.status == "skipped" and m.last_error == "no email address" and m.attempts == 0
    assert mid not in outbox.due_ids(db)
    db.close()


def test_expire_stale_messages_defaults_to_preview_and_caps_mutation():
    from datetime import timedelta
    from app import outbox as outbox_mod
    db = TestingSession()
    old = outbox_mod.now() - timedelta(days=3)
    rows = []
    for event, status in (("test", "dead"), ("test", "skipped"), ("test", "failed"), ("test", "queued")):
        msgs, _ = outbox_mod.enqueue(db, event=event, to=[("email", f"expire-{status}@gmail.com")],
                                     data={"message": status}, idempotency_key=f"expire-stale:{status}")
        row = msgs[0]
        row.status = status
        row.created_at = old
        rows.append(row.id)
    db.commit()
    db.close()

    preview = client.post("/internal/admin/messages/expire-stale", headers=H, json={"older_than_hours": 24})
    assert preview.status_code == 200 and preview.json()["dry_run"] is True and preview.json()["count"] == 3
    db = TestingSession()
    assert {db.get(Message, mid).status for mid in rows} == {"dead", "skipped", "failed", "queued"}
    db.close()

    applied = client.post("/internal/admin/messages/expire-stale", headers=H,
                          json={"older_than_hours": 24, "dry_run": False})
    assert applied.status_code == 200 and applied.json()["count"] == 3
    db = TestingSession()
    expired = [db.get(Message, mid) for mid in rows[:3]]
    assert all(m.status == "expired" and m.last_error == "پاک‌سازی پس از فعال‌سازی ارسال" for m in expired)
    assert db.get(Message, rows[3]).status == "queued"
    db.close()


def test_kavenegar_tokens_respect_lookup_limits():
    from app.providers.kavenegar import _token_value
    assert _token_value("token", "A B_C\nD") == "A-B-C-D"
    label = _token_value("token10", "a b c d e f g h")
    assert label.count(" ") == 5 and "\u200c" in label
    assert len(_token_value("token20", "x" * 120)) == 100


def test_shared_catalog_drives_email_text_and_kavenegar_templates():
    from app import messages, templates
    db = TestingSession()
    cases = [
        ("order_placed", None, "order-placed", {"token": "order_id", "token2": "tracking_code"},
         "فروشگاه: سفارش 51 ثبت شد. کد پیگیری: TR-51"),
        ("suborder_status", "shipped", "order-shipped", {"token": "order_id", "token2": "tracking_code"},
         "فروشگاه: سفارش 51 ارسال شد. کد رهگیری مرسوله: TR-51"),
        ("suborder_status", "tracking_updated", "order-tracking-updated", {"token": "order_id", "token2": "tracking_code"},
         "فروشگاه: کد رهگیری مرسوله سفارش 51 اصلاح شد: TR-51"),
        ("suborder_status", "ready_for_pickup", "order-ready-pickup", {"token": "order_id", "token2": "tracking_code"},
         "فروشگاه: سفارش 51 آماده تحویل حضوری است. کد پیگیری: TR-51"),
        ("suborder_status", "cancelled", "order-cancelled", {"token": "order_id"},
         "فروشگاه: سفارش 51 لغو شد. جزئیات در حساب کاربری شماست."),
        ("suborder_status", "rejected", "order-cancelled", {"token": "order_id"},
         "فروشگاه: سفارش 51 لغو شد. جزئیات در حساب کاربری شماست."),
        ("return_status", None, "return-status", {"token": "return_id", "token10": "status_fa"},
         "فروشگاه: درخواست مرجوعی 8 به وضعیت تأیید شد رسید."),
        ("return_status", "refunded", "return-refunded", {"token": "return_id"},
         "فروشگاه: مبلغ مرجوعی 8 بازپرداخت شد."),
        ("wallet_topup", None, "wallet-topup", {"token": "amount"},
         "فروشگاه: کیف پول شما با مبلغ 25000 تومان شارژ شد."),
        ("ticket_replied", None, "ticket-replied", {"token": "ticket_id"},
         "فروشگاه: پشتیبانی به تیکت 9 پاسخ داد."),
        ("back_in_stock", None, "back-in-stock", {"token": "sku", "token10": "product_name"},
         "فروشگاه: محصول تست دوباره موجود شد. کد کالا: SKU-9"),
        ("vendor_new_suborder", None, "vendor-new-order", {"token": "suborder_id", "token2": "subtotal"},
         "فروشگاه: سفارش جدید 6 برای فروشگاه شما ثبت شد. مبلغ: 900 تومان"),
        ("vendor_onboarding_status", None, "vendor-review-status", {"token": "vendor_id", "token10": "status_fa"},
         "فروشگاه: وضعیت فروشگاه شما: در انتظار بررسی (کد 4)"),
        ("vendor_license_expired", None, "vendor-license-expired", {"token": "expires_at", "token10": "license_fa"},
         "فروشگاه: مجوز فروشگاه شما در تاریخ 1405/01/01 منقضی شد و فروش متوقف است."),
        ("withdrawal_status", "paid", "withdrawal-paid", {"token": "amount_toman"},
         "فروشگاه: برداشت 1000 تومان به حساب شما واریز شد."),
        ("withdrawal_status", "rejected", "withdrawal-rejected", {"token": "amount_toman"},
         "فروشگاه: درخواست برداشت 1000 تومان رد شد. جزئیات در پنل شماست."),
        ("account_security", None, "account-security", {"token": "time_hm", "token10": "action_fa"},
         "فروشگاه: تغییر رمز در حساب شما ساعت 22:40 انجام شد. اگر شما نبودید فوراً با پشتیبانی تماس بگیرید."),
    ]
    values = {"order_id": "51", "tracking_code": "TR-51", "return_id": "8", "status_fa": "تأیید شد",
              "amount": "25000", "ticket_id": "9", "product_name": "محصول تست", "sku": "SKU-9",
              "suborder_id": "6", "subtotal": "900", "vendor_id": "4", "expires_at": "1405/01/01",
              "license_fa": "مجوز", "amount_toman": "1000", "time_hm": "22:40", "action_fa": "تغییر رمز",
              "shop_name": "فروشگاه", "variant": ""}
    for event, variant, template, tokens, expected_text in cases:
        data = dict(values)
        if variant:
            data["variant"] = variant
        if event == "vendor_onboarding_status":
            data["status_fa"] = "در انتظار بررسی"
        spec = messages.sms_mapping(event, data)
        assert spec == {"template": template, "tokens": tokens}
        rendered = templates.render(db, event, "email", data)
        assert rendered["text"] == expected_text
        assert "lang=\"fa\" dir=\"rtl\"" in rendered["html"]
    security = templates.render(db, "account_security", "email", values)
    assert security["text"] == "فروشگاه: تغییر رمز در حساب شما ساعت 22:40 انجام شد. اگر شما نبودید فوراً با پشتیبانی تماس بگیرید."
    assert messages.sms_mapping("account_security", values) == {
        "template": "account-security", "tokens": {"token": "time_hm", "token10": "action_fa"},
    }
    assert templates.default_enabled("account_security", "email") is True
    assert templates.default_enabled("account_security", "sms") is False
    assert messages.sms_mapping("return_status", {**values, "variant": "unknown"}) is None
    assert messages.sms_mapping("withdrawal_status", {**values, "variant": "batched"}) is None
    assert messages.sms_mapping("order_status", {**values, "status": "cancelled"}) == {
        "template": "order-cancelled", "tokens": {"token": "order_id"},
    }
    assert messages.sms_mapping("order_status", {**values, "status": "rejected"}) == {
        "template": "order-cancelled", "tokens": {"token": "order_id"},
    }
    db.close()


def test_unknown_kavenegar_variant_does_not_fall_back_to_generic_mapping(monkeypatch):
    from app.providers.kavenegar import event_template

    monkeypatch.setenv("KAVENEGAR_EVENT_TEMPLATES_JSON", json.dumps({
        "suborder_status": {"template": "generic-order", "tokens": {"token": "order_id"}},
    }))
    assert event_template("suborder_status", {"variant": "new-status", "order_id": 55}) is None
    monkeypatch.setenv("KAVENEGAR_EVENT_TEMPLATES_JSON", json.dumps({
        "order_status": {"template": "generic-order", "tokens": {"token": "order_id"}},
        "order_status:cancelled": {"template": "order-cancelled", "tokens": {"token": "order_id"}},
    }))
    assert event_template("order_status", {"status": "cancelled", "order_id": 55})["template"] == "order-cancelled"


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


def test_same_numeric_user_id_resolves_in_each_realm_and_dedupes_separately(monkeypatch):
    monkeypatch.setenv("MAIL_PROVIDER", "devlog")
    lookups = []
    monkeypatch.setattr(contacts, "user_contact", lambda uid, realm="customer": (
        lookups.append((uid, realm)) or {"email": f"{realm}@marketplace.test", "phone": "",
                                         "full_name": realm, "is_active": True}
    ))
    payload = {"event": "order_placed", "user_id": 7, "channels": ["email"],
               "data": {"order_id": 8}, "idempotency_key": "same-id-cross-realm"}
    customer = client.post("/internal/send", headers=H, json={**payload, "user_realm": "customer"})
    creator = client.post("/internal/send", headers=H, json={**payload, "user_realm": "creator"})
    assert customer.status_code == creator.status_code == 200
    assert customer.json()["messages"][0]["user_realm"] == "customer"
    assert creator.json()["messages"][0]["user_realm"] == "creator"
    assert customer.json()["deduplicated"] == creator.json()["deduplicated"] == 0

    db = TestingSession()
    try:
        customer_row = db.get(Message, customer.json()["messages"][0]["id"])
        assert customer_row.idempotency_key == outbox._idem(
            "same-id-cross-realm", "email", "user:7"
        )
        retried_customer = client.post("/internal/send", headers=H,
                                       json={**payload, "user_realm": "customer"})
        assert retried_customer.status_code == 200
        assert retried_customer.json()["deduplicated"] == 1
        row = db.get(Message, creator.json()["messages"][0]["id"])
        assert outbox.process_one(db, row.id).resolved_to == "creator@marketplace.test"
        assert lookups == [(7, "creator")]
    finally:
        db.close()
