import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException

from app.jalali import TEHRAN, add_jalali_months, to_gregorian, to_jalali
from app.points import core
from app.points.models import (ClubLedger, ClubSettings, EarlyAccessItem, PlanLevel, PlanPerk, PlanPrice,
                               Subscription, SubscriptionMonthlyClaim, SubscriptionPerkUsage, SubscriptionPurchase,
                               ClubOrderSync, WholesaleTier)
from app.subscriptions import (CheckoutQuoteIn, MarkPaidIn, PurchaseIn, ReservationIn, _now, _price_view,
                               claim_monthly_points, checkout_quote, create_purchase, early_access_items,
                               purchase_mark_paid, purchase_payable, reserve_perks)


@pytest.mark.parametrize(
    ("gregorian", "jalali"),
    [((2026, 3, 21), (1405, 1, 1)), ((2025, 3, 20), (1403, 12, 30)), ((2026, 12, 10), (1405, 9, 19))],
)
def test_jalali_calendar_round_trip(gregorian, jalali):
    assert to_jalali(*gregorian) == jalali
    assert to_gregorian(*jalali) == gregorian


@pytest.mark.parametrize(
    ("jalali", "gregorian"),
    [
        ((1399, 1, 1), (2020, 3, 20)),
        ((1399, 12, 30), (2021, 3, 20)),
        ((1408, 1, 1), (2029, 3, 20)),
        ((1408, 12, 30), (2030, 3, 20)),
    ],
)
def test_jalali_calendar_boundaries_for_legacy_and_future_years(jalali, gregorian):
    assert to_gregorian(*jalali) == gregorian
    assert to_jalali(*gregorian) == jalali


def test_monthly_subscription_keeps_anchor_day_after_short_month():
    gy, gm, gd = to_gregorian(1405, 6, 31)
    start = datetime(gy, gm, gd, 12, 30, tzinfo=TEHRAN)
    first = add_jalali_months(start, 1, anchor_day=31)
    second = add_jalali_months(first, 1, anchor_day=31)
    assert to_jalali(first.year, first.month, first.day) == (1405, 7, 30)
    assert to_jalali(second.year, second.month, second.day) == (1405, 8, 30)


def test_price_view_applies_fixed_discount_without_exceeding_price():
    price = PlanPrice(id=4, level_id=2, duration_months=3, price_toman=5000,
                      discount_type="fixed", discount_value=9000, active=True)
    view = _price_view(price, datetime(2026, 12, 10, tzinfo=TEHRAN))
    assert view["final_price_toman"] == 0
    assert view["per_month_toman"] == 0


def test_early_access_lists_only_items_inside_member_window(db):
    now = _now()
    level = PlanLevel(code="early", title_fa="اشتراک آزمایشی", active=True)
    db.add(level)
    db.flush()
    db.add_all([
        ClubSettings(id=1, enabled=True),
        PlanPerk(level_id=level.id, type="early_access", params_json='{"hours":2}', sort_order=0),
        Subscription(user_id=12, level_id=level.id, duration_months=1,
            status="active", starts_at=now - timedelta(days=1), ends_at=now + timedelta(days=5), anchor_day=19),
        EarlyAccessItem(product_id=101, offer_id=1001, public_starts_at=now + timedelta(hours=1), active=True),
        EarlyAccessItem(product_id=102, offer_id=None, public_starts_at=now + timedelta(hours=3), active=True),
    ])
    db.flush()
    result = early_access_items(12, db)
    assert [item["product_id"] for item in result["items"]] == [101]


def test_wholesale_checkout_uses_configured_window_and_only_eligible_spend(db):
    now = _now()
    db.add_all([
        ClubSettings(id=1, enabled=True, wholesale_tiers_enabled=True, wholesale_window_days=30),
        WholesaleTier(name_fa="سطح آزمایشی", min_spend_toman=80_000, discount_percent=10,
                      discount_cap_toman=20_000, active=True),
        ClubOrderSync(vendor_order_id=201, order_id=20, user_id=31, channel="wholesale",
                      eligible_base_toman=100_000, eligible_at=now - timedelta(days=10),
                      touched_at=now.isoformat()),
        ClubOrderSync(vendor_order_id=202, order_id=21, user_id=31, channel="wholesale",
                      eligible_base_toman=900_000, eligible_at=now - timedelta(days=31),
                      touched_at=now.isoformat()),
        ClubOrderSync(vendor_order_id=203, order_id=22, user_id=31, channel="wholesale",
                      eligible_base_toman=500_000, eligible_at=now - timedelta(days=2),
                      skipped_reason="self_dealing", touched_at=now.isoformat()),
        ClubOrderSync(vendor_order_id=204, order_id=23, user_id=31, channel="wholesale",
                      eligible_base_toman=600_000, eligible_at=now + timedelta(days=1),
                      touched_at=now.isoformat()),
    ])
    db.flush()
    request = CheckoutQuoteIn(user_id=31, channel="wholesale", checkout_token="wholesale-window-31",
                              subtotal_toman=50_000, platform_shipping_toman=0)
    quote = checkout_quote(request, db)
    assert quote["member_discount_toman"] == 5_000
    assert quote["snapshot"]["spend_window_days"] == 30
    assert quote["snapshot"]["spend_window_toman"] == 100_000

    cfg = db.get(ClubSettings, 1)
    cfg.wholesale_tiers_enabled = False
    db.flush()
    assert checkout_quote(request, db)["member_discount_toman"] == 0
    cfg.wholesale_tiers_enabled = True
    cfg.enabled = False
    db.flush()
    assert checkout_quote(request, db)["member_discount_toman"] == 0


