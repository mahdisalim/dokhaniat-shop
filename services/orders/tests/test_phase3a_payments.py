"""Phase 3a: commission snapshot (item price only, category tree from the catalog), restricted-category
caps, 18+ confirmation, unpaid-order expiry and the internal payable / reconciliation views."""
import json
from datetime import datetime, timedelta, timezone

import jwt
import pytest

from conftest import INTERNAL_HEADERS as IH, checkout_with_saved_address  # noqa: F401 - re-exported for the phase 3b test
import test_orders as base  # noqa: F401
from test_vendor_suborders import fake_quote
from app.config import settings
from app.db import get_db
from app.main import app
from app.models import Order, OrderItem, VendorOrder
import app.offers as offers_mod
import app.delivery_checkout as dc_mod
import app.commission as cm_mod

client = base.client
OFFERS = {
    71: {"id": 71, "product_id": 2, "vendor_id": 22, "price_toman": 1000, "available": 50, "is_active": True, "vendor_status": "active",
         "mirrors_product": False, "fulfillment_modes": ["platform_fulfilment"], "vendor": {"id": 22, "name_fa": "فروشندهٔ هاب", "slug": "hub-shop"}},
    70: {"id": 70, "product_id": 1, "vendor_id": 21, "price_toman": 1999, "available": 50, "is_active": True, "vendor_status": "active",
         "mirrors_product": False, "fulfillment_modes": ["vendor_direct"], "vendor": {"id": 21, "name_fa": "فروشندهٔ کمیسیون", "slug": "cm-shop"}},
}
RATES = {1: 850, 2: 1200}       # product_id → rate_bp from the "catalog"
CAPS: list = []


def _h(sub):
    return {"Authorization": "Bearer " + jwt.encode({"sub": sub, "role": "customer", "type": "access"}, "test-secret", algorithm="HS256")}


def _db():
    return next(app.dependency_overrides[get_db]())


def fake_rules(lines, channel="retail"):
    assert channel == "retail"
    return {"lines": [{**ln, "rate_bp": RATES.get(ln["product_id"], 0), "rule_id": 100 + ln["product_id"], "scope": "category"} for ln in lines],
            "violations": list(CAPS)}


@pytest.fixture(autouse=True)
def _setup(monkeypatch):
    monkeypatch.setattr(offers_mod, "fetch_offers", lambda ids: {i: dict(OFFERS[int(i)]) for i in ids if i and int(i) in OFFERS})
    monkeypatch.setattr(dc_mod, "fetch_quote", fake_quote)
    monkeypatch.setattr(cm_mod, "fetch_rules", fake_rules)
    monkeypatch.setattr(settings, "vendor_events_inline", False)
    for pid in (1, 2, 3):
        base.FakeClient.catalog[pid] = {"id": pid, "sku": f"S{pid}", "name_fa": f"کالا {pid}", "price_toman": 1000, "stock": 50, "on_hand": 50,
                                        "reserved": 0, "is_active": True, "deleted_at": None, "platform_offer_id": pid}
    CAPS.clear()
    yield
    from app import commerce
    db = _db()
    commerce.save(db, commerce.CommerceSettings())
    db.close()


def _cart(h, qty=3):
    assert client.post("/cart/items", json={"product_id": 1, "qty": qty, "offer_id": 70}, headers=h).status_code == 200
    assert client.post("/cart/items", json={"product_id": 2, "qty": 1}, headers=h).status_code == 200


def test_phase3a_commission_snapshot_on_lines_and_suborders():
    h = _h("301")
    _cart(h)
    r = base.checkout_with_saved_address(client, "/checkout", json={"shipping_address": "تهران", "vendor_modes": {"21": "vendor_direct"}}, headers=h)
    assert r.status_code == 200, r.text
    o = r.json()
    assert o["payment_expires_at"]
    db = _db()
    vos = {v.vendor_id: v for v in db.query(VendorOrder).filter(VendorOrder.order_id == o["id"])}
    items = {i.product_id: i for i in db.query(OrderItem).filter(OrderItem.order_id == o["id"])}
    # seller line: 3 × 1999 = 5997 × 8.5% = 509.745 → 510 (half up); shipping (50) never commissioned
    assert items[1].commission_rate_bp == 850 and items[1].commission_toman == 510 and items[1].commission_rule_id == 101
    assert vos[21].commission_toman == 510 and vos[21].shipping_toman == 50
    snap = json.loads(vos[21].commission_json)
    assert snap["basis"] == "items" and snap["channel"] == "retail" and snap["lines"][0]["rate_bp"] == 850
    # platform's own line: no commission even if a rate exists
    assert items[2].commission_rate_bp == 0 and items[2].commission_toman == 0 and vos[settings.platform_vendor_id].commission_toman == 0
    # rules changed later → the order keeps its snapshot
    RATES[1] = 100
    db.expire_all()
    assert db.query(VendorOrder).filter(VendorOrder.id == vos[21].id).one().commission_toman == 510
    RATES[1] = 850
    # the vendor snapshot (outbox) carries the commission
    from app.vendor_orders import snapshot
    s = snapshot(db.query(VendorOrder).filter(VendorOrder.id == vos[21].id).one())
    assert s["commission_toman"] == 510 and s["items"][0]["commission_rate_bp"] == 850
    db.close()


