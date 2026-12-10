from fastapi.testclient import TestClient

from app.config import settings
from app.db import get_db
from app.main import app
from app.points.models import ClubSettings, VendorPlanLevel, VendorPlanPrice
from test_admin import token


def test_vendor_plan_configuration_and_internal_purchase_flow(db, monkeypatch):
    db.add(ClubSettings(id=1, vendor_program_enabled=True))
    level = VendorPlanLevel(code="pro", title_fa="حرفه‌ای", is_active=True)
    db.add(level); db.flush()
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
        purchase = client.post("/internal/club/vendors/44/plan-checkout", headers=headers, json={
            "vendor_id": 44, "payer_user_id": 2, "vendor_plan_price_id": price.id,
            "idempotency_key": "vendor-plan-test-01", "expected_final_price_toman": 8_000})
        assert purchase.status_code == 200
        assert purchase.json()["amount"] == 8_000
        payable = client.get(f"/internal/club/vendor-purchases/{purchase.json()['purchase_id']}/payable", headers=headers)
        assert payable.json()["payable"] is True
        assert payable.json()["user_id"] == 2
        assert payable.json()["amount_toman"] == 8_000
        paid = client.post(f"/internal/club/vendor-purchases/{purchase.json()['purchase_id']}/mark-paid",
                           headers=headers, json={"payment_id": 12})
        assert paid.status_code == 200
        assert client.get(f"/internal/club/vendor-purchases/{purchase.json()['purchase_id']}/payable",
                          headers=headers).json()["reason"] == "paid"
        summary = client.get("/internal/club/vendors/44/summary", headers=headers)
        assert summary.json()["subscription"]["title_fa"] == "حرفه‌ای"
        again = client.post(f"/internal/club/vendor-purchases/{purchase.json()['purchase_id']}/mark-paid",
                            headers=headers, json={"payment_id": 12})
        assert again.json()["already_paid"] is True
    app.dependency_overrides.clear()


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
    app.dependency_overrides.clear()