def test_perk_reservation_enforces_monthly_count(db):
    now = _now()
    level = PlanLevel(code="test", title_fa="آزمایشی", active=True)
    db.add(level)
    db.flush()
    subscription = Subscription(user_id=25, level_id=level.id, anchor_day=1, status="active",
                                duration_months=1, starts_at=now - timedelta(days=1), ends_at=now + timedelta(days=30))
    db.add(subscription)
    db.add(PlanPerk(level_id=level.id, type="free_shipping_count",
                    params_json=json.dumps({"count_per_month": 1, "modes": ["platform_warehouse"]})))
    db.commit()
    period = "{}-{:02d}".format(*to_jalali(*now.astimezone(TEHRAN).timetuple()[:3])[:2])
    request = ReservationIn(checkout_token="checkout-token-1", user_id=25, reservations=[{
        "perk_type": "free_shipping_count", "period_key": period, "vendor_id": 4,
        "chosen_mode": "platform_warehouse", "group_subtotal_toman": 1000, "cart_subtotal_toman": 1000,
    }])
    assert reserve_perks(request, db)["reserved"] is True
    assert db.query(SubscriptionPerkUsage).filter_by(status="reserved").count() == 1
    with pytest.raises(HTTPException) as error:
        reserve_perks(request.model_copy(update={"checkout_token": "checkout-token-2"}), db)
    assert error.value.status_code == 409


def test_monthly_subscription_claim_creates_spendable_batch_once(db):
    now = _now()
    db.add(ClubSettings(id=1, enabled=True, expiry_days=90))
    level = PlanLevel(code="monthly-test", title_fa="آزمایشی", active=True)
    db.add(level)
    db.flush()
    db.add_all([
        Subscription(user_id=25, level_id=level.id, anchor_day=1, status="active", duration_months=1,
                     starts_at=now - timedelta(days=1), ends_at=now + timedelta(days=30)),
        PlanPerk(level_id=level.id, type="monthly_points_grant", params_json=json.dumps({"points": 12})),
    ])
    db.commit()
    claimed = claim_monthly_points(user_id=25, db=db)
    duplicate = claim_monthly_points(user_id=25, db=db)
    assert claimed["claimed"] is True and claimed["points"] == 12
    assert duplicate["already_claimed"] is True
    assert db.query(SubscriptionMonthlyClaim).count() == 1
    assert core.balance(db, 25) == 12
    ledger = db.query(ClubLedger).filter_by(kind="sub_grant").one()
    assert ledger.points == 12 and ledger.ref_type.startswith("sub-monthly:")


def test_free_shipping_discount_uses_selected_group_fee_not_full_parcel(db):
    now = _now()
    db.add(ClubSettings(id=1, enabled=True))
    level = PlanLevel(code="shipping-test", title_fa="آزمایشی", active=True)
    db.add(level)
    db.flush()
    db.add_all([
        Subscription(user_id=26, level_id=level.id, anchor_day=now.day, status="active", duration_months=1,
                     starts_at=now - timedelta(days=1), ends_at=now + timedelta(days=30)),
        PlanPerk(level_id=level.id, type="free_shipping_count",
                 params_json=json.dumps({"count_per_month": 1, "modes": ["platform_warehouse"]})),
    ])
    db.commit()
    response = checkout_quote(CheckoutQuoteIn(user_id=26, checkout_token="shipping-checkout-token",
        subtotal_toman=5000, platform_shipping_toman=150, groups=[
            {"vendor_id": 4, "chosen_mode": "platform_warehouse", "subtotal_toman": 3000, "shipping_fee_toman": 80},
            {"vendor_id": 5, "chosen_mode": "platform_warehouse", "subtotal_toman": 2000, "shipping_fee_toman": 70},
        ]), db=db)
    assert response["platform_shipping_discount_toman"] == 80
    assert len(response["reservations"]) == 1