def test_phase3a_caps_age_confirmation_and_rules_outage(monkeypatch):
    h = _h("302")
    _cart(h, qty=5)
    CAPS.append({"category_id": 1, "max_qty": 4, "qty": 5, "message_fa": "حداکثر ۴ عدد از «سیگار» در هر سفارش مجاز است (در سبد شما ۵ عدد)."})
    r = base.checkout_with_saved_address(client, "/checkout", json={"shipping_address": "تهران"}, headers=h)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "qty_cap" and "۴" in r.json()["detail"]["message_fa"]
    CAPS.clear()
    from app import commerce
    db = _db()
    commerce.save(db, commerce.CommerceSettings.model_validate({"compliance": {"age_confirm_required": True}}))
    db.close()
    assert client.get("/checkout-config").json()["compliance"]["age_confirm_required"] is True
    r = base.checkout_with_saved_address(client, "/checkout", json={"shipping_address": "تهران"}, headers=h)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "age_confirm_required"
    def down(lines, channel="retail"):
        from fastapi import HTTPException
        raise HTTPException(503, detail={"code": "rules_unavailable", "message_fa": "x"})
    monkeypatch.setattr(cm_mod, "fetch_rules", down)
    assert base.checkout_with_saved_address(client, "/checkout", json={"shipping_address": "تهران", "age_confirmed": True}, headers=h).status_code == 503
    monkeypatch.setattr(cm_mod, "fetch_rules", fake_rules)
    r = base.checkout_with_saved_address(client, "/checkout", json={"shipping_address": "تهران", "age_confirmed": True}, headers=h)
    assert r.status_code == 200, r.text
    db = _db()
    assert db.query(Order).filter(Order.id == r.json()["id"]).one().age_confirmed_at is not None
    db.close()


def test_phase3a_unpaid_expiry_payable_and_recon():
    h = _h("303")
    _cart(h, qty=1)
    o = base.checkout_with_saved_address(client, "/checkout", json={"shipping_address": "تهران", "vendor_modes": {"21": "vendor_direct"}}, headers=h).json()
    p = client.get(f"/internal/orders/{o['id']}/payable", headers=IH).json()
    assert p["payable"] is True and p["total_toman"] == o["total_toman"] and p["user_id"] == 303
    assert client.get(f"/internal/orders/{o['id']}/payable").status_code == 403
    from app.payment_expiry import expire_unpaid
    db = _db()
    now = datetime.now(timezone.utc)
    expire_unpaid(db, now=now)  # unrelated expired test orders may also be swept
    assert db.query(Order).filter_by(id=o["id"]).one().status in {"pending", "pending_payment"}
    assert expire_unpaid(db, now=datetime.now(timezone.utc) + timedelta(hours=2)) >= 1
    db.close()
    db = _db()
    row = db.query(Order).filter(Order.id == o["id"]).one()
    assert row.status == "cancelled" and row.paid_at is None
    assert {v.status for v in db.query(VendorOrder).filter(VendorOrder.order_id == o["id"])} == {"cancelled"}
    db.close()
    assert client.get(f"/internal/orders/{o['id']}/payable", headers=IH).json()["reason"] == "not_pending"
    r = client.post(f"/internal/mark-paid/{o['id']}", headers=IH)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "order_not_payable"
    # a paid order shows up in the reconciliation feed
    _cart(h, qty=1)
    o2 = base.checkout_with_saved_address(client, "/checkout", json={"shipping_address": "تهران", "vendor_modes": {"21": "vendor_direct"}}, headers=h).json()
    assert client.post(f"/internal/mark-paid/{o2['id']}", headers=IH).status_code == 200
    assert client.get(f"/internal/orders/{o2['id']}/payable", headers=IH).json()["reason"] == "paid"
    now = datetime.now(timezone.utc)
    feed = client.get("/internal/payments-recon", params={"date_from": (now - timedelta(hours=1)).isoformat(),
                                                          "date_to": (now + timedelta(hours=1)).isoformat()}, headers=IH).json()["orders"]
    assert any(x["id"] == o2["id"] and x["total_toman"] == o2["total_toman"] for x in feed)
    assert all(x["id"] != o["id"] for x in feed)


