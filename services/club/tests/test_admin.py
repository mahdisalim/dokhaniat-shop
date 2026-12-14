from datetime import datetime, timedelta, timezone

import jwt
from fastapi.testclient import TestClient

from app.config import settings
from app.db import get_db
from app.main import app
from app.points.models import (ClubAccount, ClubBatch, ClubLedger, ClubSettings, ClubTier, Mission,
                               PlanLevel, PlanPrice, WholesaleTier, ClubOrderSync)
from app.points import core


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


def test_wholesale_tiers_admin_and_customer_summary(db):
    now = datetime.now(timezone.utc)
    db.add(ClubSettings(id=1, enabled=True, b2b_points_enabled=True,
                         wholesale_tiers_enabled=True, wholesale_window_days=365))
    db.add(ClubOrderSync(vendor_order_id=90, order_id=9, user_id=1, channel="wholesale",
                         eligible_base_toman=250_000, eligible_at=now - timedelta(days=10),
                         touched_at=now.isoformat()))
    db.add(ClubOrderSync(vendor_order_id=91, order_id=9, user_id=1, channel="retail",
                         eligible_base_toman=900_000, eligible_at=now - timedelta(days=10),
                         touched_at=now.isoformat()))
    db.commit()
    with client_for(db) as client:
        headers = {"Authorization": f"Bearer {token()}"}
        bad = client.post("/admin/club/wholesale-tiers", headers=headers,
                          json={"name_fa": "نقره‌ای", "min_spend_toman": 0, "discount_percent": 101})
        assert bad.status_code == 422
        created = client.post("/admin/club/wholesale-tiers", headers=headers,
                              json={"name_fa": "نقره‌ای", "min_spend_toman": 100_000,
                                    "discount_percent": 5, "discount_cap_toman": 20_000})
        assert created.status_code == 200
        assert created.json()["active"] is False
        client.patch(f"/admin/club/wholesale-tiers/{created.json()['id']}", headers=headers,
                     json={"active": True})
        summary = client.get("/me/wholesale", headers={"Authorization": f"Bearer {token('customer')}"})
        assert summary.status_code == 200
        assert summary.json()["spend_365d_toman"] == 250_000
        assert summary.json()["tier"]["discount_percent"] == 5
    app.dependency_overrides.clear()


def test_wholesale_tiers_require_enabled_club_and_nonzero_window(db):
    with client_for(db) as client:
        headers = {"Authorization": f"Bearer {token()}"}
        disabled_club = client.put("/admin/club/settings", headers=headers,
            json={"wholesale_tiers_enabled": True, "wholesale_window_days": 30})
        assert disabled_club.status_code == 422
        assert db.get(ClubSettings, 1) is None
        db.add(ClubSettings(id=1, enabled=True))
        db.commit()
        zero_window = client.put("/admin/club/settings", headers=headers,
            json={"wholesale_tiers_enabled": True, "wholesale_window_days": 0})
        assert zero_window.status_code == 422
        enabled = client.put("/admin/club/settings", headers=headers,
            json={"wholesale_tiers_enabled": True, "wholesale_window_days": 30})
        assert enabled.status_code == 200
        assert enabled.json()["wholesale_tiers_enabled"] is True
        assert enabled.json()["wholesale_window_days"] == 30
    app.dependency_overrides.clear()


def test_affiliate_requires_explicit_positive_configuration_before_activation(db):
    db.add(ClubSettings(id=1, enabled=True))
    db.commit()
    with client_for(db) as client:
        headers = {"Authorization": f"Bearer {token()}"}
        missing = client.put("/admin/club/settings", headers=headers, json={"affiliate_enabled": True})
        assert missing.status_code == 422
        enabled = client.put("/admin/club/settings", headers=headers, json={
            "affiliate_enabled": True, "affiliate_attribution_days": 30, "affiliate_points_per_toman": 2,
        })
        assert enabled.status_code == 200 and enabled.json()["affiliate_enabled"] is True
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


def test_customer_club_summary_is_scoped_to_authenticated_user(db):
    now = datetime.now(timezone.utc)
    db.add_all([ClubSettings(id=1, enabled=True),
                ClubTier(id=3, name_fa="طلایی", min_spend_toman=500_000, earn_multiplier_percent=125),
                ClubAccount(user_id=1, balance_cache=40, tier_id=3),
                ClubBatch(user_id=1, points_total=40, points_left=40, status="available",
                          earned_at=now, finalize_at=now, expires_at=now + timedelta(days=10)),
                ClubBatch(user_id=1, points_total=20, points_left=20, status="pending",
                          earned_at=now, finalize_at=now + timedelta(days=2)),
                ClubLedger(user_id=1, kind="earn", channel="retail", points=40, note="test")])
    db.commit()
    with client_for(db) as client:
        response = client.get("/me", headers={"Authorization": f"Bearer {token('customer')}"})
        assert response.status_code == 200
        body = response.json()
        assert body["balance"] == 40
        assert body["pending_points"] == 20
        assert body["expiring_points_30d"] == 40
        assert body["tier"]["name_fa"] == "طلایی"
        assert len(body["recent_ledger"]) == 1
    app.dependency_overrides.clear()


def test_public_plans_include_admin_title_terms_and_current_server_prices(db):
    db.add_all([ClubSettings(id=1, enabled=True, club_title_fa="باشگاه آزمایشی", terms_text_fa="شرایط نمونه"),
                PlanLevel(id=4, code="silver", title_fa="نقره‌ای", description_fa="سطح نقره‌ای", active=True),
                PlanPrice(level_id=4, duration_months=1, price_toman=120_000, discount_type="percent",
                          discount_value=25, active=True)])
    db.commit()
    with client_for(db) as client:
        response = client.get("/plans")
        assert response.status_code == 200
        body = response.json()
        assert body["club_title_fa"] == "باشگاه آزمایشی"
        assert body["terms_text_fa"] == "شرایط نمونه"
        price = body["plans"][0]["prices"][0]
        assert price["final_price_toman"] == 90_000
        assert price["per_month_toman"] == 90_000
    app.dependency_overrides.clear()
