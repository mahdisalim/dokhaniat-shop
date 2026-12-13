"""Phase 2b: four delivery modes at checkout, platform fulfilment (collection → hub → one consolidated
parcel), liability legs, SLA and the returns policy (window, reasons, pickup visible-defect rule,
decider, escalation, at-fault party, refund record)."""
from datetime import datetime, timedelta, timezone

import jwt
import pytest

from conftest import INTERNAL_HEADERS as IH
import test_orders as base  # noqa: F401
from test_vendor_suborders import fake_quote
from app.config import settings
from app.db import get_db
from app.main import app
import app.offers as offers_mod
import app.delivery_checkout as dc_mod

client = base.client
OFFERS = {
    60: {"id": 60, "product_id": 1, "vendor_id": 11, "price_toman": 900, "available": 5, "is_active": True, "vendor_status": "active",
         "mirrors_product": False, "fulfillment_modes": ["platform_fulfilment", "vendor_direct"],
         "vendor": {"id": 11, "name_fa": "فروشندهٔ انبارسپار", "slug": "pf-shop"}},
    61: {"id": 61, "product_id": 3, "vendor_id": 12, "price_toman": 700, "available": 5, "is_active": True, "vendor_status": "active",
         "mirrors_product": False, "fulfillment_modes": ["in_person_pickup", "vendor_direct"],
         "vendor": {"id": 12, "name_fa": "فروشندهٔ حضوری", "slug": "pk-shop"}},
}


def _h(sub):
    return {"Authorization": "Bearer " + jwt.encode({"sub": sub, "role": "customer", "type": "access"}, "test-secret", algorithm="HS256")}


ADMIN = {"Authorization": "Bearer " + jwt.encode({"sub": "1", "role": "super_admin", "type": "access", "name": "اپراتور"}, "test-secret", algorithm="HS256")}


def test_internal_delivery_capability_follows_checkout_flag(monkeypatch):
    assert client.get("/internal/capabilities/delivery").status_code == 403
    assert client.get("/internal/capabilities/delivery", headers=IH).json() == {"vendor_pickup_enabled": False}
    monkeypatch.setattr(settings, "vendor_pickup_enabled", True)
    assert client.get("/internal/capabilities/delivery", headers=IH).json() == {"vendor_pickup_enabled": True}


def _db():
    return next(app.dependency_overrides[get_db]())


@pytest.fixture(autouse=True)
def _setup(monkeypatch):
    monkeypatch.setattr(settings, "vendor_pickup_enabled", False)
    monkeypatch.setattr(offers_mod, "fetch_offers", lambda ids: {i: dict(OFFERS[int(i)]) for i in ids if i and int(i) in OFFERS})
    monkeypatch.setattr(dc_mod, "fetch_quote", fake_quote)
    monkeypatch.setattr(settings, "vendor_events_inline", False)
    for pid, name in ((1, "نمونه"), (2, "کالای انبار"), (3, "کالای حضوری")):
        base.FakeClient.catalog[pid] = {"id": pid, "sku": f"S{pid}", "name_fa": name, "price_toman": 1000, "stock": 50, "on_hand": 50,
                                        "reserved": 0, "is_active": True, "deleted_at": None, "platform_offer_id": pid}
    from app import commerce
    db = _db()
    commerce.save(db, commerce.CommerceSettings.model_validate(
        {"shipping": {"enabled": True, "methods": [{"code": "post", "label_fa": "پست", "fee_toman": 30}]}}))
    db.close()
    yield
    db = _db()
    commerce.save(db, commerce.CommerceSettings())
    db.close()


