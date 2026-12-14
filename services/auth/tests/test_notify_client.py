"""SMS OTP uses the owning Auth realm; email OTP keeps Notifications templates."""
from test_auth import client, TestingSession  # noqa: F401 - shared app/DB setup
from conftest import INTERNAL_HEADERS
import httpx
import pytest

from app import notify_client
from app.models import OtpChallenge, User
from app.otp import now_utc, normalize_phone
from app.security import hash_password


class _R:
    def __init__(self, code, body=None):
        self.status_code = code
        self._body = body or {}

    def json(self):
        return self._body


def test_signup_code_goes_through_notifications(monkeypatch, capsys):
    calls = []

    def fake_post(url, json=None, headers=None, timeout=None):
        calls.append((url, json, headers))
        return _R(200, {"messages": [{"status": "queued"}]})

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


def test_notifications_skipped_or_empty_is_not_success(monkeypatch):
    monkeypatch.setenv("NOTIFICATIONS_SERVICE_URL", "http://notifications:8000")
    monkeypatch.setattr(notify_client.httpx, "post", lambda *a, **k: _R(200, {"messages": []}))
    assert notify_client.send_otp(channel="email", target="qa@example.test", code="123456",
                                  purpose="signup", challenge_id=1, ttl_min=5) is False
    monkeypatch.setattr(notify_client.httpx, "post", lambda *a, **k: _R(200, {
        "messages": [{"status": "skipped"}, {"status": "skipped"}],
    }))
    assert notify_client.send_otp(channel="email", target="qa@example.test", code="123456",
                                  purpose="signup", challenge_id=2, ttl_min=5) is False


def test_notifications_queued_is_success(monkeypatch):
    monkeypatch.setenv("NOTIFICATIONS_SERVICE_URL", "http://notifications:8000")
    monkeypatch.setattr(notify_client.httpx, "post", lambda *a, **k: _R(200, {
        "messages": [{"status": "queued"}],
    }))
    assert notify_client.send_otp(channel="email", target="qa@example.test", code="123456",
                                  purpose="signup", challenge_id=3, ttl_min=5) is True


def test_otp_outbox_keys_are_isolated_between_auth_realms(monkeypatch):
    calls = []

    def fake_post(url, json=None, headers=None, timeout=None):
        calls.append(json)
        return _R(200, {"messages": [{"status": "queued"}]})

    monkeypatch.setenv("NOTIFICATIONS_SERVICE_URL", "http://notifications:8000")
    monkeypatch.setattr(notify_client.httpx, "post", fake_post)
    monkeypatch.setattr(notify_client.settings, "auth_realm", "customer")
    assert notify_client.send_otp(channel="email", target="qa@example.test", code="123456",
                                  purpose="signup", challenge_id=1, ttl_min=5)
    monkeypatch.setattr(notify_client.settings, "auth_realm", "creator")
    assert notify_client.send_otp(channel="email", target="qa@example.test", code="654321",
                                  purpose="creator_signup", challenge_id=1, ttl_min=5)
    assert calls[0]["idempotency_key"] == "otp:1"
    assert calls[1]["idempotency_key"] == "otp:creator:1"
    assert calls[0]["to"] == calls[1]["to"]


def test_sms_local_fallback_fails_closed_unless_devlog_is_explicit(monkeypatch, capsys):
    from app.sms.provider import get_sms_provider

    monkeypatch.setenv("SMS_PROVIDER", "auto")
    monkeypatch.delenv("KAVENEGAR_API_KEY", raising=False)
    assert get_sms_provider().send("+989121234567", "code 123456")["ok"] is False
    monkeypatch.setenv("KAVENEGAR_API_KEY", "configured-key")
    assert get_sms_provider().send("+989121234567", "کد ورود: 123456")["ok"] is False
    monkeypatch.setenv("SMS_PROVIDER", "kavenegar")
    assert get_sms_provider().send("+989121234567", "کد ورود: 123456")["ok"] is False
    monkeypatch.setenv("SMS_PROVIDER", "devlog")
    assert get_sms_provider().send("+989121234567", "کد ورود: 123456")["ok"] is True
    logged = capsys.readouterr().out
    assert "123456" not in logged.split("msg=")[-1]


def test_notification_exception_and_smtp_failure_return_false(monkeypatch, caplog):
    import smtplib
    from app.otp import _deliver

    def failed_notification(**kwargs):
        raise httpx.ConnectError("provider response included a sensitive value")

    monkeypatch.setattr(notify_client, "send_otp", failed_notification)
    monkeypatch.setenv("SMS_PROVIDER", "auto")
    assert _deliver("sms", "+989121234567", "123456", "signup") is False

    monkeypatch.setenv("MAIL_PROVIDER", "smtp")
    monkeypatch.setenv("SMTP_HOST", "smtp.example.test")
    monkeypatch.setattr("app.mail.provider.smtplib.SMTP", lambda *a, **k: (_ for _ in ()).throw(
        smtplib.SMTPException("sensitive response text")
    ))
    assert _deliver("email", "person@example.com", "123456", "signup") is False
    assert "sensitive value" not in caplog.text and "sensitive response text" not in caplog.text


