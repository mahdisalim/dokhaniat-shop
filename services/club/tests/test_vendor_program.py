from datetime import datetime, timedelta, timezone

from app.jalali import TEHRAN, add_jalali_months, to_gregorian, to_jalali
from fastapi.testclient import TestClient

from app.config import settings
from app.db import get_db
from app.main import app
from app.points.models import ClubSettings, VendorPlanLevel, VendorPlanPrice, VendorPlanPurchase, VendorPlanSubscription
from test_admin import token


def test_vendor_plan_configuration_and_internal_purchase_flow(db, monkeypatch):
    now = datetime.now(timezone.utc)
    db.add(ClubSettings(id=1, vendor_program_enabled=True))
    level = VendorPlanLevel(code="pro", title_fa="حرفه‌ای", is_active=True)
    db.add(level); db.flush()
    gy, gm, gd = to_gregorian(1406, 6, 31)
    existing_end = datetime(gy, gm, gd, 12, 30, tzinfo=TEHRAN)
    db.add(VendorPlanSubscription(vendor_id=44, level_id=level.id, duration_months=1, anchor_day=31,
        status="active", source="purchase", starts_at=now - timedelta(days=30), ends_at=existing_end))
    db.commit()
    price = VendorPlanPrice(level_id=level.id, duration_months=1, price_toman=10_000,
        discount_type="percent", discount_value=20, active=True)
    db.add(price); db.commit()
    monkeypatch.setattr(settings, "internal_api_token", "test-internal")
    def override_db():
        yield db
    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as client:
        admin = {"Authorization": f"Bearer {token()}"}
        configured = client.get("/admin/club/vendor-plan-levels", headers=admin)
        assert configured.status_code == 200
        assert configured.json()[0]["prices"][0]["final_price_toman"] == 8_000
        headers = {"X-Internal-Token": "test-internal"}
        assert client.get("/internal/club/vendor-program/status", headers=headers).json() == {"enabled": True}
        purchase = client.post("/internal/club/vendors/44/plan-checkout", headers=headers, json={
            "vendor_id": 44, "payer_user_id": 2, "vendor_plan_price_id": price.id,
            "idempotency_key": "vendor-plan-test-01", "expected_final_price_toman": 8_000})
        assert purchase.status_code == 200
        assert purchase.json()["amount"] == 8_000
        purchase_row = db.get(VendorPlanPurchase, purchase.json()["purchase_id"])
        start_snapshot = purchase_row.starts_at_snapshot
        end_snapshot = purchase_row.ends_at_snapshot
        start_snapshot = start_snapshot.replace(tzinfo=timezone.utc) if start_snapshot.tzinfo is None else start_snapshot
        end_snapshot = end_snapshot.replace(tzinfo=timezone.utc) if end_snapshot.tzinfo is None else end_snapshot
        start_local, end_local = start_snapshot.astimezone(TEHRAN), end_snapshot.astimezone(TEHRAN)
        assert to_jalali(start_local.year, start_local.month, start_local.day) == (1406, 6, 31)
        assert to_jalali(end_local.year, end_local.month, end_local.day) == (1406, 7, 30)
        payable = client.get(f"/internal/club/vendor-purchases/{purchase.json()['purchase_id']}/payable", headers=headers)
        assert payable.json()["payable"] is True
        assert payable.json()["user_id"] == 2
        assert payable.json()["amount_toman"] == 8_000
        paid = client.post(f"/internal/club/vendor-purchases/{purchase.json()['purchase_id']}/mark-paid",
                           headers=headers, json={"verified_at": datetime.now(timezone.utc).isoformat()})
        assert paid.status_code == 200
        assert client.get(f"/internal/club/vendor-purchases/{purchase.json()['purchase_id']}/payable",
                          headers=headers).json()["reason"] == "paid"
        summary = client.get("/internal/club/vendors/44/summary", headers=headers)
        assert summary.json()["subscription"]["title_fa"] == "حرفه‌ای"
        again = client.post(f"/internal/club/vendor-purchases/{purchase.json()['purchase_id']}/mark-paid",
                            headers=headers, json={"verified_at": datetime.now(timezone.utc).isoformat()})
        assert again.json()["already_paid"] is True
    app.dependency_overrides.clear()


def test_vendor_jalali_plan_anchor_examples():
    for (year, month, day, duration, expected) in [
        (1405, 9, 15, 1, (1405, 10, 15)),
        (1405, 6, 31, 1, (1405, 7, 30)),
        (1403, 12, 30, 12, (1404, 12, 29)),
    ]:
        gy, gm, gd = to_gregorian(year, month, day)
        start = datetime(gy, gm, gd, 12, 30, tzinfo=TEHRAN)
        end = add_jalali_months(start, duration, anchor_day=day)
        assert to_jalali(end.year, end.month, end.day) == expected

    gy, gm, gd = to_gregorian(1405, 6, 31)
    current = datetime(gy, gm, gd, 12, 30, tzinfo=TEHRAN)
    for _ in range(7):
        current = add_jalali_months(current, 1, anchor_day=31)
    assert to_jalali(current.year, current.month, current.day) == (1406, 1, 31)


def test_vendor_member_program_requires_consent_and_feature_flag(db, monkeypatch):
    db.add(ClubSettings(id=1, vendor_program_enabled=True)); db.commit()
    monkeypatch.setattr(settings, "internal_api_token", "test-internal")
    def override_db():
        yield db
    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as client:
        headers = {"X-Internal-Token": "test-internal"}
        rejected = client.put("/internal/club/vendors/44/member-program", headers=headers,
            json={"member_prices_enabled": True, "member_free_shipping": False, "wholesale_extra_pct": 8, "accept_terms": False})
        assert rejected.status_code == 200
        assert rejected.json()["member_prices_enabled"] is False
        joined = client.put("/internal/club/vendors/44/member-program", headers=headers,
            json={"member_prices_enabled": True, "member_free_shipping": False, "wholesale_extra_pct": 8, "accept_terms": True})
        assert joined.json()["member_prices_enabled"] is True
        assert joined.json()["wholesale_extra_pct"] == 8
        current = client.get("/internal/club/vendors/44/member-program", headers=headers)
        assert current.status_code == 200 and current.json()["member_prices_enabled"] is True
        assert current.json()["joined_at"] and current.json()["enabled"] is True
    app.dependency_overrides.clear()
