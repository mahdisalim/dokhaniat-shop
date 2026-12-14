from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.admin_directory import call_realm
from app.config import settings
from app.db import Base, get_db
from app.internal_auth import HEADER
from app.main import app
from app.models import User


def test_internal_directory_is_realm_typed_and_role_changes_revoke_sessions(monkeypatch):
    monkeypatch.setattr(settings, "auth_realm", "creator")
    monkeypatch.setattr(settings, "admin_directory_token", "admin-directory-test-token")
    monkeypatch.setenv("INTERNAL_API_TOKEN", "directory-test-token")
    engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def test_db():
        with session_factory() as db:
            yield db

    with session_factory() as db:
        creator = User(id=1, email="creator@example.test", role="content_creator", created_at=datetime.now(timezone.utc))
        db.add(creator)
        db.commit()

    monkeypatch.setitem(app.dependency_overrides, get_db, test_db)
    client = TestClient(app)
    try:
        assert client.get("/internal/admin/users").status_code == 403
        headers = {HEADER: "directory-test-token"}
        assert client.get("/internal/admin/users", headers=headers).status_code == 403
        headers["X-Admin-Directory-Token"] = "admin-directory-test-token"
        listed = client.get("/internal/admin/users", headers=headers)
        assert listed.status_code == 200
        assert listed.json()["realm"] == "creator"
        assert [row["email"] for row in listed.json()["items"]] == ["creator@example.test"]
        assert listed.json()["items"][0]["created_at"]

        wrong_realm_role = client.patch("/internal/admin/users/1", headers=headers, json={"role": "customer"})
        assert wrong_realm_role.status_code == 422
        disabled = client.patch("/internal/admin/users/1", headers=headers, json={"is_active": False})
        assert disabled.status_code == 200 and disabled.json()["realm"] == "creator"
        with session_factory() as db:
            row = db.get(User, 1)
            assert row.role == "content_creator" and not row.is_active and row.token_version == 1
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def test_admin_directory_client_targets_selected_realm_and_internal_token(monkeypatch):
    monkeypatch.setattr(settings, "auth_realm", "admin")
    monkeypatch.setattr(settings, "customer_auth_service_url", "http://customer-auth.test")
    monkeypatch.setattr(settings, "admin_directory_token", "admin-directory-test-token")
    monkeypatch.setenv("INTERNAL_API_TOKEN", "directory-proxy-test-token")
    seen = {}

    class FakeResponse:
        is_error = False

        @staticmethod
        def json():
            return {"realm": "customer", "items": [], "total": 0, "next": None}

    def fake_request(method, url, **kwargs):
        seen.update(method=method, url=url, **kwargs)
        return FakeResponse()

    monkeypatch.setattr("app.admin_directory.httpx.request", fake_request)
    result = call_realm("customer", "GET", "/internal/admin/users", params={
        "limit": 10, "q": None, "role": None, "before_id": None,
    })
    assert result["realm"] == "customer"
    assert seen["url"] == "http://customer-auth.test/internal/admin/users"
    assert seen["headers"][HEADER] == "directory-proxy-test-token"
    assert seen["headers"]["X-Admin-Directory-Token"] == "admin-directory-test-token"
    assert seen["params"] == {"limit": 10}