def test_smtp_fallback_without_host_or_after_smtp_error_fails(monkeypatch):
    import smtplib
    from app.mail.provider import get_mail_provider

    monkeypatch.setenv("MAIL_PROVIDER", "smtp")
    monkeypatch.delenv("SMTP_HOST", raising=False)
    assert get_mail_provider().send("person@example.com", "OTP", "code 123456")["ok"] is False
    monkeypatch.setenv("SMTP_HOST", "smtp.example.test")

    def fail_smtp(*args, **kwargs):
        raise smtplib.SMTPException("connection refused")

    monkeypatch.setattr("app.mail.provider.smtplib.SMTP", fail_smtp)
    assert get_mail_provider().send("person@example.com", "OTP", "code 123456")["ok"] is False


@pytest.mark.parametrize("provider", ["auto", "kavenegar"])
def test_failed_registration_delivery_returns_503_and_consumes_challenge(monkeypatch, provider):
    from test_auth import unique

    monkeypatch.setenv("PHONE_SIGNUP_MODE", "auto")
    monkeypatch.setenv("SMS_PROVIDER", provider)
    monkeypatch.setenv("KAVENEGAR_API_KEY", "configured-key")
    monkeypatch.setenv("OTP_RESEND_COOLDOWN_SEC", "0")
    monkeypatch.setattr(notify_client, "send_otp", lambda **kwargs: False)
    phone = "0912" + str(int(unique()[-6:], 16) % 10**7).zfill(7)
    target = normalize_phone(phone)

    response = client.post("/register/verified/request", json={"identifier": phone})
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "otp_delivery_failed"
    assert response.json()["detail"]["message_fa"] == "ارسال کد در حال حاضر ممکن نیست؛ چند دقیقه دیگر دوباره تلاش کنید."
    with TestingSession() as db:
        challenge = db.query(OtpChallenge).filter_by(target=target, purpose="customer_verified_signup").one()
        assert challenge.consumed_at is not None


def test_smtp_failure_on_registration_returns_503_and_consumes_challenge(monkeypatch):
    import smtplib
    from test_auth import unique

    monkeypatch.setenv("MAIL_PROVIDER", "smtp")
    monkeypatch.setenv("SMTP_HOST", "smtp.example.test")
    monkeypatch.setenv("OTP_RESEND_COOLDOWN_SEC", "0")
    monkeypatch.setattr(notify_client, "send_otp", lambda **kwargs: False)
    monkeypatch.setattr("app.mail.provider.smtplib.SMTP", lambda *a, **k: (_ for _ in ()).throw(
        smtplib.SMTPException("sensitive response text")
    ))
    email = f"smtp-fail-{unique()}@example.test"

    response = client.post("/register/verified/request", json={"identifier": email})
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "otp_delivery_failed"
    with TestingSession() as db:
        challenge = db.query(OtpChallenge).filter_by(target=email.lower(), purpose="customer_verified_signup").one()
        assert challenge.consumed_at is not None


def test_generic_otp_and_recovery_delivery_failures_do_not_reveal_accounts(monkeypatch):
    from test_auth import unique

    monkeypatch.setenv("PHONE_SIGNUP_MODE", "auto")
    monkeypatch.setenv("SMS_PROVIDER", "auto")
    monkeypatch.setenv("KAVENEGAR_API_KEY", "configured-key")
    monkeypatch.setenv("OTP_RESEND_COOLDOWN_SEC", "0")
    monkeypatch.setattr(notify_client, "send_otp", lambda **kwargs: False)
    phone = "0913" + str(int(unique()[-6:], 16) % 10**7).zfill(7)
    target = normalize_phone(phone)
    with TestingSession() as db:
        db.add(User(phone=target, phone_verified_at=now_utc(), password_hash=hash_password("password123"), role="customer"))
        db.commit()

    existing_otp = client.post("/otp/request", json={"phone": phone})
    missing_otp = client.post("/otp/request", json={"phone": "09129999991"})
    assert existing_otp.status_code == missing_otp.status_code == 200
    assert existing_otp.json()["message"] == missing_otp.json()["message"]
    assert "dev_code" not in existing_otp.json()

    existing_reset = client.post("/password/forgot", json={"phone": phone})
    missing_reset = client.post("/password/forgot", json={"phone": "09129999992"})
    assert existing_reset.status_code == missing_reset.status_code == 200
    assert existing_reset.json() == missing_reset.json()
    assert "dev_code" not in existing_reset.json()


