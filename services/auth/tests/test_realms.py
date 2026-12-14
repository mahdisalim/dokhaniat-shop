import pytest
from fastapi import HTTPException
from starlette.requests import Request
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import settings
from app.db import Base
from app import identity
from app.models import User
from app.schemas import LoginIn, RegisterIn, VerifyIn
from app.realm import route_allowed, role_matches_realm
from app.security import create_token, decode_token


def test_realm_route_allowlists_keep_registration_on_the_intended_host():
    assert route_allowed("customer", "/register/verified/request")
    assert not route_allowed("creator", "/register/verified/request")
    assert route_allowed("creator", "/creator/register/request")
    assert not route_allowed("seller", "/creator/register/request")
    assert not route_allowed("customer", "/vendor/register")
    assert route_allowed("seller", "/vendor/register")
    assert not route_allowed("admin", "/register")
    assert route_allowed("admin", "/login")


def test_role_and_token_are_bound_to_issuer_realm(monkeypatch):
    monkeypatch.setattr(settings, "auth_realm", "customer")
    monkeypatch.setattr(settings, "jwt_secret", "customer-test-secret-material-0123456789")
    token = create_token("7", "customer")
    claims = decode_token(token)
    assert claims["realm"] == "customer"
    assert claims["iss"].endswith("/customer")
    assert role_matches_realm("customer")
    assert not role_matches_realm("content_creator")

    monkeypatch.setattr(settings, "auth_realm", "creator")
    monkeypatch.setattr(settings, "jwt_secret", "creator-test-secret-material-0123456789")
    with pytest.raises(HTTPException):
        decode_token(token)
    with pytest.raises(ValueError):
        create_token("7", "customer")


def test_customer_creator_and_seller_can_register_same_phone_in_separate_stores(monkeypatch):
    monkeypatch.setenv("OTP_PEPPER", "realm-test-pepper-0123456789")
    monkeypatch.setenv("OTP_DEV_ECHO", "1")
    monkeypatch.setenv("OTP_DEV_ECHO_ALLOWLIST", "*")
    monkeypatch.setenv("REDIS_URL", "memory://")
    real_issue_otp = identity.issue_otp
    monkeypatch.setattr(identity, "issue_otp", lambda db, **kw: real_issue_otp(db, **kw, send=False))
    request = Request({
        "type": "http", "http_version": "1.1", "method": "POST", "scheme": "http",
        "path": "/register", "raw_path": b"/register", "query_string": b"",
        "headers": [], "client": ("127.0.0.1", 1234), "server": ("test", 80),
    })
    phone = "+989120001234"
    access_tokens = {}

    for realm, expected_role in (
        ("customer", "customer"),
        ("creator", "content_creator"),
        ("seller", "vendor"),
    ):
        engine = create_engine(
            "sqlite+pysqlite:///:memory:",
            connect_args={"check_same_thread": False}, poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=engine)
        session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
        with session_factory() as db:
            monkeypatch.setattr(settings, "auth_realm", realm)
            monkeypatch.setattr(settings, "jwt_secret", f"{realm}-test-secret-material-0123456789")
            pending = identity.register_core(
                RegisterIn(phone=phone, password="test-password-123", full_name=realm),
                request, db, phone_enabled=True,
            )
            verified = identity.register_verify(
                VerifyIn(phone=phone, code=pending.dev_code), request, db,
            )
            assert verified.role == expected_role
            assert verified.user_id == 1
            access_tokens[realm] = verified.access_token
            assert decode_token(verified.access_token)["realm"] == realm
            logged_in = identity.login(
                LoginIn(identifier=phone, password="test-password-123"), request, db,
            )
            assert logged_in.user_id == verified.user_id
            assert db.query(User).filter(User.phone == phone).count() == 1
        engine.dispose()

    monkeypatch.setattr(settings, "auth_realm", "creator")
    monkeypatch.setattr(settings, "jwt_secret", "creator-test-secret-material-0123456789")
    with pytest.raises(HTTPException):
        decode_token(access_tokens["customer"])