def test_fulfilment_consolidated_parcel_and_platform_return():
    h = _h("41")
    assert client.post("/cart/items", json={"product_id": 1, "qty": 1, "offer_id": 60}, headers=h).status_code == 200
    assert client.post("/cart/items", json={"product_id": 2, "qty": 2}, headers=h).status_code == 200
    # delivery options: one card per seller, vendor_direct priced by the vendor, one platform parcel fee
    r = client.post("/checkout/delivery-options", json={"vendor_modes": {"11": "vendor_direct"}, "shipping_method": "post"}, headers=h)
    assert r.status_code == 200, r.text
    d = r.json()
    assert {g["vendor_id"] for g in d["groups"]} == {1, 11}
    g11 = next(g for g in d["groups"] if g["vendor_id"] == 11)
    assert [o["mode"] for o in g11["options"]] == ["platform_fulfilment", "vendor_direct"] and g11["chosen"] == "vendor_direct"
    assert d["breakdown"]["shipping_toman"] == 30 + 50 and d["platform_parcel"]["needed"] is True
    d = client.post("/checkout/delivery-options", json={"vendor_modes": {"11": "platform_fulfilment"}, "shipping_method": "post"}, headers=h).json()
    assert d["breakdown"]["shipping_toman"] == 30  # both sellers ride in one platform parcel → one fee
    order = base.checkout_with_saved_address(client, "/checkout", json={"shipping_address": "تهران", "shipping_method": "post",
                                           "vendor_modes": {"11": "platform_fulfilment"}}, headers=h).json()
    assert order["shipping_toman"] == 30 and order["total_toman"] == 900 + 2000 + 30
    vos = {v["vendor_id"]: v for v in order["vendor_orders"]}
    assert vos[11]["fulfillment_mode"] == "platform_fulfilment" and vos[1]["fulfillment_mode"] == "platform_warehouse"
    pf, wh = vos[11]["id"], vos[1]["id"]
    assert client.post(f"/internal/mark-paid/{order['id']}", headers=IH).status_code == 200

    st = lambda vid, body: client.post(f"/internal/vendor-orders/{vid}/status", json=body, headers=IH)
    assert st(pf, {"vendor_id": 11, "status": "accepted"}).status_code == 200
    r = st(pf, {"vendor_id": 11, "status": "awaiting_collection"})
    assert r.status_code == 200 and r.json()["handover_due_at"] and r.json()["sla"]["kind"] == "handover"
    assert r.json()["liability_leg"] == "vendor"
    assert st(pf, {"vendor_id": 11, "status": "collected"}).status_code == 409  # hub staff only
    assert st(pf, {"vendor_id": 11, "status": "shipped", "tracking_code": "X1"}).status_code == 409
    assert st(wh, {"vendor_id": 1, "status": "accepted"}).status_code == 409  # platform's own: staff only

    ops = lambda vid, s, note="": client.post(f"/admin/hub/suborders/{vid}/status", json={"status": s, "note": note}, headers=ADMIN)
    assert ops(wh, "accepted").status_code == 200
    assert ops(wh, "packed").status_code == 200
    assert ops(wh, "shipped").status_code == 409  # parcel only

    b = client.get("/admin/hub/board", headers=ADMIN).json()
    assert any(g["vendor_id"] == 11 for g in b["awaiting_collection"])
    assert client.post("/admin/hub/shipments", json={"order_id": order["id"]}, headers=ADMIN).json()["detail"]["code"] == "not_all_ready"
    assert client.post("/admin/hub/shipments", json={"order_id": order["id"], "partial": True}, headers=ADMIN).json()["detail"]["code"] == "consolidation_wait"

    c = client.post("/admin/hub/collections", json={"vendor_id": 11, "scheduled_for": "2026-12-01", "courier": "پیک"}, headers=ADMIN)
    assert c.status_code == 200, c.text
    cid = c.json()["id"]
    assert st(pf, {"vendor_id": 11, "status": "awaiting_collection"}).status_code == 409
    snap = client.get(f"/internal/vendor-orders/{pf}", params={"vendor_id": 11}, headers=IH).json()
    assert snap["collection"]["scheduled_for"].startswith("2026-12-01")
    r = client.post(f"/admin/hub/collections/{cid}/picked-up", json={"failed": []}, headers=ADMIN)
    assert r.json()["status"] == "picked_up"
    snap = client.get(f"/internal/vendor-orders/{pf}", params={"vendor_id": 11}, headers=IH).json()
    assert snap["status"] == "collected" and snap["liability_leg"] == "platform"
    assert client.post(f"/admin/hub/receive/{pf}", json={"result": "hub_rejected"}, headers=ADMIN).status_code == 422  # reason
    assert client.post(f"/admin/hub/receive/{pf}", json={"result": "at_hub"}, headers=ADMIN).status_code == 200
    b = client.get("/admin/hub/board", headers=ADMIN).json()
    row = next(x for x in b["consolidation"] if x["order_id"] == order["id"])
    assert row["ready"] is True
    s = client.post("/admin/hub/shipments", json={"order_id": order["id"]}, headers=ADMIN).json()
    assert s["shipping_toman"] == 30 and len(s["suborders"]) == 2
    assert client.post(f"/admin/hub/shipments/{s['id']}/deliver", headers=ADMIN).status_code == 409
    r = client.post(f"/admin/hub/shipments/{s['id']}/ship", json={"carrier": "post", "tracking_code": "PKG-123"}, headers=ADMIN)
    assert r.json()["status"] == "shipped" and all(x["status"] == "shipped" for x in r.json()["suborders"])
    assert client.post(f"/admin/hub/shipments/{s['id']}/deliver", headers=ADMIN).json()["status"] == "delivered"
    dl = client.get(f"/orders/{order['id']}/delivery", headers=h).json()
    assert all(x["status"] == "delivered" and x["shipment"]["tracking_code"] == "PKG-123" for x in dl["suborders"])
    hist = client.get(f"/admin/vendor-orders/{pf}/history", headers=ADMIN).json()
    assert [x["liability_leg"] for x in hist][-1] == "customer" and "platform" in [x["liability_leg"] for x in hist]

    # ---- returns on a platform-mode sub-order: platform decides, fault follows the leg
    el = client.get(f"/orders/{order['id']}/return-eligibility", headers=h).json()
    e = next(x for x in el["suborders"] if x["vendor_order_id"] == pf)
    assert e["eligible"] and e["decider"] == "platform" and {r["code"] for r in e["reasons"]} >= {"damaged", "counterfeit"}
    assert "change_of_mind" not in {r["code"] for r in e["reasons"]}
    item = e["items"][0]["order_item_id"]
    bad = client.post(f"/orders/{order['id']}/returns", json={"vendor_order_id": pf, "reason_code": "change_of_mind",
                                                               "opened": False, "items": [{"order_item_id": item, "qty": 1}]}, headers=h)
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "reason_not_allowed"
    assert client.post(f"/orders/{order['id']}/returns", json={"vendor_order_id": pf, "reason_code": "damaged",
                                                                "items": [{"order_item_id": item, "qty": 2}]}, headers=h).status_code == 422
    rr = client.post(f"/orders/{order['id']}/returns", json={"vendor_order_id": pf, "reason_code": "damaged", "reason_text": "جعبه له شده",
                                                              "items": [{"order_item_id": item, "qty": 1}]}, headers=h)
    assert rr.status_code == 200, rr.text
    rid = rr.json()["id"]
    assert rr.json()["decider"] == "platform"
    dec = lambda body: client.post(f"/internal/returns/{rid}/decision", json={"vendor_id": 11, **body}, headers=IH)
    assert dec({"action": "approve"}).status_code == 403
    a = client.post(f"/admin/returns/{rid}/decision", json={"action": "approve", "resolution": "refund"}, headers=ADMIN).json()
    assert a["status"] == "approved" and a["at_fault"] == "platform" and a["cost_bearer"] == "platform" and a["refund_toman"] == 900
    assert client.post(f"/returns/{rid}/tracking", json={"return_tracking": "RET-1"}, headers=h).json()["status"] == "return_in_transit"
    ad = lambda body: client.post(f"/admin/returns/{rid}/decision", json=body, headers=ADMIN)
    assert ad({"action": "complete"}).status_code == 409
    assert ad({"action": "received"}).json()["status"] == "received"
    assert ad({"action": "complete"}).json()["status"] == "refund_pending"
    assert ad({"action": "refunded"}).status_code == 422
    done = ad({"action": "refunded", "refund_reference": "MANUAL-1"}).json()
    assert done["status"] == "refunded" and done["refund_status"] == "refunded"
    # nothing left to return on that line
    el = client.get(f"/orders/{order['id']}/return-eligibility", headers=h).json()
    assert next(x for x in el["suborders"] if x["vendor_order_id"] == pf)["eligible"] is False
    # window: 8 days after delivery the platform line is no longer returnable
    from app.models import VendorOrder
    db = _db()
    v = db.get(VendorOrder, wh)
    v.delivered_at = datetime.now(timezone.utc) - timedelta(days=settings.return_window_days + 1)
    db.commit(); db.close()
    late = client.post(f"/orders/{order['id']}/returns", json={"vendor_order_id": wh, "reason_code": "expired",
                                                                "items": [{"order_item_id": next(x for x in el["suborders"] if x["vendor_order_id"] == wh)["items"][0]["order_item_id"], "qty": 1}]}, headers=h)
    assert late.status_code == 409 and late.json()["detail"]["code"] == "not_eligible"
    from app.models import EventOutbox
    db = _db()
    assert db.query(EventOutbox).filter(EventOutbox.event_type == "return.upsert", EventOutbox.aggregate_id == rid).count() >= 5
    db.close()


