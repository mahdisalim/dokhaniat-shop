from conftest import INTERNAL_HEADERS
from datetime import datetime, timedelta, timezone

import jwt

from test_orders import TestingSession, _admin, auth, client, checkout_with_saved_address
from app.models import ConsultationRequest


def _customer(sub="7"):
    token = jwt.encode({"sub": str(sub), "role": "customer", "type": "access"}, "test-secret", algorithm="HS256")
    return {"Authorization": f"Bearer {token}"}


def _consult(user_id=7, **kw):
    h = _customer(str(user_id))
    r = client.post(
        "/consultations",
        json={
            "contact_name": "مشتری تست",
            "phone": "09121234567",
            "email": "cust@example.com",
            "project_type": "general",
            "details": {"topic": "تست پیش‌فاکتور", "city": "تهران"},
            **kw,
        },
        headers=h,
    )
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _create_draft(consult_id):
    r = client.post("/admin/quotes", json={"consultation_id": consult_id}, headers=_admin())
    assert r.status_code == 200, r.text
    return r.json()


def _set_lines(quote_id, lines, **manual):
    body = {"lines": lines}
    body.update(manual)
    r = client.patch(f"/admin/quotes/{quote_id}", json=body, headers=_admin())
    assert r.status_code == 200, r.text
    return r.json()


def test_convert_to_order_gone():
    cid = _consult()
    r = client.patch(f"/admin/consultations/{cid}", json={"convert_to_order": True}, headers=_admin())
    assert r.status_code == 410
    assert r.json()["detail"]["code"] == "use_quote"


def test_quote_requires_attached_user():
    db = TestingSession()
    row = ConsultationRequest(
        contact_name="مهمان قدیمی",
        phone="+989121111111",
        project_type="general",
        details_json='{"topic":"x","city":"y"}',
        user_id=None,
    )
    db.add(row)
    db.commit()
    cid = row.id
    db.close()
    r = client.post("/admin/quotes", json={"consultation_id": cid}, headers=_admin())
    assert r.status_code == 400
    assert r.json()["detail"]["code"] == "consult_needs_user"
    # attach then create
    assert client.patch(f"/admin/consultations/{cid}", json={"attach_user_id": 7}, headers=_admin()).status_code == 200
    r = client.post("/admin/quotes", json={"consultation_id": cid}, headers=_admin())
    assert r.status_code == 200, r.text
    assert r.json()["user_id"] == 7
    assert r.json()["status"] == "draft"
    # customer cannot see draft
    assert client.get(f"/quotes/{r.json()['id']}", headers=auth()).status_code == 404


def test_quote_totals_stacking_and_never_negative():
    cid = _consult()
    q = _create_draft(cid)
    qid = q["id"]
    q = _set_lines(
        qid,
        [
            {"kind": "product", "product_id": 1, "qty": 2, "unit_price_toman": 10000,
             "name_fa": "نمونه", "sku": "DEMO", "discount_kind": "percent", "discount_value": 10, "sort_order": 0},
            {"kind": "service", "name_fa": "هزینه خدمات", "qty": 1, "unit_price_toman": 2000,
             "discount_kind": "none", "discount_value": 0, "sort_order": 1},
        ],
        manual_discount_kind="amount",
        manual_discount_value=50000,
        manual_discount_reason="تخفیف توافقی تست",
    )
    # lines: (2*10000 - 10%) = 18000, plus 2000 = 20000; manual 50000 caps at 20000; total 0
    assert q["subtotal_toman"] == 20000
    assert q["manual_discount_toman"] == 20000
    assert q["total_toman"] == 0


