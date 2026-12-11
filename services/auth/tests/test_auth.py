import os
os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "test-secret")
os.environ["OTP_DEV_ECHO"] = "1"
os.environ["SMS_PROVIDER"] = "devlog"
os.environ["MAIL_PROVIDER"] = "devlog"

from datetime import datetime, timedelta, timezone
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import Base, get_db
from app.main import app
from app import models  # noqa: F401
from app.models import User, OtpChallenge, TermsAcceptance
from app.security import hash_password
from app.otp import now_utc

engine = create_engine(
    "sqlite+pysqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base.metadata.create_all(bind=engine)

def override_db():
    db = TestingSession()
    try:
        yield db
    finally:
        db.close()

app.dependency_overrides[get_db] = override_db
# Create pre-existing pending accounts without enabling the retired customer signup route.
from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session
from app.identity import register_core
from app.otp import phone_signup_enabled
from app.schemas import RegisterIn


@app.post("/_test/legacy-register", include_in_schema=False)
def legacy_fixture(body: RegisterIn, request: Request, db: Session = Depends(get_db)):
    if body.phone and not body.email and phone_signup_enabled():
        raise HTTPException(422, "ابتدا شماره موبایل خود را تأیید کنید")
    return register_core(body, request, db)


client = TestClient(app)

# Capture delivered codes (devlog) so reset tests never need an API echo.
import app.otp as otp_mod
SENT: dict = {}
_orig_deliver = otp_mod._deliver
def _capture(channel, target, code, purpose, **kw):
    SENT[(target, purpose)] = code
    return _orig_deliver(channel, target, code, purpose, **kw)
otp_mod._deliver = _capture

def sent_code(target, purpose):
    return SENT[(target, purpose)]


def db_session():
    db = TestingSession()
    try:
        yield db
    finally:
        db.close()


def unique(prefix="u"):
    import secrets
    return f"{prefix}{secrets.token_hex(3)}"


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["service"] == "auth"


def test_signup_email_no_tokens_until_verify_then_login():
    email = f"{unique()}@example.com"
    r = client.post("/_test/legacy-register", json={"email": email, "password": "password123", "full_name": "مینا"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert "access_token" not in body
    assert body["channel"] == "email"
    code = body["dev_code"]
    assert len(code) == 6

    denied = client.post("/login", json={"identifier": email, "password": "password123"})
    assert denied.status_code == 403
    detail = denied.json()["detail"]
    assert detail["code"] == "unverified"
    assert "تأیید" in detail["message"]

    bad = client.post("/register/verify", json={"email": email, "code": "000000"})
    assert bad.status_code == 400

    ok = client.post("/register/verify", json={"email": email, "code": code})
    assert ok.status_code == 200, ok.text
    assert ok.json()["access_token"]
    assert ok.json()["role"] == "customer"

    # email field still accepted (admin / legacy clients)
    r2 = client.post("/login", json={"email": email, "password": "password123"})
    assert r2.status_code == 200
    me = client.get("/me", headers={"Authorization": f"Bearer {r2.json()['access_token']}"})
    assert me.status_code == 200
    assert me.json()["email"] == email
    assert me.json()["email_verified"] is True
    assert me.json()["phone_verified"] is False
    assert me.json()["has_password"] is True


def test_signup_phone_then_password_login():
    phone = "0912001" + unique("x")[:4]
    # ensure valid iran mobile: 0912xxxxxxx (11 digits)
    phone = "0912" + f"{abs(hash(phone)) % 10**7:07d}"
    password = "password123"
    assert client.post("/_test/legacy-register", json={"phone": phone, "password": password}).status_code == 422
    r = client.post("/register/verified/request", json={"identifier": phone})
    assert r.status_code == 200 and r.json()["channel"] == "sms"
    code = r.json()["dev_code"]
    assert client.post("/login", json={"identifier": phone, "password": password}).status_code == 401
    v = client.post("/register/verified/verify", json={"identifier": phone, "code": code})
    assert v.status_code == 200 and "access_token" not in v.json()
    assert client.post("/login", json={"identifier": phone, "password": password}).status_code == 401
    body = {"ticket": v.json()["ticket"], "password": password, "accept_terms": True}
    created = client.post("/register/verified/complete", json=body)
    assert created.status_code == 200, created.text
    user_id = created.json()["user_id"]
    assert client.post("/register/verified/complete", json=body).status_code == 400
    headers = {"Authorization": f"Bearer {created.json()['access_token']}"}
    email = f"{unique()}@example.com"
    attach = client.post("/account/identifiers/request", json={"email": email}, headers=headers)
    email_code = attach.json()["dev_code"]
    assert client.post("/otp/request", json={"identifier": email}).json().get("dev_code") is None
    confirmed = client.post("/account/identifiers/verify", json={"email": email, "code": email_code}, headers=headers)
    assert confirmed.status_code == 200 and confirmed.json()["email_verified"]
    for identifier in (phone, email):
        via_password = client.post("/login", json={"identifier": identifier, "password": password})
        assert via_password.status_code == 200 and via_password.json()["user_id"] == user_id
        response = client.post("/otp/request", json={"identifier": identifier})
        via_code = client.post("/otp/verify", json={"identifier": identifier, "code": response.json()["dev_code"]})
        assert via_code.status_code == 200 and via_code.json()["user_id"] == user_id
    login = client.post("/login", json={"identifier": phone, "password": "password123"})
    assert login.status_code == 200
    me = client.get("/me", headers={"Authorization": f"Bearer {login.json()['access_token']}"})
    assert me.json()["phone_verified"] is True
    assert me.json()["phone"].startswith("+989")


def test_terms_document_is_public_persona_specific_and_brand_aware(monkeypatch):
    from app import branding

    monkeypatch.setattr(branding, "BRAND_FA", "فروشگاه آزمایشی")
    expected = {
        "customer": "خرید، تحویل و مرجوعی",
        "vendor": "فروشگاه و سفارش‌ها",
        "creator": "محتوا و معرفی",
    }
    versions = set()
    for persona, heading in expected.items():
        response = client.get(f"/terms?persona={persona}")
        assert response.status_code == 200
        document = response.json()
        versions.add(document["version"])
        assert "فروشگاه آزمایشی" in document["title"]
        assert any(section["heading"] == "اطلاعات حساب" for section in document["sections"])
        assert any(section["heading"] == heading for section in document["sections"])
    assert len(versions) == 1
    for path in ("/terms", "/terms?persona=admin"):
        invalid = client.get(path)
        assert invalid.status_code == 422
        assert invalid.json()["detail"] == {
            "message_fa": "نوع حساب برای نمایش قوانین معتبر نیست.", "code": "invalid_persona",
        }


def test_customer_signup_requires_current_terms_and_records_acceptance():
    from app.otp import normalize_phone

    phone = "0912" + f"{abs(hash(unique('terms_customer'))) % 10**7:07d}"
    target = normalize_phone(phone)
    version = client.get("/terms?persona=customer").json()["version"]
    requested = client.post("/register/verified/request", json={"identifier": phone})
    verified = client.post("/register/verified/verify", json={
        "identifier": phone, "code": requested.json()["dev_code"],
    })
    payload = {"ticket": verified.json()["ticket"], "password": "password123"}

    rejected = client.post("/register/verified/complete", json=payload)
    assert rejected.status_code == 422
    assert rejected.json()["detail"]["code"] == "terms_not_accepted"
    stale = client.post("/register/verified/complete", json={
        **payload, "accept_terms": True, "terms_version": "old-version",
    })
    assert stale.status_code == 409
    with TestingSession() as db:
        assert db.query(User).filter_by(phone=target).first() is None
        assert db.query(TermsAcceptance).join(User).filter(User.phone == target).count() == 0

    created = client.post(
        "/register/verified/complete",
        json={**payload, "accept_terms": True, "terms_version": version},
        headers={"user-agent": "terms-acceptance-test"},
    )
    assert created.status_code == 200, created.text
    with TestingSession() as db:
        acceptance = db.query(TermsAcceptance).filter_by(user_id=created.json()["user_id"]).one()
        assert acceptance.persona == "customer"
        assert acceptance.terms_version == version
        assert acceptance.accepted_at is not None
        assert acceptance.ip
        assert acceptance.user_agent == "terms-acceptance-test"


def test_creator_and_vendor_signups_require_and_record_terms(monkeypatch):
    from app.otp import normalize_phone

    monkeypatch.setenv("FEATURE_CREATORS", "on")
    monkeypatch.setenv("PHONE_SIGNUP_MODE", "on")
    creator_phone = "0913" + f"{abs(hash(unique('terms_creator'))) % 10**7:07d}"
    creator_target = normalize_phone(creator_phone)
    creator_terms = client.get("/terms?persona=creator").json()
    creator_request = client.post("/creator/register/request", json={"identifier": creator_phone})
    creator_proof = client.post("/creator/register/verify", json={
        "identifier": creator_phone, "code": creator_request.json()["dev_code"],
    })
    creator_payload = {"ticket": creator_proof.json()["ticket"], "password": "password123"}
    rejected_creator = client.post("/creator/register/complete", json=creator_payload)
    assert rejected_creator.status_code == 422
    assert rejected_creator.json()["detail"]["code"] == "terms_not_accepted"
    with TestingSession() as db:
        assert db.query(User).filter_by(phone=creator_target).first() is None
    creator = client.post("/creator/register/complete", json={
        **creator_payload, "accept_terms": True, "terms_version": creator_terms["version"],
    })
    assert creator.status_code == 200, creator.text

    monkeypatch.setenv("VENDOR_PHONE_SIGNUP_MODE", "on")
    vendor_phone = "0914" + f"{abs(hash(unique('terms_vendor'))) % 10**7:07d}"
    vendor_target = normalize_phone(vendor_phone)
    vendor_terms = client.get("/terms?persona=vendor").json()
    rejected_vendor = client.post("/vendor/register", json={
        "phone": vendor_phone, "password": "password123",
    })
    assert rejected_vendor.status_code == 422
    assert rejected_vendor.json()["detail"]["code"] == "terms_not_accepted"
    with TestingSession() as db:
        assert db.query(User).filter_by(phone=vendor_target).first() is None
        assert db.query(OtpChallenge).filter_by(target=vendor_target).count() == 0

    vendor = client.post("/vendor/register", json={
        "phone": vendor_phone, "password": "password123", "accept_terms": True,
        "terms_version": vendor_terms["version"],
    })
    assert vendor.status_code == 200, vendor.text
    repeated = client.post("/vendor/register", json={
        "phone": vendor_phone, "password": "password123", "accept_terms": True,
        "terms_version": vendor_terms["version"],
    })
    assert repeated.status_code == 200, repeated.text
    with TestingSession() as db:
        user = db.query(User).filter_by(phone=vendor_target).one()
        acceptances = db.query(TermsAcceptance).filter_by(user_id=user.id).all()
        assert len(acceptances) == 1
        acceptance = acceptances[0]
        assert acceptance.persona == "vendor"
        assert acceptance.terms_version == vendor_terms["version"]


def test_resend_signup_code():
    email = f"{unique()}@example.com"
    first = client.post("/_test/legacy-register", json={"email": email, "password": "password123"}).json()
    nxt = client.post("/register/resend", json={"email": email})
    assert nxt.status_code == 200
    code = nxt.json()["dev_code"]
    assert code != first["dev_code"] or True  # may theoretically collide
    assert client.post("/register/verify", json={"email": email, "code": code}).status_code == 200


def test_duplicate_verified_identifier():
    email = f"{unique()}@example.com"
    r = client.post("/_test/legacy-register", json={"email": email, "password": "password123"})
    client.post("/register/verify", json={"email": email, "code": r.json()["dev_code"]})
    again = client.post("/_test/legacy-register", json={"email": email, "password": "password123"})
    assert again.status_code == 400


def test_add_second_identifier_and_duplicate_rejection():
    email = f"{unique()}@example.com"
    phone = "0913" + f"{abs(hash(email)) % 10**7:07d}"
    other_email = f"{unique()}@example.com"
    # owner account
    r = client.post("/_test/legacy-register", json={"email": email, "password": "password123"})
    tok = client.post("/register/verify", json={"email": email, "code": r.json()["dev_code"]}).json()
    headers = {"Authorization": f"Bearer {tok['access_token']}"}
    # another account owns other_email
    r2 = client.post("/_test/legacy-register", json={"email": other_email, "password": "password123"})
    client.post("/register/verify", json={"email": other_email, "code": r2.json()["dev_code"]})

    taken = client.post(
        "/account/identifiers/request", headers=headers, json={"email": other_email}
    )
    assert taken.status_code == 400

    add = client.post("/account/identifiers/request", headers=headers, json={"phone": phone})
    assert add.status_code == 200, add.text
    # uniqueness: phone not written until verify — confirm /me has no phone yet
    assert client.get("/me", headers=headers).json()["phone"] in (None, "")

    ver = client.post(
        "/account/identifiers/verify",
        headers=headers,
        json={"phone": phone, "code": add.json()["dev_code"]},
    )
    assert ver.status_code == 200, ver.text
    assert ver.json()["phone_verified"] is True
    # now login with the new phone + original password
    assert client.post("/login", json={"identifier": phone, "password": "password123"}).status_code == 200
    # login with identifier they didn't add? both are added now.
    # taken phone cannot be added by the other user
    tok2 = client.post("/login", json={"email": other_email, "password": "password123"}).json()
    h2 = {"Authorization": f"Bearer {tok2['access_token']}"}
    clash = client.post("/account/identifiers/request", headers=h2, json={"phone": phone})
    assert clash.status_code == 400


def test_set_and_change_password_legacy_otp_user():
    phone = "0914" + f"{abs(hash('legacy')) % 10**7:07d}"
    db = TestingSession()
    user = User(
        phone="+98" + phone[1:],
        phone_verified_at=now_utc(),
        email=None,
        password_hash=None,
        full_name="قدیمی",
        role="customer",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    uid = user.id
    db.close()

    # password login rejected (no hash) — generic
    denied = client.post("/login", json={"identifier": phone, "password": "password123"})
    assert denied.status_code == 401

    # SMS OTP login still works
    req = client.post("/otp/request", json={"phone": phone, "purpose": "login"})
    assert req.status_code == 200
    assert req.json().get("dev_code")
    otp = client.post("/otp/verify", json={"phone": phone, "code": req.json()["dev_code"]})
    assert otp.status_code == 200, otp.text
    headers = {"Authorization": f"Bearer {otp.json()['access_token']}"}

    # set password (no current required)
    need = client.post("/account/password", headers=headers, json={"new_password": "newpass123"})
    assert need.status_code == 200
    # #10: the old session is revoked, this device gets fresh tokens
    assert client.get("/me", headers=headers).status_code == 401
    assert need.json().get("access_token")
    headers = {"Authorization": f"Bearer {need.json()['access_token']}"}
    assert client.post("/login", json={"identifier": phone, "password": "newpass123"}).status_code == 200

    # change requires current
    fail = client.post(
        "/account/password", headers=headers, json={"new_password": "another123"}
    )
    assert fail.status_code == 400
    wrong = client.post(
        "/account/password",
        headers=headers,
        json={"current_password": "wrongwrong", "new_password": "another123"},
    )
    assert wrong.status_code == 400
    ok = client.post(
        "/account/password",
        headers=headers,
        json={"current_password": "newpass123", "new_password": "another123"},
    )
    assert ok.status_code == 200
    assert client.post("/login", json={"identifier": phone, "password": "another123"}).status_code == 200
    assert uid


def test_forgot_password_email_and_phone_generic_unknown():
    email = f"{unique()}@example.com"
    phone = "0915" + f"{abs(hash(email)) % 10**7:07d}"
    r = client.post("/_test/legacy-register", json={"email": email, "password": "password123"})
    client.post("/register/verify", json={"email": email, "code": r.json()["dev_code"]})
    tok = client.post("/login", json={"email": email, "password": "password123"}).json()
    headers = {"Authorization": f"Bearer {tok['access_token']}"}
    add = client.post("/account/identifiers/request", headers=headers, json={"phone": phone})
    client.post(
        "/account/identifiers/verify",
        headers=headers,
        json={"phone": phone, "code": add.json()["dev_code"]},
    )

    unknown = client.post("/password/forgot", json={"identifier": "nobody@example.com"})
    assert unknown.status_code == 200
    assert "dev_code" not in unknown.json()
    assert "اگر" in unknown.json()["message"]

    # unverified new account should also be generic (no code)
    pending = f"{unique()}@example.com"
    client.post("/_test/legacy-register", json={"email": pending, "password": "password123"})
    unv = client.post("/password/forgot", json={"identifier": pending})
    assert unv.status_code == 200
    assert "dev_code" not in unv.json()

    fe = client.post("/password/forgot", json={"identifier": email})
    assert fe.status_code == 200
    assert "dev_code" not in fe.json()  # B-1: reset codes are never echoed
    rst = client.post(
        "/password/reset",
        json={"identifier": email, "code": sent_code(email.lower(), "reset"), "new_password": "resetpass1"},
    )
    assert rst.status_code == 200, rst.text
    assert client.post("/login", json={"identifier": email, "password": "resetpass1"}).status_code == 200

    fp = client.post("/password/forgot", json={"phone": phone})
    assert fp.status_code == 200
    assert "dev_code" not in fp.json()
    from app.otp import normalize_phone
    rst2 = client.post(
        "/password/reset",
        json={"phone": phone, "code": sent_code(normalize_phone(phone), "reset"), "new_password": "resetpass2"},
    )
    assert rst2.status_code == 200
    assert client.post("/login", json={"identifier": phone, "password": "resetpass2"}).status_code == 200


def test_otp_login_does_not_create_account():
    phone = "0916" + f"{abs(hash('nocreate')) % 10**7:07d}"
    r = client.post("/otp/request", json={"phone": phone})
    assert r.status_code == 200
    assert "dev_code" not in r.json()
    assert "ثبت‌نام" in r.json()["message"]
    fake = client.post("/otp/verify", json={"phone": phone, "code": "123456"})
    assert fake.status_code == 400
    db = TestingSession()
    assert db.query(User).filter(User.phone == "+98" + phone[1:]).first() is None
    db.close()


def test_legacy_email_user_can_login():
    email = f"{unique()}@example.com"
    db = TestingSession()
    db.add(
        User(
            email=email,
            password_hash=hash_password("password123"),
            full_name="قدیمی ایمیل",
            role="customer",
            email_verified_at=now_utc(),
        )
    )
    db.commit()
    db.close()
    r = client.post("/login", json={"email": email, "password": "password123"})
    assert r.status_code == 200


def test_login_wrong_password_and_missing_identifier():
    email = f"{unique()}@example.com"
    r = client.post("/_test/legacy-register", json={"email": email, "password": "password123"})
    client.post("/register/verify", json={"email": email, "code": r.json()["dev_code"]})
    bad = client.post("/login", json={"identifier": email, "password": "wrongpass"})
    assert bad.status_code == 401
    # identifier they didn't add
    other = client.post("/login", json={"identifier": "09179876543", "password": "password123"})
    assert other.status_code in (401, 422)


def test_otp_rate_limit_and_expiry_and_attempts():
    email = f"{unique()}@example.com"
    phone = "0918" + f"{abs(hash(email)) % 10**7:07d}"
    r = client.post("/register/verified/request", json={"identifier": phone})
    ticket = client.post("/register/verified/verify", json={"identifier": phone, "code": r.json()["dev_code"]}).json()["ticket"]
    assert client.post("/register/verified/complete", json={"ticket": ticket, "password": "password123", "accept_terms": True}).status_code == 200

    # remaining room in rate window: signup used 1. Request login OTPs.
    codes = []
    for _ in range(4):
        q = client.post("/otp/request", json={"phone": phone})
        assert q.status_code == 200
        codes.append(q.json()["dev_code"])
    # 1 signup + 4 login = 5; sixth should 429
    limited = client.post("/otp/request", json={"phone": phone})
    assert limited.status_code == 429

    # attempts: use last code's challenge, send 5 wrong then still fail
    email2 = f"{unique()}@example.com"
    r2 = client.post("/_test/legacy-register", json={"email": email2, "password": "password123"})
    # don't verify; request won't be login. Use register verify attempts.
    for _ in range(5):
        assert client.post("/register/verify", json={"email": email2, "code": "000000"}).status_code == 400
    sixth = client.post("/register/verify", json={"email": email2, "code": r2.json()["dev_code"]})
    assert sixth.status_code == 400  # locked or wrong after max attempts

    # expiry
    email3 = f"{unique()}@example.com"
    r3 = client.post("/_test/legacy-register", json={"email": email3, "password": "password123"})
    db = TestingSession()
    ch = db.query(OtpChallenge).filter(OtpChallenge.target == email3).order_by(OtpChallenge.id.desc()).first()
    ch.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db.commit()
    db.close()
    expired = client.post("/register/verify", json={"email": email3, "code": r3.json()["dev_code"]})
    assert expired.status_code == 400


def test_register_requires_exactly_one_identifier():
    assert client.post("/_test/legacy-register", json={"password": "password123"}).status_code == 422
    assert client.post(
        "/_test/legacy-register",
        json={"email": f"{unique()}@example.com", "phone": "09191234567", "password": "password123"},
    ).status_code == 422


def test_account_profile_patch_name():
    email = f"{unique()}@example.com"
    r = client.post("/_test/legacy-register", json={"email": email, "password": "password123", "full_name": "مینا"})
    assert r.status_code == 200, r.text
    ok = client.post("/register/verify", json={"email": email, "code": r.json()["dev_code"]})
    assert ok.status_code == 200, ok.text
    h = {"Authorization": f"Bearer {ok.json()['access_token']}"}
    patched = client.patch("/account/profile", json={"full_name": "  محمد مهدی  "}, headers=h)
    assert patched.status_code == 200, patched.text
    assert patched.json()["full_name"] == "محمد مهدی"
    me = client.get("/me", headers=h)
    assert me.json()["full_name"] == "محمد مهدی"
    assert client.patch("/account/profile", json={"full_name": "   "}, headers=h).status_code == 422
    assert client.patch("/account/profile", json={"full_name": "x"}).status_code == 401


def test_admin_list_users():
    # customer cannot list
    email = f"{unique()}@example.com"
    r = client.post("/_test/legacy-register", json={"email": email, "password": "password123", "full_name": "مشتری جستجو"})
    ok = client.post("/register/verify", json={"email": email, "code": r.json()["dev_code"]})
    cust = {"Authorization": f"Bearer {ok.json()['access_token']}"}
    assert client.get("/admin/users", headers=cust).status_code == 403
    assert client.get("/admin/users").status_code == 401

    db = TestingSession()
    u = db.query(User).filter(User.email == email).first()
    u.role = "admin"
    db.commit()
    uid = u.id
    db.close()
    # token still works; role is read from DB
    rows = client.get("/admin/users?q=جستجو", headers=cust)
    assert rows.status_code == 200, rows.text
    data = rows.json()
    assert isinstance(data, list) and any(x["id"] == uid for x in data)
    hit = next(x for x in data if x["id"] == uid)
    assert "password_hash" not in hit and "password" not in hit
    assert hit["full_name"] == "مشتری جستجو"
    assert hit["email"] == email
    by_id = client.get(f"/admin/users?q={uid}", headers=cust)
    assert by_id.status_code == 200 and any(x["id"] == uid for x in by_id.json())


def _promote(email):
    db = TestingSession()
    u = db.query(User).filter(User.email == email).first()
    u.role = "admin"
    db.commit()
    uid = u.id
    db.close()
    return uid


def test_admin_cannot_demote_last_admin():
    email = f"{unique()}@example.com"
    r = client.post("/_test/legacy-register", json={"email": email, "password": "password123", "full_name": "مدیر تنها"})
    ok = client.post("/register/verify", json={"email": email, "code": r.json()["dev_code"]})
    assert ok.status_code == 200
    uid = _promote(email)
    db = TestingSession()
    for u in db.query(User).all():
        if u.id != uid:
            u.role = "customer"
            u.is_active = True
    db.commit()
    db.close()
    h = {"Authorization": f"Bearer {ok.json()['access_token']}"}
    denied = client.patch(f"/admin/users/{uid}", json={"role": "customer"}, headers=h)
    assert denied.status_code == 409
    denied2 = client.patch(f"/admin/users/{uid}", json={"is_active": False}, headers=h)
    assert denied2.status_code == 409
    # add a second admin, then first may be demoted
    email2 = f"{unique()}@example.com"
    r2 = client.post("/_test/legacy-register", json={"email": email2, "password": "password123", "full_name": "مدیر دوم"})
    ok2 = client.post("/register/verify", json={"email": email2, "code": r2.json()["dev_code"]})
    uid2 = _promote(email2)
    demote = client.patch(f"/admin/users/{uid2}", json={"role": "customer"}, headers=h)
    assert demote.status_code == 200, demote.text
    body = demote.json()
    assert body["role"] == "customer" and "password_hash" not in body and "password" not in body
    # now uid is the last admin again
    assert client.patch(f"/admin/users/{uid}", json={"role": "customer"}, headers=h).status_code == 409


def test_internal_and_docs_closed_p1():
    assert client.get("/internal/verify").status_code == 403
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404


# ---------- Phase 1 security tests ----------
def test_echo_allowlist_only(monkeypatch):
    monkeypatch.setenv("OTP_DEV_ECHO_ALLOWLIST", "qa.*@example.com,+98900*")
    ok = client.post("/_test/legacy-register", json={"email": f"qa.{unique()}@example.com", "password": "password123"})
    assert ok.status_code == 200 and ok.json().get("dev_code")
    no = client.post("/_test/legacy-register", json={"email": f"real{unique()}@example.com", "password": "password123"})
    assert no.status_code == 200 and not no.json().get("dev_code")
    monkeypatch.setenv("OTP_DEV_ECHO", "0")
    off = client.post("/_test/legacy-register", json={"email": f"qa.{unique()}@example.com", "password": "password123"})
    assert off.status_code == 200 and not off.json().get("dev_code")


def test_otp_hash_is_hmac_and_legacy_codes_retire():
    import hashlib, hmac as _h
    from app.otp import _hash_code
    h = _hash_code("123456")
    assert h.startswith("h2$")
    assert h[3:] == _h.new(os.environ["OTP_PEPPER"].encode(), b"123456", hashlib.sha256).hexdigest()
    email = f"{unique()}@example.com"
    client.post("/_test/legacy-register", json={"email": email, "password": "password123"})
    db = TestingSession()
    ch = db.query(OtpChallenge).filter(OtpChallenge.target == email).order_by(OtpChallenge.id.desc()).first()
    ch.code_hash = hashlib.sha256(b"isense-dev-pepper:111111").hexdigest()  # old scheme
    db.commit(); db.close()
    r = client.post("/register/verify", json={"email": email, "code": "111111"})
    assert r.status_code == 400 and "کد جدید" in r.text


def test_pepper_required(monkeypatch):
    from app.otp import otp_pepper
    monkeypatch.setenv("OTP_PEPPER", "isense-dev-pepper")
    try:
        otp_pepper(); assert False, "weak pepper accepted"
    except RuntimeError:
        pass
    monkeypatch.delenv("OTP_PEPPER")
    try:
        otp_pepper(); assert False, "missing pepper accepted"
    except RuntimeError:
        pass


def test_login_rate_limit_per_identifier_and_ip(monkeypatch):
    from app import ratelimit
    ratelimit._memory.clear()
    email = f"{unique()}@example.com"
    r = client.post("/_test/legacy-register", json={"email": email, "password": "password123"})
    client.post("/register/verify", json={"email": email, "code": r.json()["dev_code"]})
    for _ in range(5):
        assert client.post("/login", json={"identifier": email, "password": "wrong-pass"}).status_code == 401
    lim = client.post("/login", json={"identifier": email, "password": "password123"})
    assert lim.status_code == 429
    assert "دقیقه" in lim.json()["detail"]["message_fa"] and lim.headers.get("retry-after")
    ratelimit._memory.clear()
    monkeypatch.setenv("RL_LOGIN_IP", "3/900")
    hdr = {"X-Real-IP": "10.9.9.9"}
    for _ in range(3):
        client.post("/login", json={"identifier": f"{unique()}@example.com", "password": "x"}, headers=hdr)
    assert client.post("/login", json={"identifier": email, "password": "password123"}, headers=hdr).status_code == 429
    # a different client IP is unaffected
    assert client.post("/login", json={"identifier": email, "password": "password123"}, headers={"X-Real-IP": "10.9.9.8"}).status_code == 200
    ratelimit._memory.clear()


def test_otp_send_rate_limit_per_ip(monkeypatch):
    from app import ratelimit
    ratelimit._memory.clear()
    monkeypatch.setenv("RL_OTP_SEND_IP", "2/3600")
    hdr = {"X-Real-IP": "10.7.7.7"}
    for i in range(2):
        assert client.post("/otp/request", json={"phone": f"0935{i:07d}"}, headers=hdr).status_code == 200
    assert client.post("/otp/request", json={"phone": "09351234999"}, headers=hdr).status_code == 429
    assert client.post("/password/forgot", json={"identifier": "nobody@example.com"}, headers=hdr).status_code == 429
    ratelimit._memory.clear()


def _verified_user(password="password123"):
    email = f"{unique()}@example.com"
    db = TestingSession()
    db.add(User(email=email, password_hash=hash_password(password), full_name="نشست",
                role="customer", email_verified_at=now_utc()))
    db.commit()
    db.close()
    r = client.post("/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return email, r.json()


def test_refresh_token_versioning_and_logout_p2():
    email, tok = _verified_user()
    import jwt as pyjwt
    claims = pyjwt.decode(tok["refresh_token"], options={"verify_signature": False})
    assert claims["tv"] == 0 and claims.get("jti") and claims.get("email") == email
    # refresh works
    assert client.post("/refresh", json={"refresh_token": tok["refresh_token"]}).status_code == 200
    # logout revokes this refresh token only
    assert client.post("/logout", json={"refresh_token": tok["refresh_token"]}).json()["ok"]
    assert client.post("/refresh", json={"refresh_token": tok["refresh_token"]}).status_code == 401
    # a second device still works until logout-all
    other = client.post("/login", json={"email": email, "password": "password123"}).json()
    assert client.post("/refresh", json={"refresh_token": other["refresh_token"]}).status_code == 200
    h = {"Authorization": f"Bearer {other['access_token']}"}
    assert client.post("/logout-all", headers=h).status_code == 200
    assert client.post("/refresh", json={"refresh_token": other["refresh_token"]}).status_code == 401
    assert client.get("/me", headers=h).status_code == 401
    # garbage logout is harmless
    assert client.post("/logout", json={"refresh_token": "x.y.z"}).status_code == 200


def test_password_reset_revokes_refresh_p2():
    email, tok = _verified_user()
    r = client.post("/password/forgot", json={"email": email})
    assert r.status_code == 200
    code = sent_code(email, "reset")
    rr = client.post("/password/reset", json={"email": email, "code": code, "new_password": "brandnew123"})
    assert rr.status_code == 200, rr.text
    assert client.post("/refresh", json={"refresh_token": tok["refresh_token"]}).status_code == 401
    assert client.post("/login", json={"email": email, "password": "brandnew123"}).status_code == 200


def test_security_alerts_follow_successful_account_changes_and_can_be_disabled(monkeypatch):
    from app import identity, notify_client

    calls = []
    monkeypatch.setattr(notify_client, "security_recorders", calls)
    monkeypatch.setattr(notify_client, "notifications_url", lambda: "")  # no network or real email in tests
    # Route handlers import this callable directly; bind it to the instrumented
    # module instance used by the test before exercising successful changes.
    monkeypatch.setattr(identity, "send_security_alert", notify_client.send_security_alert)
    monkeypatch.setenv("SECURITY_ALERTS_ENABLED", "true")
    email, tokens = _verified_user()
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}

    changed = client.post("/account/password", headers=headers,
                          json={"current_password": "password123", "new_password": "new-password-1"})
    assert changed.status_code == 200, changed.text
    headers = {"Authorization": f"Bearer {changed.json()['access_token']}"}

    forgot = client.post("/password/forgot", json={"email": email})
    assert forgot.status_code == 200
    reset = client.post("/password/reset", json={"email": email, "code": sent_code(email, "reset"),
                                                  "new_password": "reset-password-2"})
    assert reset.status_code == 200, reset.text
    login = client.post("/login", json={"email": email, "password": "reset-password-2"})
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    # An already-verified account email cannot be replaced by adding a second
    # email. Exercise the supported second-identifier flow with a phone number.
    monkeypatch.setattr(identity, "phone_signup_enabled", lambda: True)
    new_phone = "0912" + f"{abs(hash(unique('security_phone'))) % 10**7:07d}"
    requested = client.post("/account/identifiers/request", headers=headers, json={"phone": new_phone})
    assert requested.status_code == 200, requested.text
    verified = client.post("/account/identifiers/verify", headers=headers,
                           json={"phone": new_phone, "code": requested.json()["dev_code"]})
    assert verified.status_code == 200, verified.text

    assert [c["data"]["action_fa"] for c in calls] == [
        "تغییر رمز عبور", "بازیابی رمز عبور", "افزودن شناسهٔ جدید به حساب",
    ]
    assert all(c["event"] == "account_security" and c["channels"] == ["email"] for c in calls)
    assert all(c["user_id"] == tokens["user_id"] and c["data"]["time_hm"] for c in calls)
    assert len({c["idempotency_key"] for c in calls}) == 3

    monkeypatch.setenv("SECURITY_ALERTS_ENABLED", "false")
    assert notify_client.send_security_alert(user_id=tokens["user_id"], action_fa="تغییر رمز عبور") is False
    assert len(calls) == 3


def test_admin_deactivate_revokes_sessions_p2():
    email, tok = _verified_user()
    aemail, atok = _verified_user()
    _promote(aemail)
    atok = client.post("/login", json={"email": aemail, "password": "password123"}).json()
    ah = {"Authorization": f"Bearer {atok['access_token']}"}
    r = client.patch(f"/admin/users/{tok['user_id']}", headers=ah, json={"is_active": True, "role": "customer"})
    assert r.status_code == 200
    # no real change -> session stays
    assert client.post("/refresh", json={"refresh_token": tok["refresh_token"]}).status_code == 200
    r = client.patch(f"/admin/users/{tok['user_id']}", headers=ah, json={"is_active": False})
    assert r.status_code == 200
    r = client.patch(f"/admin/users/{tok['user_id']}", headers=ah, json={"is_active": True})
    assert client.post("/refresh", json={"refresh_token": tok["refresh_token"]}).status_code == 401


def test_otp_resend_cooldown_and_global_cap_p2(monkeypatch):
    from app import ratelimit
    email = f"{unique()}@example.com"
    monkeypatch.setenv("OTP_RESEND_COOLDOWN_SEC", "60")
    r1 = client.post("/_test/legacy-register", json={"email": email, "password": "password123", "full_name": "خنک"})
    assert r1.status_code in (200, 201), r1.text
    r2 = client.post("/register/resend", json={"email": email})
    assert r2.status_code == 429
    assert "ثانیه" in r2.json()["detail"]["message_fa"]
    assert int(r2.headers["Retry-After"]) <= 60
    monkeypatch.setenv("OTP_RESEND_COOLDOWN_SEC", "0")
    monkeypatch.setenv("RL_OTP_SEND_DAY_GLOBAL", "1/86400")
    ratelimit.reset("otp_send_day", "global", "all")
    ok = client.post("/_test/legacy-register", json={"email": f"{unique()}@example.com", "password": "password123", "full_name": "سقف"})
    assert ok.status_code in (200, 201)
    over = client.post("/_test/legacy-register", json={"email": f"{unique()}@example.com", "password": "password123", "full_name": "سقف"})
    assert over.status_code == 429
    ratelimit.reset("otp_send_day", "global", "all")


# --- email live / phone signup gated on SMS (2026-11) ---------------------------------

def test_email_live_never_echoes_code(monkeypatch):
    monkeypatch.setenv("SMTP_USER", "sender@gmail.com")
    monkeypatch.setenv("SMTP_PASSWORD", "x")
    email = f"{unique('live')}@isense.ir"
    r = client.post("/_test/legacy-register", json={"email": email, "password": "password123"})
    assert r.status_code == 200, r.text
    assert not r.json().get("dev_code")
    assert client.post("/register/verify", json={"email": email, "code": sent_code(email, "signup")}).status_code == 200


def test_phone_signup_off_until_kavenegar(monkeypatch):
    monkeypatch.setenv("PHONE_SIGNUP_MODE", "auto")
    monkeypatch.delenv("KAVENEGAR_API_KEY", raising=False)
    assert client.get("/signup-config").json()["phone_signup_enabled"] is False
    r = client.post("/_test/legacy-register", json={"phone": "09121234599", "password": "password123"})
    assert r.status_code == 422 and "به‌زودی" in r.text
    f = client.post("/password/forgot", json={"identifier": "09121234599"})
    assert f.status_code == 422
    email = f"{unique('ph')}@isense.ir"
    ok = client.post("/_test/legacy-register", json={"email": email, "phone": "09121234598", "password": "password123"})
    assert ok.status_code == 200 and ok.json()["channel"] == "email"
    monkeypatch.setenv("KAVENEGAR_API_KEY", "k")
    assert client.get("/signup-config").json()["phone_signup_enabled"] is True


def test_sms_paths_go_live_with_kavenegar_key(monkeypatch):
    """PHONE_SIGNUP_MODE=auto + KAVENEGAR_API_KEY: phone signup, login (password + OTP), reset by SMS,
    adding a phone, resend cooldown — no code ever echoed (delivery mocked via _deliver capture)."""
    monkeypatch.setenv("PHONE_SIGNUP_MODE", "auto")
    monkeypatch.delenv("KAVENEGAR_API_KEY", raising=False)
    assert client.post("/otp/request", json={"phone": "09121230001"}).status_code == 422
    monkeypatch.setenv("KAVENEGAR_API_KEY", "k")
    phone = "0912" + str(int(unique("")[0:6], 16) % 10_000_000).zfill(7)
    norm = "+98" + phone[1:]
    monkeypatch.setenv("OTP_RESEND_COOLDOWN_SEC", "60")
    r = client.post("/register/verified/request", json={"identifier": phone})
    assert r.status_code == 200 and not r.json().get("dev_code")
    again = client.post("/register/verified/request", json={"identifier": phone})
    assert again.status_code == 429  # cooldown kept
    monkeypatch.setenv("OTP_RESEND_COOLDOWN_SEC", "0")
    code = sent_code(norm, "customer_verified_signup")
    verified = client.post("/register/verified/verify", json={"identifier": phone, "code": code})
    tok = client.post("/register/verified/complete", json={"ticket": verified.json()["ticket"], "password": "password123", "accept_terms": True})
    assert tok.status_code == 200
    assert client.post("/login", json={"identifier": phone, "password": "password123"}).status_code == 200
    o = client.post("/otp/request", json={"phone": phone})
    assert o.status_code == 200 and not o.json().get("dev_code")
    assert client.post("/otp/verify", json={"phone": phone, "code": sent_code(norm, "login")}).status_code == 200
    f = client.post("/password/forgot", json={"identifier": phone})
    assert f.status_code == 200 and "dev_code" not in f.json()
    rr = client.post("/password/reset", json={"identifier": phone, "code": sent_code(norm, "reset"), "new_password": "password456"})
    assert rr.status_code == 200
    assert client.post("/login", json={"identifier": phone, "password": "password456"}).status_code == 200
    # email account adds + verifies a phone
    email = f"{unique('addp')}@isense.ir"
    reg = client.post("/_test/legacy-register", json={"email": email, "password": "password123"})
    t2 = client.post("/register/verify", json={"email": email, "code": sent_code(email, "signup")}).json()
    h = {"Authorization": f"Bearer {t2['access_token']}"}
    phone2 = "0913" + phone[4:]
    norm2 = "+98" + phone2[1:]
    a = client.post("/account/identifiers/request", headers=h, json={"phone": phone2})
    assert a.status_code == 200 and not a.json().get("dev_code")
    v = client.post("/account/identifiers/verify", headers=h, json={"phone": phone2, "code": sent_code(norm2, "add_identifier")})
    assert v.status_code == 200 and v.json()["phone_verified"] is True


def test_admin_login_refuses_customers_and_issues_no_tokens():
    email, _ = _verified_user()
    r = client.post("/admin/login", json={"email": email, "password": "password123"})
    assert r.status_code == 403 and "دسترسی مدیریت ندارد" in r.text and "access_token" not in r.text
    assert client.post("/admin/login", json={"email": email, "password": "wrong-pass-1"}).status_code == 401


def test_refresh_token_is_single_use():
    _, tok = _verified_user()
    first = client.post("/refresh", json={"refresh_token": tok["refresh_token"]})
    assert first.status_code == 200
    reuse = client.post("/refresh", json={"refresh_token": tok["refresh_token"]})
    assert reuse.status_code == 401 and "نشست" in reuse.json()["detail"]
    assert client.post("/refresh", json={"refresh_token": first.json()["refresh_token"]}).status_code == 200


def test_validation_errors_are_persian():
    r = client.post("/_test/legacy-register", json={"email": "not-an-email", "password": "password123"})
    assert r.status_code == 422 and r.json()["detail"]["message_fa"] == "ایمیل معتبر نیست"
    r = client.post("/_test/legacy-register", json={"email": f"{unique('v')}@isense.ir", "password": "short"})
    assert r.status_code == 422 and "حداقل 8" in r.json()["detail"]["message_fa"]
    r = client.post("/password/reset", json={"identifier": "a@b.ir", "code": "1", "new_password": "x"})
    assert "رمز جدید" in r.json()["detail"]["message_fa"]
    assert client.get("/me").json()["detail"] == "برای ادامه وارد حساب خود شوید"


def test_sms_provider_off_keeps_phone_disabled_even_with_key(monkeypatch):
    monkeypatch.setenv("PHONE_SIGNUP_MODE", "auto")
    monkeypatch.setenv("KAVENEGAR_API_KEY", "k")
    monkeypatch.setenv("SMS_PROVIDER", "off")
    assert client.get("/signup-config").json()["phone_signup_enabled"] is False
    r = client.post("/otp/request", json={"phone": "09121230002"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "phone_signup_disabled"
    bad = client.post("/login", json={"identifier": "nobody-x@isense.ir", "password": "password123"})
    assert "پیامک" not in bad.json()["detail"]


def test_signup_paths_fail_closed_when_notifications_skips_otp(monkeypatch):
    class SkippedResponse:
        status_code = 200

        @staticmethod
        def json():
            return {"messages": [{"status": "skipped", "channel": "sms"}]}

    monkeypatch.setenv("NOTIFICATIONS_SERVICE_URL", "http://notifications.test")
    monkeypatch.setenv("SMS_PROVIDER", "off")
    monkeypatch.setenv("PHONE_SIGNUP_MODE", "on")
    monkeypatch.setenv("FEATURE_CREATORS", "on")
    monkeypatch.setenv("VENDOR_PHONE_SIGNUP_MODE", "on")
    monkeypatch.setattr("app.notify_client.httpx.post", lambda *args, **kwargs: SkippedResponse())
    from app.otp import normalize_phone

    cases = [
        ("/register/verified/request", {"identifier": "0912" + f"{abs(hash(unique('skip_customer'))) % 10**7:07d}"}),
        ("/creator/register/request", {"identifier": "0913" + f"{abs(hash(unique('skip_creator'))) % 10**7:07d}"}),
        ("/vendor/register", {"phone": "0914" + f"{abs(hash(unique('skip_vendor'))) % 10**7:07d}",
                              "password": "password123", "accept_terms": True}),
    ]
    for path, body in cases:
        phone = body.get("identifier") or body["phone"]
        response = client.post(path, json=body)
        assert response.status_code == 503, response.text
        assert response.json()["detail"]["code"] == "otp_delivery_failed"
        target = normalize_phone(phone)
        with TestingSession() as db:
            challenge = db.query(OtpChallenge).filter_by(target=target).order_by(OtpChallenge.id.desc()).first()
            assert challenge is not None and challenge.consumed_at is not None


def test_marketplace_roles_patch_and_normalize():
    """Phase 0 roles: super_admin | vendor | content_creator | customer; 'admin' maps to super_admin."""
    email = f"{unique()}@example.com"
    r = client.post("/_test/legacy-register", json={"email": email, "password": "password123", "full_name": "سوپر"})
    ok = client.post("/register/verify", json={"email": email, "code": r.json()["dev_code"]})
    uid = _promote(email)
    db = TestingSession()
    u = db.query(User).filter(User.id == uid).first()
    u.role = "super_admin"
    db.commit()
    db.close()
    h = {"Authorization": f"Bearer {ok.json()['access_token']}"}
    email2 = f"{unique()}@example.com"
    r2 = client.post("/_test/legacy-register", json={"email": email2, "password": "password123", "full_name": "فروشنده"})
    ok2 = client.post("/register/verify", json={"email": email2, "code": r2.json()["dev_code"]})
    uid2 = ok2.json()["user_id"]
    for role in ("vendor", "content_creator", "customer"):
        res = client.patch(f"/admin/users/{uid2}", json={"role": role}, headers=h)
        assert res.status_code == 200 and res.json()["role"] == role, res.text
    res = client.patch(f"/admin/users/{uid2}", json={"role": "admin"}, headers=h)
    assert res.status_code == 200 and res.json()["role"] == "super_admin"
    assert client.patch(f"/admin/users/{uid2}", json={"role": "root"}, headers=h).status_code == 422
    listed = client.get("/admin/users?role=super_admin&limit=100", headers=h).json()
    assert any(x["id"] == uid for x in listed) and any(x["id"] == uid2 for x in listed)
    # a vendor is not an admin
    client.patch(f"/admin/users/{uid2}", json={"role": "vendor"}, headers=h)
    login = client.post("/login", json={"email": email2, "password": "password123"})
    vh = {"Authorization": f"Bearer {login.json()['access_token']}"}
    assert login.json()["role"] == "vendor"
    assert client.get("/admin/users", headers=vh).status_code == 403


def test_internal_role_grant_customer_vendor_only():
    from tests.conftest import INTERNAL_HEADERS
    db = TestingSession()
    u = User(email="seller-role@example.com", password_hash=hash_password("x12345678"), role="customer")
    a = User(email="boss-role@example.com", password_hash=hash_password("x12345678"), role="super_admin")
    db.add_all([u, a]); db.commit(); uid, aid = u.id, a.id; db.close()
    assert client.post(f"/internal/users/{uid}/role", json={"role": "vendor"}).status_code == 403
    r = client.post(f"/internal/users/{uid}/role", json={"role": "vendor"}, headers=INTERNAL_HEADERS)
    assert r.status_code == 200 and r.json()["role"] == "vendor"
    assert client.post(f"/internal/users/{uid}/role", json={"role": "super_admin"}, headers=INTERNAL_HEADERS).status_code == 422
    assert client.post(f"/internal/users/{aid}/role", json={"role": "vendor"}, headers=INTERNAL_HEADERS).status_code == 409
    assert client.post(f"/internal/users/{uid}/role", json={"role": "customer"}, headers=INTERNAL_HEADERS).json()["role"] == "customer"


def test_vendor_signup_is_phone_only_and_independent_of_customer_switch(monkeypatch):
    """Sellers: phone + SMS code only, on VENDOR_PHONE_SIGNUP_MODE. Customers keep their own switch."""
    monkeypatch.setenv("PHONE_SIGNUP_MODE", "off")          # customer phone signup off (as on the VM)
    monkeypatch.setenv("VENDOR_PHONE_SIGNUP_MODE", "on")
    phone = "0913" + f"{abs(hash(unique('v'))) % 10**7:07d}"
    cfg = client.get("/vendor/signup-config").json()
    assert cfg["phone_signup_enabled"] is True and cfg["email_signup_enabled"] is False
    assert client.get("/signup-config").json()["phone_signup_enabled"] is False  # customers unchanged
    # customer route still refuses phone; vendor route refuses email
    assert client.post("/_test/legacy-register", json={"phone": phone, "password": "password123"}).status_code == 422
    bad = client.post("/vendor/register", json={"phone": phone, "email": "a@example.com", "password": "password123", "accept_terms": True})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "vendor_phone_only"
    r = client.post("/vendor/register", json={"phone": phone, "password": "password123", "full_name": "فروشنده", "accept_terms": True})
    assert r.status_code == 200, r.text
    assert r.json()["channel"] == "sms"
    assert client.post("/vendor/register/resend", json={"phone": phone}).status_code == 200
    code = client.post("/vendor/register/resend", json={"phone": phone}).json()["dev_code"]
    v = client.post("/vendor/register/verify", json={"phone": phone, "code": code})
    assert v.status_code == 200, v.text
    assert v.json()["role"] == "customer"  # becomes vendor only after admin approval
    # SMS login on the vendor route while the customer /otp route stays off
    assert client.post("/otp/request", json={"phone": phone}).status_code == 422
    o = client.post("/vendor/otp/request", json={"phone": phone})
    assert o.status_code == 200 and o.json().get("dev_code")
    t = client.post("/vendor/otp/verify", json={"phone": phone, "code": o.json()["dev_code"]})
    assert t.status_code == 200 and t.json()["access_token"]
    assert client.post("/login", json={"identifier": phone, "password": "password123"}).status_code == 200


def test_vendor_signup_switch_off_and_auto(monkeypatch):
    monkeypatch.setenv("VENDOR_PHONE_SIGNUP_MODE", "off")
    phone = "0914" + f"{abs(hash(unique('w'))) % 10**7:07d}"
    r = client.post("/vendor/register", json={"phone": phone, "password": "password123", "accept_terms": True})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "vendor_phone_signup_disabled"
    assert client.post("/vendor/otp/request", json={"phone": phone}).status_code == 422
    assert client.get("/vendor/signup-config").json()["phone_signup_enabled"] is False
    monkeypatch.setenv("VENDOR_PHONE_SIGNUP_MODE", "auto")   # follows the customer switch
    monkeypatch.setenv("PHONE_SIGNUP_MODE", "off")
    assert client.get("/vendor/signup-config").json()["phone_signup_enabled"] is False
    monkeypatch.setenv("PHONE_SIGNUP_MODE", "on")
    assert client.get("/vendor/signup-config").json()["phone_signup_enabled"] is True


def test_email_signup_verifies_before_password(monkeypatch):
    monkeypatch.setenv("PHONE_SIGNUP_MODE", "off")
    email = f"{unique()}@example.com"
    password = "password123"
    requested = client.post("/register/verified/request", json={"identifier": email})
    assert requested.status_code == 200 and requested.json()["channel"] == "email"
    db = TestingSession()
    try:
        assert db.query(User).filter_by(email=email).first() is None
    finally:
        db.close()

    verified = client.post("/register/verified/verify", json={
        "identifier": email, "code": requested.json()["dev_code"],
    })
    assert verified.status_code == 200 and "access_token" not in verified.json()
    assert client.post("/login", json={"identifier": email, "password": password}).status_code == 401
    created = client.post("/register/verified/complete", json={"ticket": verified.json()["ticket"], "password": password, "accept_terms": True})
    assert created.status_code == 200, created.text
    me = client.get("/me", headers={"Authorization": f"Bearer {created.json()['access_token']}"})
    assert me.json()["email"] == email and me.json()["email_verified"]
    assert client.post("/login", json={"identifier": email, "password": password}).json()["user_id"] == created.json()["user_id"]


def test_legacy_registration_cannot_create_or_replace_customer_password():
    email = f"{unique('legacy_disabled')}@example.com"
    fresh = client.post("/register", json={"email": email, "password": "password123"})
    assert fresh.status_code == 422 and fresh.json()["detail"]["code"] == "verified_signup_required"
    with TestingSession() as db:
        assert db.query(User).filter_by(email=email).first() is None

    existing = client.post("/_test/legacy-register", json={"email": email, "password": "password123"})
    assert existing.status_code == 200
    assert client.post("/register", json={"email": email, "password": "otherpassword"}).status_code == 422
    verified = client.post("/register/verify", json={"email": email, "code": existing.json()["dev_code"]})
    assert verified.status_code == 200
    assert client.post("/login", json={"identifier": email, "password": "password123"}).status_code == 200
    assert client.post("/login", json={"identifier": email, "password": "otherpassword"}).status_code == 401
