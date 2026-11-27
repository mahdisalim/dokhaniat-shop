"""Phase 3a: idempotent start, amount verification, repeated callbacks, duplicate / late payments,
pay-again, expired orders and the daily reconciliation."""
from datetime import datetime, timedelta, timezone

import test_payments as base
from test_payments import FakeClient, auth, client
from app.models import Payment
from app.recon import reconcile, day_bounds


def _db():
    return next(base.app.dependency_overrides[base.get_db]())


def _order(oid, total=5000, uid=7, **kw):
    FakeClient.ORDERS[oid] = {"id": oid, "user_id": uid, "status": "pending", "total_toman": total, "payable": True, "reason": "", **kw}
    FakeClient.MARK = 200


def _start(oid, key=None):
    return client.post("/pay", json={"order_id": oid, "gateway_code": "fake", **({"idempotency_key": key} if key else {})}, headers=auth())


def _cb(redirect_url, **override):
    qs = redirect_url.split("?", 1)[1]
    params = dict(x.split("=", 1) for x in qs.split("&"))
    params.update({k: str(v) for k, v in override.items()})
    return client.get("/callback", params=params, follow_redirects=False)


def test_phase3a_idempotent_start_and_repeated_callback():
    _order(101)
    a = _start(101, key="k-101").json()
    b = _start(101, key="k-101").json()
    assert a["payment_id"] == b["payment_id"] and a["redirect_url"] == b["redirect_url"]
    c = _start(101).json()                                        # pay-again without key → a new attempt
    assert c["payment_id"] != a["payment_id"]
    n0 = len([u for u, _ in FakeClient.posts if u.endswith("/mark-paid/101")])
    r1 = _cb(a["redirect_url"])
    assert r1.status_code == 302 and "paid=101" in r1.headers["location"]
    r2 = _cb(a["redirect_url"])                                   # bank retries the callback
    assert "paid=101" in r2.headers["location"]
    assert len([u for u, _ in FakeClient.posts if u.endswith("/mark-paid/101")]) == n0 + 1
    db = _db()
    p = db.get(Payment, a["payment_id"])
    assert p.status == "paid" and p.verified_amount_toman == 5000 and p.verified_at is not None
    db.close()
    # the other attempt succeeds too → duplicate, flagged for refund, never booked twice
    r3 = _cb(c["redirect_url"])
    assert "refund=1" in r3.headers["location"]
    db = _db()
    assert db.get(Payment, c["payment_id"]).status == "paid_needs_refund"
    db.close()
    r = _start(101)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "order_paid"


def test_phase3a_amount_mismatch_expired_and_late_payment():
    _order(102, total=7000)
    a = _start(102).json()
    r = _cb(a["redirect_url"], Amount=6999)                       # PSP captured a different amount
    assert "failed=102" in r.headers["location"]
    db = _db()
    assert db.get(Payment, a["payment_id"]).status == "amount_mismatch"
    db.close()
    assert not [u for u, _ in FakeClient.posts if u.endswith("/mark-paid/102")]
    _order(103, payable=False, reason="expired")
    r = _start(103)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "order_expired" and "مهلت" in r.json()["detail"]["message_fa"]
    _order(104)
    a = _start(104).json()
    FakeClient.MARK = 409                                         # order expired before the bank came back
    r = _cb(a["redirect_url"])
    assert "refund=1" in r.headers["location"]
    db = _db()
    assert db.get(Payment, a["payment_id"]).status == "paid_needs_refund"
    db.close()
    FakeClient.MARK = 200
    _order(105, uid=8)
    assert _start(105).status_code == 403                         # not the buyer
    assert _start(999).status_code == 404


def test_phase3a_daily_reconciliation():
    today = datetime.now(timezone.utc).date()
    _order(110, total=1000)
    a = _start(110).json()
    _cb(a["redirect_url"])
    FakeClient.RECON[:] = [{"id": 110, "total_toman": 1000}, {"id": 111, "total_toman": 2000}]  # 111: paid without a payment
    db = _db()
    # reconcile the business day that contains "now"
    from app.recon import tz
    day = datetime.now(tz()).date()
    run = reconcile(db, day, run_by="test")
    db.close()
    import json
    s = json.loads(run.summary_json)
    assert any(x["order_id"] == 111 for x in s["order_without_payment"])
    assert not any(x["order_id"] == 110 for x in s["order_without_payment"] + s["payment_without_order"])
    assert s["problems"] >= 1 and run.ok is False
    # admin API
    import jwt
    adm = {"Authorization": "Bearer " + jwt.encode({"sub": "1", "role": "super_admin", "type": "access"}, "test-secret", algorithm="HS256")}
    assert client.get("/admin/reconciliation", headers=auth()).status_code == 403
    runs = client.get("/admin/reconciliation", headers=adm).json()["runs"]
    assert runs and runs[0]["day"] == day.isoformat()
    r = client.post("/admin/reconciliation/run", params={"day": day.isoformat()}, headers=adm)
    assert r.status_code == 200 and r.json()["summary"]["orders"] == 2
    assert client.post("/admin/reconciliation/run", params={"day": "x"}, headers=adm).status_code == 422
    FakeClient.RECON[:] = []
