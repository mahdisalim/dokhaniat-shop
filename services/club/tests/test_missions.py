import json
from datetime import datetime, timedelta, timezone
import jwt
from fastapi.testclient import TestClient
from app.config import settings
from app.db import get_db
from app.main import app
from app.points.models import ClubSettings, Mission, MissionProgress, MissionEvent, ClubLedger
from app.points.missions_engine import track_order, finalize_due
from test_admin import token


def test_monthly_mission_is_idempotent_waits_for_returns_and_claims_once(db, monkeypatch):
    now = datetime.now(timezone.utc)
    cfg = ClubSettings(id=1, enabled=True, return_window_days=2)
    mission = Mission(type="orders_in_month", params_json=json.dumps({"target_count": 2}), points=25,
        claim_days=7, is_active=True)
    db.add_all([cfg, mission]); db.commit()
    for order_id in (91, 92):
        order = {"order_id": order_id, "user_id": 77, "vendor_orders": [{"id": order_id + 100,
            "status": "delivered", "delivered_at": now.isoformat(), "items": []}]}
        assert track_order(db, order, cfg, now=now) == 1
        assert track_order(db, order, cfg, now=now) == 0
    assert finalize_due(db, now=now) == 0
    assert db.query(MissionProgress).count() == 0
    assert finalize_due(db, now=now + timedelta(days=3)) == 1
    progress = db.query(MissionProgress).one()
    assert progress.count == 2 and progress.completed_at
    # The real background worker commits its finalized progress before API reads.
    db.commit()
    def override_db():
        yield db
    app.dependency_overrides[get_db] = override_db
    try:
        user_token = jwt.encode({"sub": "77", "role": "customer", "type": "access",
            "exp": now.timestamp() + 600}, settings.jwt_secret, algorithm=settings.jwt_algorithm)
        with TestClient(app) as client:
            headers = {"Authorization": f"Bearer {user_token}"}
            items = client.get("/club/missions", headers=headers)
            assert items.status_code == 200 and items.json()[0]["can_claim"] is True
            claim = client.post(f"/club/missions/{mission.id}/claim", headers=headers)
            assert claim.status_code == 200 and claim.json()["points"] == 25
            again = client.post(f"/club/missions/{mission.id}/claim", headers=headers)
            assert again.status_code == 409
            assert db.query(ClubLedger).filter_by(kind="mission_claim").count() == 1
    finally:
        app.dependency_overrides.clear()


def test_verified_review_event_requires_internal_auth_and_is_idempotent(db, monkeypatch):
    db.add_all([ClubSettings(id=1, enabled=True), Mission(type="verified_review", params_json='{}',
        points=10, claim_days=3, is_active=True)]); db.commit()
    monkeypatch.setattr(settings, "internal_api_token", "missions-internal-secret")
    def override_db():
        yield db
    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            body = {"user_id": 42, "event_type": "verified_review", "ref_id": "review-91", "product_id": 9}
            assert client.post("/internal/club/missions/events", json=body).status_code == 403
            headers = {"X-Internal-Token": "missions-internal-secret"}
            first = client.post("/internal/club/missions/events", json=body, headers=headers)
            second = client.post("/internal/club/missions/events", json=body, headers=headers)
            assert first.status_code == 200 and first.json()["created"] == 1
            assert second.status_code == 200 and second.json()["created"] == 0
            assert db.query(MissionEvent).count() == 1
    finally:
        app.dependency_overrides.clear()


def test_admin_mission_status_reports_due_and_claimable_counts(db):
    db.add(ClubSettings(id=1, enabled=True))
    db.add(Mission(type="first_order", params_json='{}', points=5, claim_days=5, is_active=True))
    db.commit()
    def override_db():
        yield db
    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            response = client.get("/admin/club/missions/status", headers={"Authorization": f"Bearer {token('admin')}"})
            assert response.status_code == 200 and response.json()["active_missions"] == 1
    finally:
        app.dependency_overrides.clear()
