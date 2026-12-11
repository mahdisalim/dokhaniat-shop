"""Phase 1: offer-bound cart lines, per-vendor sub-orders, lifecycle API and event outbox."""
import json

import jwt

from conftest import INTERNAL_HEADERS
import test_orders as base  # noqa: F401  (sets up app, fake catalog client, sqlite)
from app.config import settings
from app.db import get_db
from app.main import app
import app.offers as offers_mod

client = base.client

import pytest  # noqa: E402
import app.delivery_checkout as dc_mod  # noqa: E402


def fake_quote(city, groups):
    """Catalog /internal/shipping/quote stand-in: vendor_direct 50 toman, pickup free."""
    out = {}
    for g in groups:
        opts = []
        for m in g["modes"]:
            if m == "vendor_direct":
                opts.append({"mode": m, "label_fa": "ارسال توسط فروشنده", "available": True, "fee_toman": 50,
                             "eta_days_min": 1, "eta_days_max": 3, "terms_fa": "شرایط آزمایشی", "platform": False})
            elif m == "in_person_pickup":
                opts.append({"mode": m, "label_fa": "تحویل حضوری", "available": True, "fee_toman": 0,
                             "pickup": {"address": "نشانی آزمایشی"}, "platform": False})
        out[int(g["vendor_id"])] = opts
    return out


@pytest.fixture(autouse=True)
def _quote(monkeypatch):
    monkeypatch.setattr(dc_mod, "fetch_quote", fake_quote)

OFFER = {
    "id": 50, "product_id": 1, "vendor_id": 9, "price_toman": 800, "available": 5, "is_active": True,
    "vendor_status": "active", "mirrors_product": False, "fulfillment_modes": ["vendor_shipping", "in_person_pickup"],
    "vendor": {"id": 9, "name_fa": "فروشگاه آزمایشی", "slug": "test-shop"},
}


def _h(sub="21"):
    token = jwt.encode({"sub": sub, "role": "customer", "type": "access"}, "test-secret", algorithm="HS256")
    return {"Authorization": f"Bearer {token}"}


def _db():
    gen = app.dependency_overrides[get_db]()
    return next(gen)


