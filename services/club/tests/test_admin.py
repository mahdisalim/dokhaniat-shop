from datetime import datetime, timedelta, timezone

import jwt
from fastapi.testclient import TestClient

from app.config import settings
from app.db import get_db
from app.main import app
from app.points import core
from app.points.models import ClubAccount, ClubBatch, ClubSettings, Mission, PlanLevel, PlanPrice


def token(role="super_admin"):
    return jwt.encode({"sub": "1", "role": role, "type": "access",
                       "exp": datetime.now(timezone.utc) + timedelta(minutes=5)},
                      settings.jwt_secret, algorithm=settings.jwt_algorithm)


def client_for(db):
    def override_db():
        yield db
    app.dependency_overrides[get_db] = override_db
    return TestClient(app)


def test_admin_routes_require_admin_access_token(db):
    with client_for(db) as client:
        assert client.get("/admin/club/settings").status_code == 401
        customer = client.get("/admin/club/settings", headers={"Authorization": f"Bearer {token('customer')}"})
        assert customer.status_code == 403
        admin = client.get("/admin/club/settings", headers={"Authorization": f"Bearer {token()}"})
        assert admin.status_code == 200
    app.dependency_overrides.clear()


def test_b2b_settings_are_persisted_and_mission_validation_is_enforced(db):
    db.add(ClubSettings(id=1, enabled=False, earn_points=5, earn_every_toman=10_000))
    db.commit()
    with client_for(db) as client:
        headers = {"Authorization": f"Bearer {token()}"}
        saved = client.put("/admin/club/b2b-points-settings", headers=headers,
                           json={"enabled": True, "toman_per_point": 20_000,
                                 "cap_per_order": 50, "quote_earn": True})
        assert saved.status_code == 200
        assert saved.json()["toman_per_point"] == 20_000
        invalid = client.post("/admin/club/missions", headers=headers,
                              json={"type": "unknown", "points": 10})
        assert invalid.status_code == 422
        created = client.post("/admin/club/missions", headers=headers,
                              json={"type": "first_order", "points": 50, "params": {"min_toman": 1000}})
        assert created.status_code == 200
        assert created.json()["params"] == {"min_toman": 1000}
        missing_claim_window = client.post("/admin/club/missions", headers=headers,
            json={"type": "first_order", "points": 50, "is_active": True})
        assert missing_claim_window.status_code == 422
        active = client.post("/admin/club/missions", headers=headers,
            json={"type": "first_order", "points": 50, "claim_days": 2, "is_active": True})
        assert active.status_code == 200
        assert db.query(Mission).count() == 2
    app.dependency_overrides.clear()


def test_retail_tiers_cannot_be_enabled_without_club_and_window(db):
    db.add(ClubSettings(id=1, enabled=False, earn_points=5, earn_every_toman=10_000,
                        tiers_enabled=False, tier_window_days=None))
    db.commit()
    with client_for(db) as client:
        headers = {"Authorization": f"Bearer {token()}"}
        disabled_club = client.put("/admin/club/settings", headers=headers,
                                   json={"tiers_enabled": True, "tier_window_days": 30})
        assert disabled_club.status_code == 422
        missing_window = client.put("/admin/club/settings", headers=headers,
                                    json={"enabled": True, "tiers_enabled": True})
        assert missing_window.status_code == 422
        enabled = client.put("/admin/club/settings", headers=headers,
                             json={"enabled": True, "tiers_enabled": True, "tier_window_days": 30})
        assert enabled.status_code == 200
        assert enabled.json()["tiers_enabled"] is True
        assert enabled.json()["tier_window_days"] == 30
    app.dependency_overrides.clear()


def test_admin_adjust_uses_spendable_batches_and_updates_balance(db):
    with client_for(db) as client:
        headers = {"Authorization": f"Bearer {token()}"}
        credited = client.post("/admin/club/adjust", headers=headers,
            json={"user_id": 44, "points": 25, "reason": "اعطای دستی"})
        assert credited.status_code == 200 and credited.json()["balance"] == 25
        deducted = client.post("/admin/club/adjust", headers=headers,
            json={"user_id": 44, "points": -6, "reason": "اصلاح دستی"})
        assert deducted.status_code == 200 and deducted.json()["balance"] == 19
        assert core.balance(db, 44) == 19
        assert sum(row.points_left for row in db.query(ClubBatch).filter_by(
            user_id=44, status="available").all()) == 19
        assert db.query(ClubAccount).filter_by(user_id=44).one().balance_cache == 19
    app.dependency_overrides.clear()


def test_subscription_price_matrix_requires_exact_durations_and_valid_discounts(db):
    level = PlanLevel(code="silver", title_fa="نقره‌ای", active=False)
    db.add(level)
    db.commit()
    with client_for(db) as client:
        headers = {"Authorization": f"Bearer {token()}"}
        invalid = client.put(f"/admin/club/plan-levels/{level.id}/prices", headers=headers, json=[
            {"duration_months": 1, "price_toman": 1000},
        ])
        assert invalid.status_code == 422
        valid = client.put(f"/admin/club/plan-levels/{level.id}/prices", headers=headers, json=[
            {"duration_months": months, "price_toman": 1000, "discount_type": "none",
             "discount_value": 0, "active": False} for months in (1, 3, 12)
        ])
        assert valid.status_code == 200
        assert [row["duration_months"] for row in valid.json()] == [1, 3, 12]
        assert db.query(PlanPrice).filter_by(level_id=level.id).count() == 3
    app.dependency_overrides.clear()