def test_vendor_password_recovery_uses_vendor_phone_switch(monkeypatch):
    from test_auth import unique

    monkeypatch.setenv("PHONE_SIGNUP_MODE", "off")
    monkeypatch.setenv("VENDOR_PHONE_SIGNUP_MODE", "on")
    monkeypatch.setenv("SMS_PROVIDER", "devlog")
    monkeypatch.setenv("OTP_RESEND_COOLDOWN_SEC", "0")
    monkeypatch.setattr(notify_client, "send_otp", lambda **kwargs: True)
    phone = "0914" + str(int(unique()[-6:], 16) % 10**7).zfill(7)
    target = normalize_phone(phone)
    with TestingSession() as db:
        db.add(User(phone=target, phone_verified_at=now_utc(), password_hash=hash_password("password123"), role="customer"))
        db.commit()

    customer_request = client.post("/password/forgot", json={"phone": phone})
    vendor_request = client.post("/password/forgot", headers={"X-Auth-Persona": "vendor"}, json={"phone": phone})
    assert customer_request.status_code == 422
    assert vendor_request.status_code == 200
    with TestingSession() as db:
        assert db.query(OtpChallenge).filter_by(target=target, purpose="reset").count() == 1


def test_real_sms_credentials_suppress_dev_code_for_all_signup_roles(monkeypatch):
    from test_auth import unique

    monkeypatch.setenv("PHONE_SIGNUP_MODE", "auto")
    monkeypatch.setenv("VENDOR_PHONE_SIGNUP_MODE", "auto")
    monkeypatch.setenv("FEATURE_CREATORS", "on")
    monkeypatch.setenv("SMS_PROVIDER", "auto")
    monkeypatch.setenv("KAVENEGAR_API_KEY", "configured-key")
    monkeypatch.setenv("OTP_DEV_ECHO", "1")
    monkeypatch.setenv("OTP_DEV_ECHO_ALLOWLIST", "*")
    monkeypatch.setenv("OTP_RESEND_COOLDOWN_SEC", "0")
    monkeypatch.setattr(notify_client, "send_otp", lambda **kwargs: True)

    customer_phone = "0915" + str(int(unique()[-6:], 16) % 10**7).zfill(7)
    creator_phone = "0916" + str(int(unique()[-6:], 16) % 10**7).zfill(7)
    vendor_phone = "0917" + str(int(unique()[-6:], 16) % 10**7).zfill(7)
    customer = client.post("/register/verified/request", json={"identifier": customer_phone})
    creator = client.post("/creator/register/request", json={"identifier": creator_phone})
    vendor = client.post("/vendor/register", json={"phone": vendor_phone, "password": "password123", "accept_terms": True})
    assert customer.status_code == creator.status_code == vendor.status_code == 200
    assert all(response.json().get("dev_code") is None for response in (customer, creator, vendor))
    assert client.get("/vendor/signup-config").json()["demo_codes"] is False


def test_real_smtp_credentials_suppress_dev_code_for_customer(monkeypatch):
    from test_auth import unique

    monkeypatch.setenv("SMTP_USER", "configured@example.test")
    monkeypatch.setenv("SMTP_PASSWORD", "configured-password")
    monkeypatch.setenv("OTP_DEV_ECHO", "1")
    monkeypatch.setenv("OTP_DEV_ECHO_ALLOWLIST", "*")
    monkeypatch.setenv("OTP_RESEND_COOLDOWN_SEC", "0")
    monkeypatch.setattr(notify_client, "send_otp", lambda **kwargs: True)
    email = f"live-smtp-{unique()}@example.test"
    response = client.post("/register/verified/request", json={"identifier": email})
    assert response.status_code == 200
    assert response.json().get("dev_code") is None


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


def test_security_notice_uses_tehran_time_and_sms_channel(monkeypatch):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    recorded = []

    class FixedDateTime:
        @classmethod
        def now(cls, tz=None):
            assert isinstance(tz, ZoneInfo) and tz.key == "Asia/Tehran"
            return datetime(2026, 12, 12, 13, 45, tzinfo=tz)

    monkeypatch.setattr(notify_client, "datetime", FixedDateTime)
    monkeypatch.setattr(notify_client, "security_recorders", [recorded.append])
    monkeypatch.setattr(notify_client.settings, "auth_realm", "creator")
    monkeypatch.setenv("SECURITY_ALERTS_ENABLED", "true")

    assert notify_client.send_security_alert(user_id=8, action_fa="تغییر رمز") is True
    assert recorded[0]["channels"] == ["email", "sms"]
    assert recorded[0]["data"]["time_hm"] == "13:45"
    assert recorded[0]["user_realm"] == "creator"
    assert recorded[0]["idempotency_key"].startswith("account-security:creator:8:")