def test_checkout_quote_returns_server_side_points_estimate_only_when_club_is_enabled(db):
    cfg = ClubSettings(id=1, enabled=True, earn_every_toman=1000, earn_points=1,
                       points_cap_per_order=10)
    db.add(cfg)
    db.flush()
    body = CheckoutQuoteIn(user_id=260, checkout_token="cart-estimate-token", subtotal_toman=5500,
                           platform_shipping_toman=0)

    active = checkout_quote(body, db)
    assert active["enabled"] is True
    assert active["points_estimate"] == 5

    cfg.enabled = False
    inactive = checkout_quote(body, db)
    assert inactive["enabled"] is False
    assert inactive["points_estimate"] == 0


def test_sequential_renewals_extend_the_latest_paid_end(db):
    now = _now()
    db.add(ClubSettings(id=1, enabled=True))
    level = PlanLevel(code="renewal-test", title_fa="آزمایشی", active=True)
    db.add(level)
    db.flush()
    price = PlanPrice(level_id=level.id, duration_months=1, price_toman=1000, active=True)
    start = now - timedelta(days=20)
    current_end = now + timedelta(days=10)
    db.add_all([price, Subscription(user_id=27, level_id=level.id, anchor_day=31, status="active",
        duration_months=1, starts_at=start, ends_at=current_end)])
    db.commit()

    first = create_purchase(PurchaseIn(plan_price_id=price.id, age_confirmed=True,
        idempotency_key="renewal-first"), user_id=27, db=db)
    first_start = datetime.fromisoformat(first["starts_at"])
    assert (first_start if first_start.tzinfo else first_start.replace(tzinfo=timezone.utc)) == current_end
    purchase_mark_paid(first["purchase_id"], MarkPaidIn(verified_at=now), db)
    first_sub = db.query(Subscription).filter(Subscription.user_id == 27).order_by(Subscription.id.desc()).first()

    second = create_purchase(PurchaseIn(plan_price_id=price.id, age_confirmed=True,
        idempotency_key="renewal-second"), user_id=27, db=db)
    second_start = datetime.fromisoformat(second["starts_at"])
    second_end = datetime.fromisoformat(second["ends_at"])
    first_end = first_sub.ends_at if first_sub.ends_at.tzinfo else first_sub.ends_at.replace(tzinfo=timezone.utc)
    assert (second_start if second_start.tzinfo else second_start.replace(tzinfo=timezone.utc)) == first_end
    assert (second_end if second_end.tzinfo else second_end.replace(tzinfo=timezone.utc)) > first_end


def test_late_verified_payment_uses_grace_without_expiring_purchase(db):
    now = _now()
    db.add(ClubSettings(id=1, enabled=True, payment_grace_seconds=300))
    level = PlanLevel(code="late-payment", title_fa="آزمایشی", active=True)
    db.add(level)
    db.flush()
    expired_at = now - timedelta(seconds=60)
    purchase = SubscriptionPurchase(user_id=28, level_id=level.id, plan_price_id=1, duration_months=1,
        base_price_toman=1000, final_price_toman=1000, status="created", idempotency_key="late-payment",
        expires_at=expired_at, age_confirmed_at=now, starts_at_snapshot=now, ends_at_snapshot=now + timedelta(days=30),
        anchor_day_snapshot=now.day)
    db.add(purchase)
    db.commit()

    payable = purchase_payable(purchase.id, db)
    assert payable["payable"] is False and payable["reason"] == "expired"
    db.refresh(purchase)
    assert purchase.status == "created"
    result = purchase_mark_paid(purchase.id, MarkPaidIn(verified_at=expired_at + timedelta(seconds=120)), db)
    assert result["paid"] is True
    assert purchase.status == "paid"


def test_late_verified_payment_beyond_grace_is_rejected(db):
    now = _now()
    db.add(ClubSettings(id=1, enabled=True, payment_grace_seconds=60))
    level = PlanLevel(code="late-payment-denied", title_fa="آزمایشی", active=True)
    db.add(level)
    db.flush()
    expired_at = now - timedelta(seconds=180)
    purchase = SubscriptionPurchase(user_id=29, level_id=level.id, plan_price_id=1, duration_months=1,
        base_price_toman=1000, final_price_toman=1000, status="created", idempotency_key="late-payment-denied",
        expires_at=expired_at, age_confirmed_at=now, starts_at_snapshot=now, ends_at_snapshot=now + timedelta(days=30),
        anchor_day_snapshot=now.day)
    db.add(purchase)
    db.commit()
    with pytest.raises(HTTPException) as error:
        purchase_mark_paid(purchase.id, MarkPaidIn(verified_at=expired_at + timedelta(seconds=120)), db)
    assert error.value.status_code == 409
    db.refresh(purchase)
    assert purchase.status == "created"
