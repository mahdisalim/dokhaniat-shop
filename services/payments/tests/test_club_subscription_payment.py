from datetime import datetime, timezone

from urllib.parse import parse_qs, urlsplit

import test_payments as base
from app.models import Payment


def test_subscription_payment_targets_club_purchase(monkeypatch):
    monkeypatch.setattr(base.main_mod, "_club_purchase_payable", lambda purchase_id, purpose="club_subscription": {
        "payable": True, "id": purchase_id, "user_id": 7, "amount_toman": 12000,
    })
    response = base.client.post("/pay", json={
        "purpose": "club_subscription", "subject_id": 33,
        "gateway_code": "fake", "idempotency_key": "club-sub-000033",
    }, headers=base.auth())
    assert response.status_code == 200, response.text

    db = base.TestingSession()
    try:
        payment = db.query(Payment).filter_by(subject_id=33, purpose="club_subscription").one()
        assert payment.order_id == 0
        assert payment.amount_toman == 12000
        assert payment.user_id == 7
    finally:
        db.close()


def test_vendor_plan_uses_club_payable_contract_unique_gateway_id_and_vendor_return(monkeypatch):
    monkeypatch.setattr(base.main_mod, "_club_purchase_payable", lambda purchase_id, purpose="club_subscription": {
        "payable": True, "reason": "", "id": purchase_id, "user_id": 7,
        "amount_toman": 8000, "expires_at": datetime.now(timezone.utc).isoformat(),
    })
    monkeypatch.setattr(base.main_mod.settings, "vendor_panel_url", "https://seller.example")
    response = base.client.post("/pay", json={
        "purpose": "vendor_plan", "subject_id": 944,
        "gateway_code": "fake", "idempotency_key": "vendor-plan-00944",
    }, headers=base.auth("seller"))
    assert response.status_code == 200, response.text

    redirect = response.json()["redirect_url"]
    gateway_order_id = int(parse_qs(urlsplit(redirect).query)["order_id"][0])
    db = base.TestingSession()
    try:
        payment = db.query(Payment).filter_by(subject_id=944, purpose="vendor_plan").one()
        assert payment.order_id == 0
        assert payment.user_realm == "seller"
        assert gateway_order_id == payment.id
        assert gateway_order_id != 944
    finally:
        db.close()

    authority = parse_qs(urlsplit(redirect).query)["Authority"][0]
    callback = base.client.get("/callback", params={"Authority": authority, "Status": "OK", "Amount": "8000"},
                               follow_redirects=False)
    assert callback.status_code == 302
    assert callback.headers["location"].startswith("https://seller.example/club?paid=944")


def test_payment_worker_retries_club_activation(monkeypatch):
    from app import recon

    monkeypatch.setattr(recon.settings, "club_service_url", "http://club")
    db = base.TestingSession()
    try:
        payment = Payment(order_id=0, purpose="club_subscription", subject_id=34, user_id=7,
                          amount_toman=12000, gateway_code="fake", status="paid_club_sync_failed",
                          verified_at=datetime.now(timezone.utc))
        db.add(payment)
        db.commit()
        assert recon.retry_pending_club_payments(db) == 1
        db.refresh(payment)
        assert payment.status == "paid"
        assert any("/purchases/34/mark-paid" in url for url, _ in base.FakeClient.posts)
        sent = [body for url, body in base.FakeClient.post_bodies if "/purchases/34/mark-paid" in url]
        assert sent and sent[-1]["verified_at"].endswith("+00:00")
    finally:
        db.close()


def test_late_verified_callback_reaches_club_grace_check(monkeypatch):
    calls = 0

    def payable(purchase_id, purpose="club_subscription"):
        nonlocal calls
        calls += 1
        if calls == 1:
            return {"payable": True, "id": purchase_id, "user_id": 7, "amount_toman": 12000}
        return {"payable": False, "reason": "expired", "id": purchase_id,
                "user_id": 7, "amount_toman": 12000}

    monkeypatch.setattr(base.main_mod, "_club_purchase_payable", payable)
    base.FakeClient.posts.clear()
    base.FakeClient.post_bodies.clear()
    started = base.client.post("/pay", json={
        "purpose": "club_subscription", "subject_id": 35,
        "gateway_code": "fake", "idempotency_key": "club-sub-late-035",
    }, headers=base.auth())
    assert started.status_code == 200
    redirect = started.json()["redirect_url"]
    authority = parse_qs(urlsplit(redirect).query)["Authority"][0]
    callback = base.client.get("/callback", params={"Authority": authority, "Status": "OK"}, follow_redirects=False)
    assert callback.status_code == 302 and "paid=35" in callback.headers["location"]
    sent = [body for url, body in base.FakeClient.post_bodies if "/purchases/35/mark-paid" in url]
    assert sent and sent[-1].get("verified_at")