def test_sms_otp_direct_provider_accepts_shared_and_realm_specific_tokens(monkeypatch):
    calls = []

    def fake_post(url, data=None, timeout=None):
        calls.append((url, data))
        return _R(200, {"return": {"status": 200}, "entries": [{"messageid": "fake"}]})

    monkeypatch.setattr(notify_client.httpx, "post", fake_post)
    monkeypatch.setenv("SMS_PROVIDER", "auto")
    monkeypatch.setenv("KAVENEGAR_SIGNUP_TEMPLATE", "signup-template")
    monkeypatch.setenv("KAVENEGAR_SEND_TTL_TOKEN", "1")

    for realm in ("customer", "creator", "seller"):
        monkeypatch.setattr(notify_client.settings, "auth_realm", realm)
        monkeypatch.setenv("KAVENEGAR_API_KEY", "shared-test-token")
        assert notify_client.send_otp(
            channel="sms", target="+989121234567", code="123456", purpose="signup",
            challenge_id=1, ttl_min=5,
        )
    assert len({call[0] for call in calls}) == 1
    assert all(call[1]["receptor"] == "09121234567" for call in calls)
    assert all(call[1]["template"] == "signup-template" for call in calls)
    assert all(call[1]["token"] == "123456" and call[1]["token2"] == "5" for call in calls)

    calls.clear()
    for realm in ("customer", "creator", "seller"):
        monkeypatch.setattr(notify_client.settings, "auth_realm", realm)
        monkeypatch.setenv("KAVENEGAR_API_KEY", f"{realm}-test-token")
        assert notify_client.send_otp(
            channel="sms", target="+989121234567", code="654321", purpose="signup",
            challenge_id=1, ttl_min=5,
        )
    tokens = [call[0].split("/")[4] for call in calls]
    assert tokens == ["customer-test-token", "creator-test-token", "seller-test-token"]


def test_sms_otp_without_provider_token_fails_closed(monkeypatch):
    monkeypatch.setenv("SMS_PROVIDER", "auto")
    monkeypatch.delenv("KAVENEGAR_API_KEY", raising=False)
    assert notify_client.send_otp(
        channel="sms", target="+989121234567", code="123456", purpose="signup",
        challenge_id=1, ttl_min=5,
    ) is False


def test_sms_otp_uses_existing_template_for_each_purpose(monkeypatch):
    from app.sms.kavenegar_otp import send_otp

    calls = []

    def fake_post(url, data=None, timeout=None):
        calls.append(data)
        return _R(200, {"return": {"status": 200}})

    monkeypatch.setattr("app.sms.kavenegar_otp.httpx.post", fake_post)
    monkeypatch.setenv("SMS_PROVIDER", "kavenegar")
    monkeypatch.setenv("KAVENEGAR_API_KEY", "mock-token")
    expected = {
        "signup": "signup-template",
        "creator_signup": "signup-template",
        "login": "login-template",
        "reset": "reset-template",
        "add_identifier": "verify-template",
    }
    for env, template in (
        ("KAVENEGAR_SIGNUP_TEMPLATE", "signup-template"),
        ("KAVENEGAR_LOGIN_TEMPLATE", "login-template"),
        ("KAVENEGAR_RESET_TEMPLATE", "reset-template"),
        ("KAVENEGAR_VERIFY_TEMPLATE", "verify-template"),
    ):
        monkeypatch.setenv(env, template)
    for purpose in expected:
        assert send_otp("+989121234567", "123456", purpose, 5, "fallback")
    assert [item["template"] for item in calls] == list(expected.values())


def test_sms_otp_devlog_masks_code_and_provider_failure_does_not_expose_secret(monkeypatch, capsys, caplog):
    from app.sms.kavenegar_otp import send_otp

    monkeypatch.setenv("SMS_PROVIDER", "devlog")
    assert send_otp("+989121234567", "123456", "login", 5, "code 123456") is True
    assert "msg=code 123456" not in capsys.readouterr().out

    monkeypatch.setenv("SMS_PROVIDER", "kavenegar")
    monkeypatch.setenv("KAVENEGAR_API_KEY", "not-a-real-secret-marker")

    def fail(*args, **kwargs):
        raise httpx.ConnectError("provider error")

    monkeypatch.setattr("app.sms.kavenegar_otp.httpx.post", fail)
    assert send_otp("+989121234567", "654321", "login", 5, "code 654321") is False
    assert "not-a-real-secret-marker" not in caplog.text
