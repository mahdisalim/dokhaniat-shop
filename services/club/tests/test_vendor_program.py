from datetime import datetime, timedelta, timezone

import pytest

from app.jalali import TEHRAN, add_jalali_months, to_gregorian, to_jalali
from fastapi.testclient import TestClient

from app import vendor_program as vendor_program_module
from app.config import settings
from app.db import get_db
from app.main import app
from app.points.models import (ClubOrderSync, ClubSettings, PlanLevel, Subscription, VendorCampaign,
    VendorCampaignEnrollment, VendorMemberProgram, VendorPlanLevel, VendorPlanPrice,
    VendorPlanPurchase, VendorPlanSubscription, VendorRebate, VendorTier)
from test_admin import token


@pytest.mark.parametrize(
    "clock_now",
    [
        pytest.param(None, id="today"),
        pytest.param(datetime(2027, 4, 1, 12, tzinfo=timezone.utc), id="2027-04-01"),
        pytest.param(datetime(2028, 3, 1, 12, tzinfo=timezone.utc), id="2028-03-01"),
    ],
)
def test_vendor_plan_configuration_and_internal_purchase_flow(db, monkeypatch, clock_now):
    now = clock_now or datetime.now(timezone.utc)

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz) if tz else now.replace(tzinfo=None)

    monkeypatch.setattr(vendor_program_module, "datetime", FrozenDateTime)
    print(f"Vendor plan clock scenario: {now.isoformat()}")
    db.add(ClubSettings(id=1, vendor_program_enabled=True))
    level = VendorPlanLevel(code="pro", title_fa="حرفه‌ای", is_active=True)
    db.add(level); db.flush()
    existing_end = (now.astimezone(TEHRAN) + timedelta(days=20)).replace(
        hour=12, minute=30, second=0, microsecond=0)
    existing_jalali = to_jalali(existing_end.year, existing_end.month, existing_end.day)
    anchor_day = existing_jalali[2]
    expected_end = add_jalali_months(existing_end, 1, anchor_day=anchor_day)
    db.add(VendorPlanSubscription(vendor_id=44, level_id=level.id, duration_months=1, anchor_day=anchor_day,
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
        assert client.get("/internal/club/vendor-program/status", headers=headers).json() == {
            "enabled": True, "affiliate_enabled": False}
        purchase = client.post("/internal/club/vendors/44/plan-checkout", headers=headers, json={
            "vendor_id": 44, "payer_user_id": 2, "vendor_plan_price_id": price.id,
            "idempotency_key": "vendor-plan-test-01", "expected_final_price_toman": 8_000})
        assert purchase.status_code == 200
        assert purchase.json()["amount"] == 8_000
        purchase_row = db.get(VendorPlanPurchase, purchase.json()["purchase_id"])
        start_snapshot = purchase_row.starts_at_snapshot
        end_snapshot = purchase_row.ends_at_snapshot
        duplicate = client.post("/internal/club/vendors/44/plan-checkout", headers=headers, json={
            "vendor_id": 44, "payer_user_id": 2, "vendor_plan_price_id": price.id,
            "idempotency_key": "vendor-plan-test-02", "expected_final_price_toman": 8_000})
        assert duplicate.status_code == 409
        assert duplicate.json()["detail"]["code"] == "vendor_plan_purchase_in_progress"
        start_snapshot = start_snapshot.replace(tzinfo=timezone.utc) if start_snapshot.tzinfo is None else start_snapshot
        end_snapshot = end_snapshot.replace(tzinfo=timezone.utc) if end_snapshot.tzinfo is None else end_snapshot
        start_local, end_local = start_snapshot.astimezone(TEHRAN), end_snapshot.astimezone(TEHRAN)
        assert to_jalali(start_local.year, start_local.month, start_local.day) == existing_jalali
        assert to_jalali(end_local.year, end_local.month, end_local.day) == to_jalali(
            expected_end.year, expected_end.month, expected_end.day)
        payable = client.get(f"/internal/club/vendor-purchases/{purchase.json()['purchase_id']}/payable", headers=headers)
        assert payable.json()["payable"] is True
        assert payable.json()["user_id"] == 2
        assert payable.json()["amount_toman"] == 8_000
        paid = client.post(f"/internal/club/vendor-purchases/{purchase.json()['purchase_id']}/mark-paid",
                           headers=headers, json={"verified_at": now.isoformat()})
        assert paid.status_code == 200
        stale = VendorPlanPurchase(vendor_id=44, payer_user_id=2, level_id=purchase_row.level_id,
            vendor_plan_price_id=price.id, duration_months=purchase_row.duration_months,
            base_price_toman=purchase_row.base_price_toman, discount_type=purchase_row.discount_type,
            discount_value=purchase_row.discount_value, final_price_toman=purchase_row.final_price_toman,
            idempotency_key="vendor-plan-test-stale-03", expires_at=now + timedelta(minutes=30),
            starts_at_snapshot=start_snapshot, ends_at_snapshot=end_snapshot,
            anchor_day_snapshot=purchase_row.anchor_day_snapshot, snapshot_json=purchase_row.snapshot_json)
        db.add(stale); db.commit()
        stale_paid = client.post(f"/internal/club/vendor-purchases/{stale.id}/mark-paid",
            headers=headers, json={"verified_at": now.isoformat()})
        assert stale_paid.status_code == 200
        first_subscription = db.get(VendorPlanSubscription, paid.json()["subscription_id"])
        second_subscription = db.get(VendorPlanSubscription, stale_paid.json()["subscription_id"])
        first_end = first_subscription.ends_at
        second_start = second_subscription.starts_at
        if first_end.tzinfo is None:
            first_end = first_end.replace(tzinfo=timezone.utc)
        if second_start.tzinfo is None:
            second_start = second_start.replace(tzinfo=timezone.utc)
        assert second_start == first_end
        assert second_subscription.anchor_day == first_subscription.anchor_day
        assert second_subscription.ends_at > first_subscription.ends_at
        assert client.get(f"/internal/club/vendor-purchases/{purchase.json()['purchase_id']}/payable",
                          headers=headers).json()["reason"] == "paid"
        summary = client.get("/internal/club/vendors/44/summary", headers=headers)
        assert summary.json()["subscription"]["title_fa"] == "حرفه‌ای"
        again = client.post(f"/internal/club/vendor-purchases/{purchase.json()['purchase_id']}/mark-paid",
                            headers=headers, json={"verified_at": now.isoformat()})
        assert again.json()["already_paid"] is True
    app.dependency_overrides.clear()


def test_vendor_jalali_plan_anchor_examples():
    for (year, month, day, duration, expected) in [
        (1399, 12, 30, 1, (1400, 1, 30)),
        (1405, 9, 15, 1, (1405, 10, 15)),
        (1405, 6, 31, 1, (1405, 7, 30)),
        (1403, 12, 30, 12, (1404, 12, 29)),
        (1408, 12, 30, 1, (1409, 1, 30)),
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


def test_vendor_tier_evaluation_is_monthly_jalali_and_uses_configured_thresholds(db):
    from app.vendor_program import evaluate_vendor_tiers
    tier = VendorTier(code="reviewed", name_fa="سطح آزمایشی", min_delivered=10,
        min_sales_toman=100_000, min_age_days=30, commission_rebate_pct=5,
        featured_slots=2, active=True)
    db.add(tier); db.commit()
    now = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
    result = evaluate_vendor_tiers(db, [{"vendor_id": 44, "delivered": 12, "sales_net_toman": 120_000,
        "age_days": 45, "score": 4.5, "cancel_rate_bp": 0, "late_rate_bp": 0, "return_rate_bp": 0}], now)
    assert result[0]["tier_code"] == "reviewed"
    next_eval = datetime.fromisoformat(result[0]["next_eval_at"])
    assert to_jalali(next_eval.astimezone(TEHRAN).year, next_eval.astimezone(TEHRAN).month,
                     next_eval.astimezone(TEHRAN).day) == (1405, 10, 1)


def test_vendor_campaign_requires_real_values_when_enabled_and_defaults_off(db):
    from test_admin import token
    def override_db():
        yield db
    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as client:
        headers = {"Authorization": f"Bearer {token()}"}
        invalid = client.post("/admin/club/vendor-campaigns", headers=headers,
            json={"kind": "new_vendor_rebate", "active": True, "params": {}})
        assert invalid.status_code == 422
        disabled = client.post("/admin/club/vendor-campaigns", headers=headers,
            json={"kind": "new_vendor_rebate", "params": {}})
        assert disabled.status_code == 200 and disabled.json()["active"] is False
        active = client.post("/admin/club/vendor-campaigns", headers=headers,
            json={"kind": "new_vendor_rebate", "active": True,
                  "params": {"days": 30, "pct": 5, "cap_toman": 100_000}})
        assert active.status_code == 200 and active.json()["params"]["pct"] == 5
    app.dependency_overrides.clear()


def test_new_vendor_campaign_rebate_is_capped_and_paid_once_per_channel(db, monkeypatch):
    from app.worker import post_vendor_campaign_rebates

    now = datetime.now(timezone.utc)
    campaign = VendorCampaign(kind="new_vendor_rebate",
        params_json='{"days":1,"pct":50,"cap_toman":1000}', active=True)
    db.add_all([ClubSettings(id=1, vendor_program_enabled=True, return_window_days=0), campaign])
    db.flush()
    db.add(VendorCampaignEnrollment(campaign_id=campaign.id, vendor_id=44, status="active",
        created_at=now - timedelta(days=3)))
    db.add_all([
        ClubOrderSync(vendor_order_id=4401, order_id=440, vendor_id=44, user_id=7,
            channel="retail", commission_base_toman=5_000, delivered_at=now - timedelta(days=2, hours=12)),
        ClubOrderSync(vendor_order_id=4402, order_id=441, vendor_id=44, user_id=8,
            channel="wholesale", commission_base_toman=3_000, delivered_at=now - timedelta(days=2, hours=12)),
    ])
    db.commit()
    monkeypatch.setattr(settings, "payments_service_url", "http://payments")
    monkeypatch.setattr(settings, "order_feed_lag_sec", 0)

    class Response:
        def raise_for_status(self):
            return None

    class Client:
        def __init__(self):
            self.posts = []

        def post(self, url, **kwargs):
            self.posts.append((url, kwargs["json"]))
            return Response()

    client = Client()
    assert post_vendor_campaign_rebates(client, db, True) == 2
    entries = db.query(VendorRebate).filter_by(source="campaign", vendor_id=44).all()
    assert sum(row.amount_toman for row in entries) == 1_000
    assert {payload["channel"] for _, payload in client.posts} == {"retail", "wholesale"}
    assert post_vendor_campaign_rebates(client, db, True) == 0
    assert len(client.posts) == 2


def test_sale_campaign_price_is_vendor_funded_and_available_without_customer_subscription(db, monkeypatch):
    now = datetime.now(timezone.utc)
    campaign = VendorCampaign(kind="sale", params_json='{"min_discount_pct":20,"category_ids":[7]}', active=True)
    db.add_all([ClubSettings(id=1, enabled=False, vendor_program_enabled=True), campaign])
    db.flush()
    db.add(VendorCampaignEnrollment(campaign_id=campaign.id, vendor_id=44, status="active",
        created_at=now - timedelta(days=1)))
    db.commit()
    monkeypatch.setattr(settings, "internal_api_token", "test-internal")

    def override_db():
        yield db
    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as client:
        response = client.post("/internal/club/checkout-quote", headers={"X-Internal-Token": "test-internal"}, json={
            "user_id": 99, "channel": "retail", "checkout_token": "sale-campaign-test-01",
            "subtotal_toman": 1000, "platform_shipping_toman": 0,
            "items": [{"product_id": 1, "offer_id": 91, "vendor_id": 44, "category_id": 7,
                       "qty": 1, "unit_price_toman": 1000}]})
        assert response.status_code == 200
        assert response.json()["member"] is False
        assert response.json()["vendor_campaign_prices_by_offer"] == {"91": 800}
        assert response.json()["vendor_campaign_discount_toman"] == 200
    app.dependency_overrides.clear()


def test_member_prices_and_seller_shipping_are_only_returned_for_active_member(db, monkeypatch):
    now = datetime.now(timezone.utc)
    level = PlanLevel(code="member-price-test", title_fa="آزمایشی", active=True)
    db.add(ClubSettings(id=1, enabled=True, vendor_program_enabled=True)); db.add(level); db.flush()
    db.add(Subscription(user_id=99, level_id=level.id, anchor_day=1, status="active", source="purchase",
        duration_months=1, starts_at=now - timedelta(days=1), ends_at=now + timedelta(days=30)))
    db.add(VendorMemberProgram(vendor_id=44, member_prices_enabled=True, member_free_shipping=True,
        joined_at=now, left_at=None, wholesale_extra_pct=7))
    db.commit()
    monkeypatch.setattr(settings, "internal_api_token", "test-internal")
    def override_db():
        yield db
    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as client:
        response = client.post("/internal/club/checkout-quote", headers={"X-Internal-Token": "test-internal"}, json={
            "user_id": 99, "channel": "retail", "checkout_token": "member-price-test-0001",
            "subtotal_toman": 1000, "platform_shipping_toman": 0,
            "groups": [{"vendor_id": 44, "subtotal_toman": 1000, "chosen_mode": "vendor_direct", "shipping_fee_toman": 5000}],
            "items": [{"product_id": 1, "offer_id": 91, "vendor_id": 44, "qty": 1,
                       "unit_price_toman": 1000, "member_price_toman": 800}]})
        assert response.status_code == 200
        assert response.json()["member_prices_by_offer"] == {"91": 800}
        assert response.json()["vendor_free_shipping_vendor_ids"] == [44]
    app.dependency_overrides.clear()