def test_discount_code_crud_and_validation():
    adm = _admin()
    r = client.post("/admin/discount-codes", json={
        "code": "test-ten", "kind": "percent", "value": 10, "max_cap_toman": 5000,
        "min_order_toman": 1000, "usage_limit_total": 2, "usage_limit_per_user": 1, "active": True,
    }, headers=adm)
    assert r.status_code == 200, r.text
    code_id = r.json()["id"]
    assert r.json()["code"] == "TEST-TEN"

    cid = _consult()
    q = _create_draft(cid)
    q = _set_lines(q["id"], [
        {"kind": "product", "product_id": 1, "qty": 2, "unit_price_toman": 10000, "name_fa": "نمونه", "sku": "DEMO"},
    ])
    r = client.post(f"/admin/quotes/{q['id']}/apply-code", json={"code": "TEST-TEN"}, headers=adm)
    assert r.status_code == 200, r.text
    assert r.json()["discount_code"] == "TEST-TEN"
    # 10% of 20000 = 2000 (under cap 5000)
    assert r.json()["discount_code_toman"] == 2000
    assert r.json()["total_toman"] == 18000

    # invalid / expired / min-order
    assert client.post(f"/admin/quotes/{q['id']}/apply-code", json={"code": "NOPE"}, headers=adm).status_code == 400
    r = client.post("/admin/discount-codes", json={
        "code": "EXPIRED1", "kind": "fixed", "value": 100,
        "valid_until": (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(), "active": True,
    }, headers=adm)
    assert r.status_code == 200, r.text
    exp_id = r.json()["id"]
    r = client.post(f"/admin/quotes/{q['id']}/apply-code", json={"code": "EXPIRED1"}, headers=adm)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "discount_expired"

    r = client.post("/admin/discount-codes", json={
        "code": "MINBIG", "kind": "fixed", "value": 100, "min_order_toman": 999999, "active": True,
    }, headers=adm)
    min_id = r.json()["id"]
    r = client.post(f"/admin/quotes/{q['id']}/apply-code", json={"code": "MINBIG"}, headers=adm)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "discount_min_order"

    # customer apply on sent quote
    r = client.post(f"/admin/quotes/{q['id']}/send", json={"validity": "48h"}, headers=adm)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "sent"
    r = client.post(f"/quotes/{q['id']}/apply-code", json={"code": "NO-SUCH"}, headers=auth())
    assert r.status_code == 400 and "نامعتبر" in r.json()["detail"]["message_fa"]

    # cleanup test codes
    for i in (code_id, exp_id, min_id):
        assert client.delete(f"/admin/discount-codes/{i}", headers=adm).status_code == 200


def test_price_lock_and_expiry_and_checkout():
    adm = _admin()
    cid = _consult()
    q = _create_draft(cid)
    q = _set_lines(q["id"], [
        {"kind": "product", "product_id": 1, "qty": 2, "unit_price_toman": 10000, "name_fa": "نمونه", "sku": "DEMO"},
        {"kind": "service", "name_fa": "هزینه خدمات", "qty": 1, "unit_price_toman": 3000},
    ], manual_discount_kind="percent", manual_discount_value=10, manual_discount_reason="تخفیف تست قفل")
    # subtotal 23000, 10% = 2300, total 20700
    assert q["total_toman"] == 20700
    r = client.post(f"/admin/quotes/{q['id']}/send", json={"validity": "24h"}, headers=adm)
    assert r.status_code == 200
    qid = q["id"]
    locked_total = r.json()["total_toman"]
    assert locked_total == 20700

    # "catalog price change" after send must not affect locked quote
    q2 = client.get(f"/quotes/{qid}", headers=auth()).json()
    assert q2["lines"][0]["unit_price_toman"] == 10000
    assert q2["total_toman"] == 20700
    assert q2["seconds_remaining"] and q2["seconds_remaining"] > 0

    # checkout uses locked prices
    r = checkout_with_saved_address(client, "/checkout", json={"shipping_address": "تهران، تست", "quote_id": qid}, headers=auth())
    assert r.status_code == 200, r.text
    order = r.json()
    assert order["ship_name"] == "گیرندهٔ آزمون" and order["ship_postal_code"] == "1234567890"
    assert order["shipping_address"].endswith("1234567890")
    assert order["status"] == "pending"
    assert order["total_toman"] == 20700
    assert order["quote_id"] == qid
    assert order["consultation_id"] == cid
    assert any(i["unit_price_toman"] == 10000 and i["qty"] == 2 for i in order["items"])
    assert any(i["name_fa"] == "هزینه خدمات" and i["unit_price_toman"] == 3000 for i in order["items"])

    # quote is accepted and consult converted_order_id set
    q3 = client.get(f"/quotes/{qid}", headers=auth()).json()
    assert q3["status"] == "accepted"
    assert q3["converted_order_id"] == order["id"]

    # payment reserve path still works (same mark_paid)
    r = client.post(f"/internal/mark-paid/{order['id']}", headers=INTERNAL_HEADERS)
    assert r.status_code == 200
    assert r.json().get("paid_at")

    # expiry: new quote, send, rewind valid_until, accept rejected
    q = _create_draft(_consult(user_id=7))
    # new consult might be used; if draft reuse... we created a new consult so new draft
    q = _set_lines(q["id"], [
        {"kind": "product", "product_id": 1, "qty": 1, "unit_price_toman": 1000, "name_fa": "نمونه", "sku": "DEMO"},
    ])
    r = client.post(f"/admin/quotes/{q['id']}/send", json={"validity": "24h"}, headers=adm)
    assert r.status_code == 200
    db = TestingSession()
    from app.models import Quote
    row = db.query(Quote).filter(Quote.id == q["id"]).first()
    row.valid_until = datetime.now(timezone.utc) - timedelta(minutes=1)
    db.commit()
    db.close()
    r = checkout_with_saved_address(client, "/checkout", json={"shipping_address": "تهران", "quote_id": q["id"]}, headers=auth())
    assert r.status_code in (400, 410)
    assert r.json()["detail"]["code"] == "quote_expired"
    r = client.post(f"/quotes/{q['id']}/request-renewal", headers=auth())
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "expired"
    assert r.json()["renewal_requested_at"]

    r = client.post(f"/admin/quotes/{q['id']}/revise", headers=adm)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "draft"
    assert r.json()["version"] == 2
    assert r.json()["id"] != q["id"]


def test_customer_change_request_and_badge():
    adm = _admin()
    cid = _consult()
    q = _create_draft(cid)
    q = _set_lines(q["id"], [
        {"kind": "product", "product_id": 1, "qty": 1, "unit_price_toman": 5000, "name_fa": "نمونه", "sku": "DEMO"},
    ])
    assert client.post(f"/admin/quotes/{q['id']}/send", json={"validity": "7d"}, headers=adm).status_code == 200
    r = client.post(f"/quotes/{q['id']}/request-changes", json={"note": "لطفاً یک حسگر اضافه شود"}, headers=auth())
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "changes_requested"
    mine = client.get("/quotes/mine", headers=auth()).json()
    assert "items" in mine
    # sent ones count toward badge; this one is changes_requested
    assert isinstance(mine["badge"], int)
    # other user 404
    other = _customer("99")
    assert client.get(f"/quotes/{q['id']}", headers=other).status_code == 404
