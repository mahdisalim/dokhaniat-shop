from datetime import datetime, timezone
import pytest
from fastapi import HTTPException
from conftest import INTERNAL_HEADERS as IH
import test_orders as base
from app.models import DiscountCode, Order, OrderItem, VendorOrder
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


def test_order_feed_reports_prior_paid_orders_for_true_first_order_missions():
    db = base.TestingSession()
    uid = 9901001
    first = Order(user_id=uid, status="paid", paid_at=datetime(2026, 12, 8, tzinfo=timezone.utc), total_toman=3000)
    second = Order(user_id=uid, status="paid", paid_at=datetime(2026, 12, 9, tzinfo=timezone.utc), total_toman=4000)
    db.add_all([first, second]); db.commit()
    first_id, second_id = first.id, second.id
    db.close()
    response = base.client.get("/internal/club/order-feed", headers=IH)
    assert response.status_code == 200
    rows = {row["order_id"]: row for row in response.json()["orders"]}
    assert rows[first_id]["previous_paid_order_count"] == 0
    assert rows[second_id]["previous_paid_order_count"] == 1


def test_referral_eligibility_and_order_ownership_are_internal_and_read_only():
    db = base.TestingSession()
    unpaid = Order(user_id=9901010, status="pending", total_toman=3000)
    paid = Order(user_id=9901012, status="pending", paid_at=datetime.now(timezone.utc), total_toman=3000)
    delivered = Order(user_id=9901013, status="delivered", total_toman=3000)
    expired = Order(user_id=9901014, status="pending", payment_expires_at=datetime(2026, 12, 1, tzinfo=timezone.utc), total_toman=3000)
    db.add_all([unpaid, paid, delivered, expired])
    db.commit()
    order_id = unpaid.id
    db.close()

    assert base.client.get("/internal/club/users/9901010/eligibility").status_code == 403
    eligible = base.client.get("/internal/club/users/9901011/eligibility", headers=IH)
    unpaid_result = base.client.get("/internal/club/users/9901010/eligibility", headers=IH)
    paid_result = base.client.get("/internal/club/users/9901012/eligibility", headers=IH)
    delivered_result = base.client.get("/internal/club/users/9901013/eligibility", headers=IH)
    expired_result = base.client.get("/internal/club/users/9901014/eligibility", headers=IH)
    own_order = base.client.get(f"/internal/club/users/9901010/orders/{order_id}/ownership", headers=IH)
    other_order = base.client.get(f"/internal/club/users/9901011/orders/{order_id}/ownership", headers=IH)

    assert eligible.status_code == 200 and eligible.json() == {"eligible": True, "has_prior_order": False}
    assert unpaid_result.status_code == 200 and unpaid_result.json() == {"eligible": True, "has_prior_order": False}
    assert paid_result.status_code == 200 and paid_result.json() == {"eligible": False, "has_prior_order": True}
    assert delivered_result.status_code == 200 and delivered_result.json() == {"eligible": False, "has_prior_order": True}
    assert expired_result.status_code == 200 and expired_result.json() == {"eligible": True, "has_prior_order": False}
    assert own_order.status_code == 200 and own_order.json() == {"owned": True}
    assert other_order.status_code == 200 and other_order.json() == {"owned": False}


def test_verified_buyer_requires_paid_delivered_product_order():
    db = base.TestingSession()
    uid = 9901002
    paid = Order(user_id=uid, status="paid", paid_at=datetime.now(timezone.utc), total_toman=5000)
    unpaid = Order(user_id=uid + 1, status="pending", paid_at=None, total_toman=5000)
    db.add_all([paid, unpaid]); db.flush()
    delivered = VendorOrder(order_id=paid.id, vendor_id=77, status="delivered", channel="retail")
    unpaid_delivered = VendorOrder(order_id=unpaid.id, vendor_id=78, status="delivered", channel="retail")
    db.add_all([delivered, unpaid_delivered]); db.flush()
    db.add_all([
        OrderItem(order_id=paid.id, vendor_order_id=delivered.id, product_id=991,
            sku="MISSION-991", name_fa="Verified item", unit_price_toman=5000, qty=1),
        OrderItem(order_id=unpaid.id, vendor_order_id=unpaid_delivered.id, product_id=992,
            sku="MISSION-992", name_fa="Unpaid item", unit_price_toman=5000, qty=1),
    ])
    db.commit()
    db.close()
    assert base.client.get("/internal/club/verified-buyer", params={"user_id": uid, "product_id": 991}).status_code == 403
    verified = base.client.get("/internal/club/verified-buyer", params={"user_id": uid, "product_id": 991}, headers=IH)
    unpaid_result = base.client.get("/internal/club/verified-buyer", params={"user_id": uid + 1, "product_id": 992}, headers=IH)
    other_product = base.client.get("/internal/club/verified-buyer", params={"user_id": uid, "product_id": 992}, headers=IH)
    assert verified.status_code == 200 and verified.json() == {"verified_buyer": True}
    assert unpaid_result.json() == {"verified_buyer": False}
    assert other_product.json() == {"verified_buyer": False}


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
