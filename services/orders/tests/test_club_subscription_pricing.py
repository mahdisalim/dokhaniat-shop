import pytest
from fastapi import HTTPException

from app import club_client
from app.commerce import CommerceSettings, ShippingMethod, resolve_checkout_discount
from app.commerce import compute


def test_member_discount_cannot_reduce_items_below_zero_and_shipping_discount_is_capped():
    cfg = CommerceSettings(shipping={"enabled": True, "methods": [
        ShippingMethod(code="standard", label_fa="معمولی", fee_toman=5000),
    ]})
    result = compute(cfg, 10000, 12000, "standard", platform_shipping_discount_toman=9000)
    assert result["discount_toman"] == 10000
    assert result["platform_shipping_discount_toman"] == 5000
    assert result["shipping_toman"] == 0
    assert result["total_toman"] == 0


def test_club_discount_defaults_leave_existing_order_total_unchanged():
    result = compute(CommerceSettings(), 10000, 1000, None)
    assert result["total_toman"] == 9000
    assert result["platform_shipping_discount_toman"] == 0


def test_member_discount_does_not_stack_with_code_by_default_and_reports_winner():
    default = CommerceSettings()
    total, reason = resolve_checkout_discount(default, code_toman=3000, member_toman=5000)
    assert total == 5000 and reason == "member_discount_selected"
    total, reason = resolve_checkout_discount(default, code_toman=7000, member_toman=5000, manual_toman=1000)
    assert total == 8000 and reason == "discount_code_selected"
    stacked = CommerceSettings(member_discount_stacks_with_codes=True)
    total, reason = resolve_checkout_discount(stacked, code_toman=3000, member_toman=5000)
    assert total == 8000 and reason == "discounts_stacked"


def test_early_access_cutoff_is_not_fail_open(monkeypatch):
    class Response:
        status_code = 409

        @staticmethod
        def json():
            return {"detail": {"code": "early_access_not_started"}}

    monkeypatch.setattr(club_client.settings, "club_service_url", "http://club")
    monkeypatch.setattr(club_client.httpx, "post", lambda *args, **kwargs: Response())
    with pytest.raises(HTTPException) as error:
        club_client.quote(user_id=8, channel="retail", checkout_token="checkout-token",
                          subtotal_toman=1000, platform_shipping_toman=0, groups=[], items=[])
    assert error.value.status_code == 409
    assert error.value.detail["code"] == "early_access_not_started"