def test_offer_cart_checkout_suborder_lifecycle(monkeypatch):
    # This lifecycle regression covers pickup orders that were already open when W0 is deployed.
    monkeypatch.setattr(settings, "vendor_pickup_enabled", True)
    monkeypatch.setattr(offers_mod, "fetch_offers", lambda ids: {50: dict(OFFER)} if 50 in [int(i) for i in ids if i] else {})
    monkeypatch.setattr(settings, "vendor_events_inline", False)
    base.FakeClient.catalog[1] = {"id": 1, "sku": "DEMO", "name_fa": "نمونه", "price_toman": 1000, "stock": 10, "on_hand": 10,
                                  "reserved": 0, "is_active": True, "deleted_at": None, "platform_offer_id": 1}
    h = _h()
    r = client.post("/cart/items", json={"product_id": 1, "qty": 2, "offer_id": 50}, headers=h)
    assert r.status_code == 200, r.text
    line = r.json()["items"][0]
    assert line["unit_price_toman"] == 800 and line["offer_id"] == 50 and line["vendor_name_fa"] == "فروشگاه آزمایشی"
    # over the offer's stock
    assert client.post("/cart/items", json={"product_id": 1, "qty": 10, "offer_id": 50}, headers=h).status_code in (400, 409)
    r = client.post("/checkout", json={"shipping_address": "تهران", "vendor_modes": {"9": "in_person_pickup"}}, headers=h)
    assert r.status_code == 200, r.text
    order = r.json()
    # The order exists before W0 is disabled; its already-open fulfillment must still complete.
    monkeypatch.setattr(settings, "vendor_pickup_enabled", False)
    assert order["total_toman"] >= 1600
    [vo] = order["vendor_orders"]
    assert vo["vendor_id"] == 9 and vo["status"] == "new" and vo["fulfillment_mode"] == "in_person_pickup"
    assert vo["vendor_name_fa"] == "فروشگاه آزمایشی"
    assert order["items"][0]["offer_id"] == 50
    vid = vo["id"]

    from app.models import EventOutbox
    db = _db()
    evs = db.query(EventOutbox).filter(EventOutbox.aggregate_id == vid).all()
    assert len(evs) == 1 and json.loads(evs[0].payload_json)["payment_status"] == "unpaid"

    # cannot accept before payment
    st = lambda body: client.post(f"/internal/vendor-orders/{vid}/status", json=body, headers=INTERNAL_HEADERS)
    assert st({"vendor_id": 9, "status": "accepted"}).status_code == 409
    assert st({"vendor_id": 8, "status": "accepted"}).status_code == 404
    assert client.post(f"/internal/mark-paid/{order['id']}", headers=INTERNAL_HEADERS).status_code == 200
    r = st({"vendor_id": 9, "status": "accepted"})
    assert r.status_code == 200 and r.json()["payment_status"] == "paid"
    assert st({"vendor_id": 9, "status": "shipped"}).status_code == 409  # pickup order
    assert st({"vendor_id": 9, "status": "ready_for_pickup"}).status_code == 200
    assert st({"vendor_id": 9, "status": "accepted"}).status_code == 409
    assert st({"vendor_id": 9, "status": "delivered"}).status_code == 422  # handover check required
    r = st({"vendor_id": 9, "status": "delivered", "handover": {"checked": True, "visible_defect_note": ""}})
    assert r.json()["status"] == "delivered" and r.json()["version"] >= 4
    assert r.json()["handover"]["checked"] is True and r.json()["liability_leg"] == "customer"

    # customer sees per-sub-order status
    mine = client.get("/orders/mine", headers=h).json()
    got = next(o for o in mine if o["id"] == order["id"])
    assert got["vendor_orders"][0]["status"] == "delivered"
    assert got["vendor_orders"][0]["status_fa"]

    # vendor resync list + delivery to the webhook
    rows = client.get("/internal/vendor-orders", params={"vendor_id": 9}, headers=INTERNAL_HEADERS).json()
    assert any(r["id"] == vid for r in rows)
    monkeypatch.setattr(settings, "vendor_events_url", "http://vendor.test/internal/events")
    r = client.post("/internal/events/redeliver", headers=INTERNAL_HEADERS)
    assert r.json()["delivered"] >= 4
    db.expire_all()
    assert all(e.status == "delivered" for e in db.query(EventOutbox).filter(EventOutbox.aggregate_id == vid))
    db.close()


def test_vendor_shipping_requires_tracking(monkeypatch):
    offer = dict(OFFER, fulfillment_modes=["vendor_shipping"])
    monkeypatch.setattr(offers_mod, "fetch_offers", lambda ids: {50: offer} if ids else {})
    monkeypatch.setattr(settings, "vendor_events_inline", False)
    h = _h("22")
    assert client.post("/cart/items", json={"product_id": 1, "qty": 1, "offer_id": 50}, headers=h).status_code == 200
    order = client.post("/checkout", json={"shipping_address": "شیراز"}, headers=h).json()
    vid = order["vendor_orders"][0]["id"]
    assert order["vendor_orders"][0]["fulfillment_mode"] == "vendor_direct"
    assert order["vendor_orders"][0]["shipping_toman"] == 50 and order["shipping_toman"] == 50
    client.post(f"/internal/mark-paid/{order['id']}", headers=INTERNAL_HEADERS)
    st = lambda body: client.post(f"/internal/vendor-orders/{vid}/status", json=body, headers=INTERNAL_HEADERS)
    assert st({"vendor_id": 9, "status": "accepted"}).status_code == 200
    assert st({"vendor_id": 9, "status": "ready_for_pickup"}).status_code == 409
    assert st({"vendor_id": 9, "status": "shipped"}).status_code == 422
    r = st({"vendor_id": 9, "status": "shipped", "tracking_code": "TRK-9"})
    assert r.status_code == 200 and r.json()["tracking_code"] == "TRK-9"
    admin = jwt.encode({"sub": "1", "role": "super_admin", "type": "access"}, "test-secret", algorithm="HS256")
    rows = client.get("/admin/vendor-orders", params={"vendor_id": 9}, headers={"Authorization": f"Bearer {admin}"})
    assert rows.status_code == 200 and any(x["id"] == vid for x in rows.json())


