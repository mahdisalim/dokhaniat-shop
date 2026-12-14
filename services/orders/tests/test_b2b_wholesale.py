from datetime import date, timedelta
import os
os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "test-secret")

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import b2b, b2b_files
from app.b2b_models import BusinessAudit, BusinessProfile, WholesaleAccessHistory
from app.db import Base, get_db
from app.main import app
from app.security import get_any_auth_payload, get_auth_payload


def test_private_profiles_and_seller_specific_access(monkeypatch, tmp_path):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, autoflush=False)

    def test_db():
        with session() as db:
            yield db

    actor = {"sub": "101", "role": "customer"}
    monkeypatch.setitem(app.dependency_overrides, get_db, test_db)
    monkeypatch.setitem(app.dependency_overrides, get_auth_payload, lambda: actor)
    monkeypatch.setitem(app.dependency_overrides, get_any_auth_payload, lambda: actor)
    monkeypatch.setattr(b2b.settings, "feature_wholesale", True)
    monkeypatch.setattr(b2b.settings, "b2b_business_types_json", '[{"code":"shop"}]')
    monkeypatch.setattr(b2b.settings, "b2b_doc_types_json", '[{"code":"license"},{"code":"other"}]')
    monkeypatch.setattr(b2b.settings, "b2b_data_key", Fernet.generate_key().decode())
    monkeypatch.setattr(b2b.settings, "b2b_doc_max_mb", 1)
    monkeypatch.setattr(b2b.settings, "b2b_media_dir", str(tmp_path))
    monkeypatch.setattr(b2b, "upstream", lambda *_: {"phone": "09123456789", "phone_verified": True, "is_active": True})
    monkeypatch.setenv("INTERNAL_API_TOKEN", "test-b2b-only")
    policies = {
        vendor_id: {"status": "active", "wholesale_suspended": False,
                    "wholesale_required_docs": ["license"] if vendor_id == 7 else []}
        for vendor_id in (7, 8)
    }
    monkeypatch.setattr(b2b, "seller_policy", policies.__getitem__)
    monkeypatch.setattr(b2b_files, "seller_policy", policies.__getitem__)
    client = TestClient(app)
    internal = {"X-Internal-Token": "test-b2b-only"}

    profile_body = {"business_name": "آزمون", "business_type": "shop", "city": "تهران",
                    "address": "نشانی آزمون", "consent": True, "national_id": "1234567891"}
    profile = client.put("/b2b/me", json=profile_body)
    assert profile.status_code == 200
    assert profile.json()["national_id_last4"] == "7891"

    pending = client.post("/wholesale/access", json={"vendor_id": 7})
    assert pending.status_code == 422 and pending.json()["detail"]["kinds"] == ["license"]
    forged = client.post("/b2b/me/documents", data={"kind": "license"},
                         files={"file": ("wrong.pdf", b"<script>bad</script>", "application/pdf")})
    assert forged.status_code == 422
    oversized = client.post("/b2b/me/documents", data={"kind": "license"},
                            files={"file": ("big.pdf", b"%PDF-" + b"x" * 1048576, "application/pdf")})
    assert oversized.status_code == 413
    ids = {}
    for kind in ("license", "other"):
        document = client.post("/b2b/me/documents", data={"kind": kind},
                               files={"file": ("doc.pdf", b"%PDF-dev-fixture", "application/pdf")})
        assert document.status_code == 201
        ids[kind] = document.json()["id"]

    requested = client.post("/wholesale/access", json={"vendor_id": 7, "note": "آزمون"}).json()
    expires = date(2027, 3, 23)
    with session() as db:
        db.scalar(select(BusinessProfile)).license_expires_at = expires
        db.commit()
        assert b2b.update_license_reminders(db, expires - timedelta(days=31)) == 0
        for days in (30, 7, 1):
            assert b2b.update_license_reminders(db, expires - timedelta(days=days)) == 1
            assert b2b.update_license_reminders(db, expires - timedelta(days=days)) == 0
    notices = client.get("/b2b/me/notifications").json()
    assert sorted(row["days"] for row in notices if row["status"] == "b2b_license_expiring") == [1, 7, 30]
    access_id = requested["id"]
    decision = f"/internal/wholesale-access/{access_id}/decision"
    details = f"/internal/wholesale-access/{access_id}"
    assert client.get(details, params={"vendor_id": 7}).status_code == 403
    assert client.get(details, params={"vendor_id": 8}, headers=internal).status_code == 404
    assert client.post(decision, json={"vendor_id": 8, "actor_user_id": 70, "action": "approve"},
                       headers=internal).status_code == 404
    assert client.post(decision, json={"vendor_id": 7, "actor_user_id": 70, "action": "reject"},
                       headers=internal).status_code == 422
    approved = client.post(decision, headers=internal, json={"vendor_id": 7, "actor_user_id": 70, "action": "approve"})
    assert approved.status_code == 200 and approved.json()["status"] == "approved"
    assert client.get("/wholesale/access?vendor_ids=8").json()["items"] == []
    assert client.put("/b2b/me", json={**profile_body, "city": "شیراز"}).status_code == 200
    vendor = client.get(details, params={"vendor_id": 7}, headers=internal).json()
    assert vendor["profile_updated"] and vendor["status"] == "approved"
    assert [doc["kind"] for doc in vendor["documents"]] == ["license"]
    for kind, expected in (("license", 200), ("other", 404)):
        response = client.get(f"{details}/documents/{ids[kind]}/file", headers=internal,
                              params={"vendor_id": 7, "actor_user_id": 70})
        assert response.status_code == expected, response.text
        if expected == 200:
            assert response.headers["cache-control"] == "private, no-store"
    actor.update(sub="102")
    assert client.get(f"/b2b/me/documents/{ids['license']}/file").status_code == 404

    actor.update(sub="1", role="super_admin")
    admin = f"/admin/wholesale/profiles/{profile.json()['id']}"
    revealed = client.post(admin + "/reveal", json={"reason": "آزمون"})
    assert revealed.json()["national_id"] == profile_body["national_id"]
    assert client.post(admin + "/approve", json={"reason": "آزمون"}).status_code == 404
    assert client.post(admin + "/block", json={"reason": "آزمون"}).status_code == 200
    actor.update(sub="101", role="customer")
    blocked = client.post("/wholesale/access", json={"vendor_id": 8})
    assert blocked.status_code == 403 and blocked.json()["detail"]["code"] == "wholesale_blocked"
    actor.update(sub="1", role="super_admin")
    assert client.post(admin + "/unblock", json={"reason": "آزمون"}).status_code == 200
    actor.update(sub="101", role="customer")
    policies[8]["wholesale_suspended"] = True
    assert client.post("/wholesale/access", json={"vendor_id": 8}).json()["detail"]["code"] == "vendor_wholesale_suspended"
    policies[8]["wholesale_suspended"] = False
    second = client.post("/wholesale/access", json={"vendor_id": 8}).json()
    assert client.post(f"/wholesale/access/{second['id']}/withdraw").json()["status"] == "withdrawn"
    monkeypatch.setattr(b2b.settings, "b2b_rerequest_hours", 1)
    assert client.post("/wholesale/access", json={"vendor_id": 8}).json()["detail"]["code"] == "rerequest_too_soon"
    monkeypatch.setattr(b2b.settings, "b2b_rerequest_hours", 0)
    assert client.post("/wholesale/access", json={"vendor_id": 8}).json()["id"] == second["id"]

    with session() as db:
        encrypted = db.scalar(select(BusinessProfile.national_id_enc))
        assert encrypted and profile_body["national_id"] not in encrypted
        assert list(db.scalars(select(BusinessAudit.action).where(BusinessAudit.actor_role == "admin"))) == [
            "reveal", "block", "unblock",
        ]
        assert len(list(db.scalars(select(WholesaleAccessHistory).where(
            WholesaleAccessHistory.access_id == second["id"],
        )))) == 3
    monkeypatch.setattr(b2b.settings, "feature_wholesale", False)
    assert client.get("/b2b/me").status_code == 404
