import json
from datetime import datetime, timedelta, timezone
import jwt
from fastapi.testclient import TestClient
from app.config import settings
from app.db import get_db
from app.main import app
from app.points import core
from app.points.models import ClubSettings, ClubBatch, ClubCursor, Mission, MissionProgress, MissionEvent, ClubLedger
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
            assert core.balance(db, 77, now) == 25
            core.fifo_take(db, 77, 5, reference="mission-claim-spend-test", now=now)
            db.commit()
            available = db.query(ClubBatch).filter_by(user_id=77, status="available").all()
            assert sum(int(batch.points_left) for batch in available) == core.balance(db, 77, now) == 20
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
            unverified = client.post("/internal/club/missions/events", json=body, headers=headers)
            assert unverified.status_code == 200 and unverified.json()["created"] == 0
            first = client.post("/internal/club/missions/events", json={**body, "verified_buyer": True}, headers=headers)
            second = client.post("/internal/club/missions/events", json={**body, "verified_buyer": True}, headers=headers)
            assert first.status_code == 200 and first.json()["created"] == 1
            assert second.status_code == 200 and second.json()["created"] == 0
            assert db.query(MissionEvent).count() == 1
    finally:
        app.dependency_overrides.clear()


def test_first_order_uses_lifetime_paid_history_and_returns_reverse_claimed_points(db, monkeypatch):
    now = datetime.now(timezone.utc)
    cfg = ClubSettings(id=1, enabled=True, return_window_days=0)
    mission = Mission(type="first_order", params_json="{}", points=20, claim_days=5, is_active=True)
    db.add_all([cfg, mission]); db.commit()
    delivered = {"id": 990, "status": "delivered", "delivered_at": now.isoformat(), "items": [
        {"id": 991, "product_id": 77}]}
    later_order = {"order_id": 801, "user_id": 88, "previous_paid_order_count": 1,
        "vendor_orders": [delivered], "returns": []}
    first_order = {"order_id": 802, "user_id": 89, "previous_paid_order_count": 0,
        "vendor_orders": [{**delivered, "id": 992, "items": [{"id": 993, "product_id": 77}]}], "returns": []}
    assert track_order(db, later_order, cfg, now=now) == 0
    assert track_order(db, first_order, cfg, now=now) == 1
    assert finalize_due(db, now=now) == 1
    progress = db.query(MissionProgress).filter_by(user_id=89).one()
    db.commit()
    def override_db():
        yield db
    app.dependency_overrides[get_db] = override_db
    try:
        user_token = jwt.encode({"sub": "89", "role": "customer", "type": "access",
            "exp": now.timestamp() + 600}, settings.jwt_secret, algorithm=settings.jwt_algorithm)
        with TestClient(app) as client:
            headers = {"Authorization": f"Bearer {user_token}"}
            claimed = client.post(f"/club/missions/{mission.id}/claim", headers=headers)
            assert claimed.status_code == 200 and claimed.json()["balance"] == 20
        core.fifo_take(db, 89, 5, reference="mission-return-spend", now=now)
        db.commit()
        returned = {**first_order, "returns": [{"id": 994, "vendor_order_id": 992, "status": "refunded",
            "refund_status": "refunded", "resolution": "refund", "items": [{"order_item_id": 993, "qty": 1}]}]}
        assert track_order(db, returned, cfg, now=now) == 1
        db.commit()
        event = db.query(MissionEvent).filter_by(mission_id=mission.id, ref_type="order", ref_id="802").one()
        batch = db.query(ClubBatch).filter_by(user_id=89).one()
        assert event.status == "reversed" and progress.count == 0 and progress.claimed_at is not None
        assert batch.status == "reversed" and batch.points_left == 0 and batch.shortfall_points == 5
        assert db.query(ClubLedger).filter_by(kind="mission_reversal", ref_id=progress.id).count() == 1
        assert core.balance(db, 89, now) == 0
        assert track_order(db, returned, cfg, now=now) == 0
        db.commit()
        assert db.query(ClubLedger).filter_by(kind="mission_reversal", ref_id=progress.id).count() == 1
    finally:
        app.dependency_overrides.clear()


def test_monthly_mission_requires_explicit_target_before_activation(db):
    db.add(ClubSettings(id=1, enabled=True)); db.commit()
    def override_db():
        yield db
    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            headers = {"Authorization": f"Bearer {token('admin')}"}
            missing = client.post("/admin/club/missions", headers=headers,
                json={"type": "orders_in_month", "points": 10, "claim_days": 5, "is_active": True})
            assert missing.status_code == 422 and missing.json()["detail"]["code"] == "mission_target_required"
            configured = client.post("/admin/club/missions", headers=headers,
                json={"type": "orders_in_month", "points": 10, "claim_days": 5,
                      "params": {"target_count": 4}, "is_active": True})
            assert configured.status_code == 200 and configured.json()["params"]["target_count"] == 4
    finally:
        app.dependency_overrides.clear()


def test_catalog_outbox_cursor_commits_review_events_idempotently(db, monkeypatch):
    from app.worker import sync_catalog_mission_events
    db.add_all([ClubSettings(id=1, enabled=True), Mission(type="verified_review", params_json="{}",
        points=5, claim_days=3, is_active=True)])
    db.commit()
    monkeypatch.setattr(settings, "catalog_service_url", "http://catalog:8000")
    class Response:
        def raise_for_status(self): return None
        def json(self):
            return {"events": [{"id": 12, "event_key": "verified_review:5", "payload": {
                "user_id": 700, "event_type": "verified_review", "ref_id": "review:5",
                "product_id": 42, "verified_buyer": True}}], "next": 12, "more": False}
    class Client:
        def get(self, *args, **kwargs): return Response()
    assert sync_catalog_mission_events(Client(), db) == 1
    cursor = db.get(ClubCursor, "catalog_missions")
    assert cursor and cursor.value == "12"
    assert db.query(MissionEvent).filter_by(ref_id="review:5").count() == 1
    assert sync_catalog_mission_events(Client(), db) == 0
    assert db.query(MissionEvent).filter_by(ref_id="review:5").count() == 1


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