def test_phase3a_fixed_platform_service_fee_per_suborder():
    from app import commerce
    db = _db()
    commerce.save(db, commerce.CommerceSettings.model_validate({"platform_fees": {"platform_warehouse_toman": 3000, "platform_fulfilment_toman": 7000}}))
    db.close()
    fees = client.get("/internal/platform-fees", headers=IH).json()
    assert fees["platform_fulfilment_toman"] == 7000 and fees["basis"] == "fixed_per_suborder"
    assert client.get("/internal/platform-fees").status_code == 403
    assert "platform_fees" not in client.get("/checkout-config").json()       # not shown to customers
    h = _h("304")
    assert client.post("/cart/items", json={"product_id": 2, "qty": 4, "offer_id": 71}, headers=h).status_code == 200
    assert client.post("/cart/items", json={"product_id": 1, "qty": 2, "offer_id": 70}, headers=h).status_code == 200
    assert client.post("/cart/items", json={"product_id": 3, "qty": 1}, headers=h).status_code == 200
    r = base.checkout_with_saved_address(client, "/checkout", json={"shipping_address": "تهران", "vendor_modes": {"21": "vendor_direct", "22": "platform_fulfilment"}}, headers=h)
    assert r.status_code == 200, r.text
    db = _db()
    vos = {v.vendor_id: v for v in db.query(VendorOrder).filter(VendorOrder.order_id == r.json()["id"])}
    assert vos[22].fulfillment_mode == "platform_fulfilment"
    assert vos[22].service_fee_toman == 7000                                  # fixed, independent of qty (4)
    assert vos[21].service_fee_toman == 0                                     # vendor_direct pays no platform fee
    assert vos[settings.platform_vendor_id].service_fee_toman == 0            # platform's own warehouse sub-order
    assert json.loads(vos[22].commission_json)["service_fee"] == {"basis": "fixed_per_suborder", "mode": "platform_fulfilment", "fee_toman": 7000}
    # commission still on item price only: 4 × 1000 × 12% = 480
    assert vos[22].commission_toman == 480
    # later fee change never touches the snapshot
    commerce.save(db, commerce.CommerceSettings())
    db.expire_all()
    assert db.query(VendorOrder).filter(VendorOrder.id == vos[22].id).one().service_fee_toman == 7000
    from app.vendor_orders import snapshot
    assert snapshot(db.query(VendorOrder).filter(VendorOrder.id == vos[22].id).one())["service_fee_toman"] == 7000
    db.close()


_ADDRESS_GUARD_CHECKOUTS = [
    pytest.param({"quote_id": 999}, id="quote"),
    pytest.param({"channel": "wholesale"}, id="wholesale"),
]


@pytest.mark.parametrize("checkout_payload", _ADDRESS_GUARD_CHECKOUTS)
def test_quote_and_wholesale_checkout_require_saved_address(checkout_payload):
    response = client.post("/checkout", json=checkout_payload, headers=_h("901"))

    assert response.status_code == 422, response.text
    assert response.json()["detail"]["code"] == "address_required"


@pytest.mark.parametrize("checkout_payload", _ADDRESS_GUARD_CHECKOUTS)
def test_quote_and_wholesale_checkout_reject_another_users_address(checkout_payload):
    owner_headers = _h("902")
    saved = client.post("/addresses", json={
        "label": "آدرس آزمون",
        "full_name": "گیرندهٔ آزمون",
        "phone": "۰۹۱۲-۳۴۵۶۷۸۹",
        "province": "تهران",
        "city": "تهران",
        "line1": "نشانی آزمایشی، پلاک ۱",
        "postal_code": "۱۲۳۴۵-۶۷۸۹۰",
        "is_default": True,
    }, headers=owner_headers)
    assert saved.status_code == 200, saved.text

    response = client.post(
        "/checkout",
        json={**checkout_payload, "address_id": saved.json()["id"]},
        headers=_h("903"),
    )

    assert response.status_code == 422, response.text
    assert response.json()["detail"]["code"] == "address_invalid"