def test_pickup_handover_visible_defect_rule_vendor_decision_and_escalation(monkeypatch):
    # Preserve coverage for already-open pickup orders and their existing lifecycle.
    monkeypatch.setattr(settings, "vendor_pickup_enabled", True)
    h = _h("42")
    assert client.post("/cart/items", json={"product_id": 3, "qty": 2, "offer_id": 61}, headers=h).status_code == 200
    d = client.post("/checkout/delivery-options", json={"vendor_modes": {"12": "in_person_pickup"}}, headers=h).json()
    g = d["groups"][0]
    assert g["chosen"] == "in_person_pickup" and d["platform_parcel"]["needed"] is False
    assert d["breakdown"]["shipping_toman"] == 0  # pickup is free and no platform parcel → no store fee
    order = base.checkout_with_saved_address(client, "/checkout", json={"shipping_address": "اصفهان", "vendor_modes": {"12": "in_person_pickup"}}, headers=h).json()
    # Existing pickup order lifecycle remains available after new pickup orders are disabled.
    monkeypatch.setattr(settings, "vendor_pickup_enabled", False)
    assert order["shipping_toman"] == 0 and order["total_toman"] == 1400
    vo = order["vendor_orders"][0]["id"]
    client.post(f"/internal/mark-paid/{order['id']}", headers=IH)
    st = lambda body: client.post(f"/internal/vendor-orders/{vo}/status", json={"vendor_id": 12, **body}, headers=IH)
    r = st({"status": "accepted"})
    assert r.json()["sla"]["kind"] == "ship" and r.json()["sla"]["breached"] is False
    assert st({"status": "ready_for_pickup"}).status_code == 200
    assert st({"status": "delivered", "handover": {"checked": True, "visible_defect_note": ""}}).status_code == 200
    el = client.get(f"/orders/{order['id']}/return-eligibility", headers=h).json()["suborders"][0]
    assert el["pickup_visible_rule"] is True and {r["code"] for r in el["reasons"]} == {"expired", "counterfeit"}
    item = el["items"][0]["order_item_id"]
    r = client.post(f"/orders/{order['id']}/returns", json={"vendor_order_id": vo, "reason_code": "damaged",
                                                             "items": [{"order_item_id": item, "qty": 1}]}, headers=h)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "visible_defect_at_handover"
    r = client.post(f"/orders/{order['id']}/returns", json={"vendor_order_id": vo, "reason_code": "counterfeit", "reason_text": "کد اصالت نامعتبر",
                                                             "items": [{"order_item_id": item, "qty": 1}]}, headers=h)
    assert r.status_code == 200 and r.json()["decider"] == "vendor"
    rid = r.json()["id"]
    rows = client.get("/internal/returns", params={"vendor_id": 12}, headers=IH).json()
    assert any(x["id"] == rid for x in rows)
    dec = lambda body: client.post(f"/internal/returns/{rid}/decision", json={"vendor_id": 12, **body}, headers=IH)
    assert dec({"action": "reject"}).status_code == 422  # reason required
    assert client.post(f"/admin/returns/{rid}/decision", json={"action": "approve"}, headers=ADMIN).status_code == 409  # vendor first
    assert dec({"action": "reject", "note": "کالا اصل است"}).json()["status"] == "rejected"
    assert client.post(f"/returns/{rid}/escalate", json={"note": "کد اصالت در سامانه نامعتبر است"}, headers=h).json()["status"] == "escalated"
    assert dec({"action": "approve"}).status_code == 403  # escalated → platform decides
    a = client.post(f"/admin/returns/{rid}/decision", json={"action": "approve", "resolution": "replace"}, headers=ADMIN).json()
    assert a["status"] == "approved" and a["at_fault"] == "vendor" and a["refund_toman"] == 0
    assert client.post(f"/returns/{rid}/escalate", json={"note": "دوباره"}, headers=h).status_code == 409


