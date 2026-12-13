from fastapi.testclient import TestClient

from app.config import settings
from app.db import get_db
from app.main import app
from test_admin import token


def test_vendor_affiliate_bonus_admin_and_internal_routes(db, monkeypatch):
    monkeypatch.setattr(settings, "internal_api_token", "test-internal")

    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    admin_headers = {"Authorization": f"Bearer {token()}"}
    internal_headers = {"X-Internal-Token": "test-internal"}

    try:
        with TestClient(app) as client:
            created = client.post("/admin/club/vendors/9/affiliate-bonus", headers=admin_headers, json={
                "scope": "all", "scope_id": None, "extra_bp": 250, "active": False,
            })
            assert created.status_code == 200, created.text
            bonus_id = created.json()["id"]

            listed = client.get("/admin/club/vendor-affiliate-bonus", headers=admin_headers)
            assert listed.status_code == 200, listed.text
            assert any(row["id"] == bonus_id for row in listed.json())
            filtered = client.get("/admin/club/vendor-affiliate-bonus?vendor_id=9", headers=admin_headers)
            assert filtered.status_code == 200, filtered.text
            assert [row["id"] for row in filtered.json()] == [bonus_id]

            patched = client.patch(
                f"/admin/club/vendors/9/affiliate-bonus/{bonus_id}",
                headers=admin_headers,
                json={"scope": "all", "scope_id": None, "extra_bp": 400, "active": False},
            )
            assert patched.status_code == 200, patched.text
            assert patched.json()["extra_bp"] == 400

            internal_create = client.put(
                "/internal/club/vendors/9/affiliate-bonus",
                headers=internal_headers,
                json={"scope": "product", "scope_id": 123, "extra_bp": 500, "active": False},
            )
            assert internal_create.status_code == 200, internal_create.text
            internal_update = client.put(
                "/internal/club/vendors/9/affiliate-bonus",
                headers=internal_headers,
                json={"scope": "product", "scope_id": 123, "extra_bp": 750, "active": False},
            )
            assert internal_update.status_code == 200, internal_update.text
            assert internal_update.json()["id"] == internal_create.json()["id"]
            assert internal_update.json()["extra_bp"] == 750

            invalid = client.post("/admin/club/vendors/9/affiliate-bonus", headers=admin_headers, json={
                "scope": "category", "scope_id": None, "extra_bp": 100, "active": False,
            })
            assert invalid.status_code == 422, invalid.text
            assert invalid.json()["detail"]["code"] == "invalid_vendor_affiliate_bonus"
    finally:
        app.dependency_overrides.pop(get_db, None)
