import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException

from app.jalali import TEHRAN, add_jalali_months, to_gregorian, to_jalali
from app.points.models import PlanLevel, PlanPerk, PlanPrice, Subscription, SubscriptionPerkUsage
from app.subscriptions import ReservationIn, _now, _price_view, reserve_perks


@pytest.mark.parametrize(
    ("gregorian", "jalali"),
    [((2026, 3, 21), (1405, 1, 1)), ((2025, 3, 20), (1403, 12, 30)), ((2026, 12, 10), (1405, 9, 19))],
)
def test_jalali_calendar_round_trip(gregorian, jalali):
    assert to_jalali(*gregorian) == jalali
    assert to_gregorian(*jalali) == gregorian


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