def test_switching_seller_replaces_line(monkeypatch):
    monkeypatch.setattr(offers_mod, "fetch_offers", lambda ids: {50: dict(OFFER)} if ids else {})
    h = _h("23")
    client.post("/cart/items", json={"product_id": 1, "qty": 3}, headers=h)
    r = client.post("/cart/items", json={"product_id": 1, "qty": 1, "offer_id": 50}, headers=h).json()
    assert len(r["items"]) == 1 and r["items"][0]["qty"] == 1 and r["items"][0]["offer_id"] == 50
    assert client.post("/cart/items", json={"product_id": 1, "qty": 1, "offer_id": 77}, headers=h).status_code == 400


def test_suborder_moves_its_own_stock(monkeypatch):
    """Vendor accept commits the offer reservation, cancel after accept restocks it; the parent order's
    admin lifecycle only moves platform lines; admin cancel cascades to open vendor sub-orders."""
    import app.inventory_client as inv
    calls = []
    real = inv.inventory_call
    monkeypatch.setattr(inv, "inventory_call", lambda action, order, items=None: (calls.append((action, items)), real(action, order, items))[1])
    monkeypatch.setattr(offers_mod, "fetch_offers", lambda ids: {50: dict(OFFER)} if ids else {})
    monkeypatch.setattr(settings, "vendor_events_inline", False)
    h = _h("24")
    assert client.post("/cart/items", json={"product_id": 1, "qty": 2, "offer_id": 50}, headers=h).status_code == 200
    order = client.post("/checkout", json={"shipping_address": "تبریز"}, headers=h).json()
    vid = order["vendor_orders"][0]["id"]
    st = lambda body: client.post(f"/internal/vendor-orders/{vid}/status", json=body, headers=INTERNAL_HEADERS)
    client.post(f"/internal/mark-paid/{order['id']}", headers=INTERNAL_HEADERS)
    calls.clear()
    assert st({"vendor_id": 9, "status": "accepted"}).status_code == 200
    assert calls == [("commit", [{"product_id": 1, "qty": 2, "offer_id": 50}])]
    # admin accepts the parent: no platform lines, so no second commit
    admin = {"Authorization": "Bearer " + jwt.encode({"sub": "1", "role": "super_admin", "type": "access"}, "test-secret", algorithm="HS256")}
    calls.clear()
    assert client.patch(f"/admin/orders/{order['id']}", json={"status": "accepted"}, headers=admin).status_code == 200
    assert calls == []
    # admin cancels the order: the open sub-order is cancelled and its committed stock restocked
    r = client.patch(f"/admin/orders/{order['id']}", json={"status": "cancelled", "note": "درخواست مشتری"}, headers=admin)
    assert r.status_code == 200, r.text
    assert calls == [("restock", [{"product_id": 1, "qty": 2, "offer_id": 50}])]
    rows = client.get("/internal/vendor-orders", params={"vendor_id": 9}, headers=INTERNAL_HEADERS).json()
    assert next(x for x in rows if x["id"] == vid)["status"] == "cancelled"


def test_retail_cart_rejects_wholesale_offer(monkeypatch):
    monkeypatch.setattr(offers_mod, "fetch_offers", lambda ids: {50: dict(OFFER, sale_mode="wholesale")})
    base.FakeClient.catalog[1] = {
        "id": 1, "sku": "DEMO", "name_fa": "نمونه", "price_toman": 1000, "stock": 10,
        "on_hand": 10, "reserved": 0, "is_active": True, "deleted_at": None, "platform_offer_id": 1,
    }
    response = client.post("/cart/items", json={"product_id": 1, "qty": 1, "offer_id": 50}, headers=_h("81"))
    assert response.status_code == 422 and response.json()["detail"]["code"] == "offer_not_retail"
