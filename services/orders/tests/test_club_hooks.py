from datetime import datetime, timezone
import pytest
from fastapi import HTTPException
from conftest import INTERNAL_HEADERS as IH
import test_orders as base
from app.models import DiscountCode, Order
from app.quotes import validate_discount_code
from app.main import _apply_club_line_prices, _apply_vendor_member_shipping


def test_club_order_feed_is_private_and_cursor_tracks_paid_orders():
    assert base.client.get("/internal/club/order-feed").status_code == 403
    db = base.TestingSession()
    row = Order(user_id=88401, status="paid", paid_at=datetime.now(timezone.utc), total_toman=3000)
    db.add(row)
    db.commit()
    order_id = row.id
    db.close()
    response = base.client.get("/internal/club/order-feed", headers=IH)
    assert response.status_code == 200
    payload = response.json()
    order = next(item for item in payload["orders"] if item["order_id"] == order_id)
    assert order["paid_at"] and order["touched_at"] and order["user_id"] == 88401
    assert payload["next"].endswith(f"|{order_id}")


def test_discount_code_channel_scope_defaults_to_all_and_enforces_club_scope():
    db = base.TestingSession()
    code = DiscountCode(code="CLUBWHOLESALETEST", kind="fixed", value=100,
                        club_channel_scope="wholesale", source="club_reward", source_ref="test-source-88401")
    db.add(code)
    db.commit()
    with pytest.raises(HTTPException) as error:
        validate_discount_code(db, code.code, amount_after_manual=1000, user_id=88401, channel="retail")
    assert error.value.status_code == 400
    assert error.value.detail["code"] == "discount_channel_mismatch"
    _, amount = validate_discount_code(db, code.code, amount_after_manual=1000, user_id=88401, channel="wholesale")
    assert amount == 100
    db.close()


def test_club_discount_code_issue_and_close_are_idempotent():
    headers = IH
    payload = {"code": "CLUBIDEMPOTENT88401", "kind": "fixed", "value": 100,
               "source": "club_reward", "source_ref": "purchase-88401", "club_channel_scope": "retail"}
    first = base.client.post("/internal/club/discount-codes", json=payload, headers=headers)
    assert first.status_code == 200, first.text
    again = base.client.post("/internal/club/discount-codes", json={**payload, "code": "IGNORED-RETRY"}, headers=headers)
    assert again.status_code == 200 and again.json()["id"] == first.json()["id"]
    code_id = first.json()["id"]
    closed = base.client.post(f"/internal/club/discount-codes/{code_id}/close", headers=headers)
    assert closed.status_code == 200 and closed.json()["active"] is False
    assert base.client.post(f"/internal/club/discount-codes/{code_id}/close", headers=headers).json()["active"] is False


def test_seller_member_price_changes_real_order_line_and_vendor_shipping():
    groups = {44: {"subtotal": 2000, "items": [{"product_id": 4, "offer_id": 91, "qty": 2,
        "unit_price_toman": 1000, "member_price_toman": 800}]}}
    prices, list_prices, member_applied = _apply_club_line_prices(groups, {}, "retail",
        {"member": True, "member_prices_by_offer": {"91": 800}})
    assert prices == {4: 800}
    assert list_prices == {4: 1000}
    assert member_applied == {4}
    assert groups[44]["subtotal"] == 1600
    plan = {"chosen": {44: "vendor_direct"}, "fees": {44: 5000}, "vendor_shipping_toman": 5000,
            "snapshots": {44: {"fee_toman": 5000}}, "groups": [{"vendor_id": 44, "options": [
                {"key": "vendor_direct:standard", "fee_toman": 5000}]}]}
    saved = _apply_vendor_member_shipping(plan, {"vendor_free_shipping_vendor_ids": [44]})
    assert saved == 5000 and plan["vendor_shipping_toman"] == 0
    assert plan["fees"][44] == 0 and plan["snapshots"][44]["member_free_shipping"] is True


def test_seller_campaign_price_changes_real_order_line_without_club_membership():
    groups = {44: {"subtotal": 1000, "items": [{"product_id": 5, "offer_id": 92, "qty": 1,
        "unit_price_toman": 1000}]}}
    prices, list_prices, member_applied = _apply_club_line_prices(groups, {}, "retail",
        {"member": False, "vendor_campaign_prices_by_offer": {"92": 800},
         "vendor_campaigns_by_offer": {"92": 3}})
    assert prices == {5: 800}
    assert list_prices == {5: 1000}
    assert member_applied == set()
    assert groups[44]["subtotal"] == 800
