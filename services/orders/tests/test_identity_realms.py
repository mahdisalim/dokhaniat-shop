from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db import Base
from app.models import Address, Cart
from app.realm_jwt import AUDIENCE, ISSUER_PREFIX
from app.security import get_auth_payload


def _token(realm: str, role: str, secret: str) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode({
        "sub": "1",
        "realm": realm,
        "iss": ISSUER_PREFIX + realm,
        "aud": AUDIENCE,
        "role": role,
        "type": "access",
        "iat": now,
        "exp": now + timedelta(minutes=5),
    }, secret, algorithm="HS256")


def test_customer_order_api_rejects_creator_token_with_same_subject(monkeypatch):
    monkeypatch.setenv("JWT_REALM_STRICT", "1")
    monkeypatch.setenv("JWT_SECRET_CUSTOMER", "customer-test-secret-material-0123456789")
    monkeypatch.setenv("JWT_SECRET_CREATOR", "creator-test-secret-material-0123456789")
    monkeypatch.setenv("JWT_SECRET_SELLER", "seller-test-secret-material-0123456789")
    monkeypatch.setenv("JWT_SECRET_ADMIN", "admin-test-secret-material-0123456789")

    customer = HTTPAuthorizationCredentials(
        scheme="Bearer", credentials=_token("customer", "customer", "customer-test-secret-material-0123456789")
    )
    creator = HTTPAuthorizationCredentials(
        scheme="Bearer", credentials=_token("creator", "content_creator", "creator-test-secret-material-0123456789")
    )
    assert get_auth_payload(customer)["sub"] == "1"
    with pytest.raises(HTTPException) as exc:
        get_auth_payload(creator)
    assert exc.value.status_code == 403


def test_cart_and_address_owner_keys_include_realm():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(bind=engine)
    try:
        with Session(engine) as db:
            db.add_all([
                Cart(user_id=1, user_realm="customer", channel="retail"),
                Cart(user_id=1, user_realm="creator", channel="retail"),
                Address(user_id=1, user_realm="customer", label="customer"),
                Address(user_id=1, user_realm="creator", label="creator"),
            ])
            db.commit()
            assert db.query(Cart).filter_by(user_id=1, user_realm="customer", channel="retail").count() == 1
            assert db.query(Cart).filter_by(user_id=1, user_realm="creator", channel="retail").count() == 1
            assert db.query(Address).filter_by(user_id=1, user_realm="customer").one().label == "customer"
            assert db.query(Address).filter_by(user_id=1, user_realm="creator").one().label == "creator"
    finally:
        engine.dispose()