def test_seller_pickup_hidden_and_rejected_for_new_orders(monkeypatch):
    monkeypatch.setattr(settings, "vendor_pickup_enabled", False)
    h = _h("43")
    assert client.post("/cart/items", json={"product_id": 3, "qty": 1, "offer_id": 61}, headers=h).status_code == 200

    options = client.post("/checkout/delivery-options", json={}, headers=h)
    assert options.status_code == 200, options.text
    all_options = [o for group in options.json()["groups"] for o in group["options"]]
    assert all(o["mode"] != "in_person_pickup" for o in all_options)

    explicit = {"vendor_modes": {"12": "in_person_pickup"}}
    for path in ("/checkout/delivery-options", "/checkout"):
        response = client.post(path, json=explicit, headers=h)
        assert response.status_code == 422, response.text
        assert response.json()["detail"]["code"] == "vendor_pickup_disabled"
        assert "تحویل حضوری" in response.json()["detail"]["message_fa"]


def test_vendor_direct_needs_rate_and_unknown_mode_falls_back(monkeypatch):
    monkeypatch.setattr(dc_mod, "fetch_quote", lambda city, groups: {int(g["vendor_id"]): [
        {"mode": "vendor_direct", "available": False, "reason_fa": "فروشنده هنوز هزینهٔ ارسال را ثبت نکرده است", "platform": False},
        {"mode": "in_person_pickup", "available": False, "reason_fa": "نشانی محل تحویل ثبت نشده است", "platform": False}] for g in groups})
    h = _h("43")
    client.post("/cart/items", json={"product_id": 3, "qty": 1, "offer_id": 61}, headers=h)
    d = client.post("/checkout/delivery-options", json={}, headers=h).json()
    assert d["groups"][0]["chosen"] is None and d["unavailable"]
    r = base.checkout_with_saved_address(client, "/checkout", json={"shipping_address": "قم"}, headers=h)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "delivery_unavailable"


