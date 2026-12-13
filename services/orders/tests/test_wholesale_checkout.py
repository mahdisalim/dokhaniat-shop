"""Wholesale access, pricing, pack inventory and retail separation through the Orders API."""
import json

import jwt

import test_orders as base

from app import commission, delivery_checkout, inventory_client, wholesale_cart
from app.b2b import now
from app.b2b_models import BusinessProfile, WholesaleAccess
from app.config import settings
from app.models import Order


def test_wholesale_listing_stock_uses_raw_catalog_inventory_when_available_is_omitted():
    offer = {"stock": 140, "reserved": 25, "units_per_pack": 10}
    assert wholesale_cart.available_packs(offer) == 11
    assert wholesale_cart.available_packs({**offer, "available": 0}) == 0
    assert wholesale_cart.available_packs({**offer, "reserved": 200}) == 0


def test_separate_wholesale_cart_checks_access_and_snapshots_pack_price(monkeypatch):
    uid, vendor_id = 278, 41
    with base.TestingSession() as db:
        profile = BusinessProfile(user_id=uid, business_name="آزمون", business_type="shop", entity_type="person",
                                  city="تهران", address="نشانی آزمون", consent_at=now(), created_at=now(), updated_at=now())
        db.add(profile)
        db.flush()
        access = WholesaleAccess(profile_id=profile.id, vendor_id=vendor_id, status="requested",
                                 requested_at=now(), updated_at=now())
        db.add(access)
        db.commit()
        access_id = access.id

    offer = {
        "id": 902, "product_id": 1, "vendor_id": vendor_id, "vendor_status": "active",
        "vendor": {"name_fa": "فروشنده"}, "is_active": True, "sale_mode": "both",
        "available": 120, "units_per_pack": 10, "pack_unit": "carton", "min_order_qty": 5,
        "wholesale_min_order_toman": 9000, "wholesale_suspended": False,
        "tiers": [{"min_qty": 5, "price_toman": 1200}, {"min_qty": 10, "price_toman": 900}],
        "fulfillment_modes": ["in_person_pickup"],
    }
    monkeypatch.setattr(settings, "feature_wholesale", True)
    monkeypatch.setattr(settings, "vendor_pickup_enabled", True)
    monkeypatch.setattr(wholesale_cart, "fetch_offers", lambda ids: {902: offer} if 902 in set(ids) else {})
    monkeypatch.setattr(wholesale_cart, "fetch_product", lambda _id: {"sku": "QA", "name_fa": "کالای آزمون"})
    monkeypatch.setattr(delivery_checkout, "fetch_quote", lambda city, groups: {
        vendor_id: [{"mode": "in_person_pickup", "available": True, "fee_toman": 0}],
    })
    checked = []

    def rules(lines, channel="retail"):
        checked.append((lines, channel))
        return {"lines": [{"product_id": 1, "vendor_id": vendor_id, "rate_bp": 500}]}

    monkeypatch.setattr(commission, "fetch_rules", rules)
    token = jwt.encode({"sub": str(uid), "role": "customer", "type": "access"}, settings.jwt_secret,
                       algorithm=settings.jwt_algorithm)
    auth = {"Authorization": f"Bearer {token}"}
    add = "/cart/items?channel=wholesale"
    item = {"product_id": 1, "offer_id": 902}
    denied = base.client.post(add, json={**item, "qty": 5}, headers=auth)
    assert denied.status_code == 403 and denied.json()["detail"]["vendor_id"] == vendor_id
    with base.TestingSession() as db:
        db.get(WholesaleAccess, access_id).status = "approved"
        db.commit()
    assert base.client.post(add, json={**item, "qty": 4}, headers=auth).json()["detail"]["code"] == "below_moq"
    assert base.client.post(add, json={**item, "qty": 13}, headers=auth).json()["detail"]["code"] == "insufficient_stock"
    wholesale = base.client.post(add, json={**item, "qty": 5, "unit_price_toman": 1}, headers=auth).json()
    assert wholesale["total_toman"] == 6000 and wholesale["checkout_blocked"]
    retail = base.client.get("/cart", headers=auth).json()
    assert retail["id"] != wholesale["id"] and retail["items"] == []
    request = {"channel": "wholesale", "shipping_address": "نشانی"}
    assert base.checkout_with_saved_address(base.client, "/checkout", json=request, headers=auth).json()["detail"]["code"] == "seller_min_order"
    ready = base.client.patch("/cart/items/1?channel=wholesale", json={"qty": 10}, headers=auth).json()
    assert ready["total_toman"] == 9000 and not ready["checkout_blocked"]
    order = base.checkout_with_saved_address(base.client, "/checkout", json=request, headers=auth)
    assert order.status_code == 200, order.text
    assert order.json()["channel"] == "wholesale"
    assert order.json()["items"][0]["units_per_pack"] == 10
    assert checked == [([{"product_id": 1, "vendor_id": vendor_id, "qty": 100}], "wholesale")]
    with base.TestingSession() as db:
        saved = db.get(Order, order.json()["id"])
        assert saved.total_toman == 9000 and saved.vendor_orders[0].commission_toman == 450
        assert json.loads(saved.vendor_orders[0].commission_json)["channel"] == "wholesale"
        assert inventory_client._line(saved.items[0])["qty"] == 100


def test_wholesale_fixed_fee_inherits_and_platform_store_is_exempt():
    from app.commerce import PlatformFeeSettings, WholesalePlatformFees
    from app.models import OrderItem, VendorOrder

    cfg = PlatformFeeSettings(
        platform_warehouse_toman=3000, platform_fulfilment_toman=9000,
        wholesale=WholesalePlatformFees(platform_fulfilment_toman=1000),
    )
    assert cfg.for_mode("platform_warehouse", "wholesale") == 3000
    assert cfg.for_mode("platform_fulfilment", "wholesale") == 1000
    assert cfg.for_mode("platform_fulfilment", "retail") == 9000
    with base.TestingSession() as db:
        order = Order(channel="wholesale", user_id=203, total_toman=2000)
        db.add(order)
        db.flush()
        for vendor_id in (91, 92):
            sub = VendorOrder(order_id=order.id, vendor_id=vendor_id, channel=order.channel,
                              fulfillment_mode="platform_fulfilment")
            db.add(sub)
            db.flush()
            db.add(OrderItem(order_id=order.id, product_id=vendor_id, vendor_id=vendor_id, vendor_order_id=sub.id,
                             name_fa="آزمون", sku="QA", qty=1, unit_price_toman=1000, channel=order.channel))
        commission.apply(db, order, {"lines": [
            {"product_id": 91, "vendor_id": 91, "rate_bp": 500, "is_platform_store": True},
            {"product_id": 92, "vendor_id": 92, "rate_bp": 500},
        ]}, fees=cfg)
        db.flush()
        actual = [(sub.vendor_id, sub.service_fee_toman, sub.commission_toman) for sub in order.vendor_orders]
        assert actual == [(91, 0, 50), (92, 1000, 50)]