def test_phase2b1_pick_vendor_shipping_method_per_seller(monkeypatch):
    seen = {}

    def quote(city, groups):
        seen["groups"] = groups
        out = {}
        for g in groups:
            vid = int(g["vendor_id"])
            base = {"mode": "vendor_direct", "available": True, "platform": False, "reason_fa": ""}
            out[vid] = [
                {**base, "key": "vendor_direct:peyk", "method_id": "peyk", "method_name_fa": "پیک", "label_fa": "پیک",
                 "fee_toman": 60 if vid == 11 else 40, "eta_days_min": 0, "eta_days_max": 1, "pricing": "flat"},
                {**base, "key": "vendor_direct:post", "method_id": "post", "method_name_fa": "پست پیشتاز", "label_fa": "پست پیشتاز",
                 "fee_toman": 45, "eta_days_min": 2, "eta_days_max": 5, "pricing": "weight", "weight_grams": 800},
            ]
            if "in_person_pickup" in g["modes"]:
                out[vid].append({"mode": "in_person_pickup", "key": "in_person_pickup", "available": True, "fee_toman": 0, "platform": False})
        return out
    monkeypatch.setattr(dc_mod, "fetch_quote", quote)
    h = _h("47")
    client.post("/cart/items", json={"product_id": 1, "qty": 2, "offer_id": 60}, headers=h)
    client.post("/cart/items", json={"product_id": 3, "qty": 1, "offer_id": 61}, headers=h)
    d = client.post("/checkout/delivery-options", json={"vendor_modes": {"11": "vendor_direct:post", "12": "vendor_direct"}}, headers=h).json()
    g = {x["vendor_id"]: x for x in d["groups"]}
    assert [o["key"] for o in g[11]["options"]] == ["platform_fulfilment", "vendor_direct:peyk", "vendor_direct:post"]
    assert g[11]["chosen"] == "vendor_direct:post" and g[12]["chosen"] == "vendor_direct:peyk"  # mode-only -> first method
    # the quote gets items with offer ids (for package weight)
    q11 = next(x for x in seen["groups"] if x["vendor_id"] == 11)
    assert q11["items"] == [{"product_id": 1, "offer_id": 60, "qty": 2}]
    # one fee per seller sub-order
    assert d["breakdown"]["shipping_toman"] == 45 + 40
    order = base.checkout_with_saved_address(client, "/checkout", json={"shipping_address": "تهران", "vendor_modes": {"11": "vendor_direct:post", "12": "vendor_direct:peyk"}},
                        headers=h).json()
    vos = {v["vendor_id"]: v for v in order["vendor_orders"]}
    assert vos[11]["shipping_toman"] == 45 and vos[12]["shipping_toman"] == 40
    dl = client.get(f"/orders/{order['id']}/delivery", headers=h).json()
    s11 = next(s for s in dl["suborders"] if s["vendor_id"] == 11)
    assert s11["shipping_method"] == {"id": "post", "name_fa": "پست پیشتاز"} and s11["eta_days_max"] == 5
    assert s11["delivery"]["weight_grams"] == 800 and s11["delivery"]["method_name_fa"] == "پست پیشتاز"

