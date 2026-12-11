from datetime import datetime, timedelta, timezone

import test_payments as base
from app.models import Payment


def _wallet_on(monkeypatch):
    monkeypatch.setattr(base.main_mod.settings, "feature_wallet", True)
    monkeypatch.setattr(base.main_mod.settings, "feature_wallet_pay_orders", True)
    monkeypatch.setattr(base.main_mod.settings, "wallet_service_url", "http://wallet")


def _order(order_id, *, user_id=7, total=5000):
    base.FakeClient.ORDERS[order_id] = {
        "id": order_id,
        "user_id": user_id,
        "status": "pending",
        "total_toman": total,
        "payable": True,
        "reason": "",
        "payment_expires_at": (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat(),
    }
    base.FakeClient.MARK = 200


def _pay(order_id, key):
    return base.client.post("/pay", json={"order_id": order_id, "gateway_code": "wallet",
                                            "idempotency_key": key}, headers=base.auth())


def test_wallet_order_payment_holds_marks_paid_and_is_idempotent(monkeypatch):
    _wallet_on(monkeypatch)
    monkeypatch.setattr(base.FakeClient, "WALLET_ORDER_HOLD_STATUS", 200)
    monkeypatch.setattr(base.FakeClient, "WALLET_ORDER_CAPTURE_STATUS", 200)
    order_id = 781
    _order(order_id)
    before = len(base.FakeClient.post_bodies)
    started = _pay(order_id, "wallet-order-781")
    assert started.status_code == 200, started.text
    data = started.json()
    assert data["gateway_code"] == "wallet"
    assert data["redirect_url"].endswith(f"/account/orders?paid={order_id}")
    posted = base.FakeClient.post_bodies[before:]
    assert any(url.endswith("/order-holds") for url, _ in posted)
    assert any(url.endswith(f"/internal/mark-paid/{order_id}") for url, _ in posted)
    assert any(url.endswith("/capture") for url, _ in posted)

    db = base.TestingSession()
    try:
        payment = db.query(Payment).filter_by(order_id=order_id, gateway_code="wallet").one()
        assert payment.status == "paid"
        assert payment.verified_amount_toman == 5000 and payment.verified_at is not None
        repeat = _pay(order_id, "wallet-order-781")
        assert repeat.status_code == 200 and repeat.json()["payment_id"] == payment.id
        assert len(base.FakeClient.post_bodies[before:]) == len(posted)
    finally:
        db.close()


def test_wallet_order_mark_paid_conflict_releases_the_entire_hold(monkeypatch):
    _wallet_on(monkeypatch)
    monkeypatch.setattr(base.FakeClient, "WALLET_ORDER_RELEASE_STATUS", 200)
    order_id = 782
    _order(order_id)
    base.FakeClient.MARK = 409
    response = _pay(order_id, "wallet-order-782")
    assert response.status_code == 409
    assert any(url.endswith("/release") for url, _ in base.FakeClient.post_bodies)
    db = base.TestingSession()
    try:
        payment = db.query(Payment).filter_by(order_id=order_id, gateway_code="wallet").one()
        assert payment.status == "failed"
    finally:
        db.close()


def test_only_one_active_wallet_payment_can_claim_an_order(monkeypatch):
    _wallet_on(monkeypatch)
    monkeypatch.setattr(base.FakeClient, "MARK", 503)
    order_id = 787
    _order(order_id)
    first = _pay(order_id, "wallet-order-787-first")
    assert first.status_code == 200
    before = len(base.FakeClient.post_bodies)
    competing = _pay(order_id, "wallet-order-787-second")
    assert competing.status_code == 409
    assert not any(url.endswith("/order-holds") for url, _ in base.FakeClient.post_bodies[before:])
    db = base.TestingSession()
    try:
        assert db.query(Payment).filter_by(order_id=order_id, gateway_code="wallet").count() == 1
    finally:
        db.close()


def test_pending_wallet_payment_recovers_after_order_was_marked_paid(monkeypatch):
    from app import recon

    _wallet_on(monkeypatch)
    monkeypatch.setattr(base.FakeClient, "WALLET_ORDER_CAPTURE_STATUS", 503)
    monkeypatch.setattr(base.FakeClient, "WALLET_ORDER_RECOVER_STATUS", 200)
    order_id = 783
    _order(order_id)
    started = _pay(order_id, "wallet-order-783")
    assert started.status_code == 200
    db = base.TestingSession()
    try:
        payment = db.query(Payment).filter_by(order_id=order_id, gateway_code="wallet").one()
        assert payment.status == "wallet_order_sync_pending"
        assert recon.retry_pending_wallet_order_payments(db) == 1
        db.refresh(payment)
        assert payment.status == "paid"
        assert payment.verified_at is not None
        assert any(url.endswith("/recover-capture") for url, _ in base.FakeClient.post_bodies)
    finally:
        db.close()


def test_wallet_hold_release_failure_stays_retryable_when_order_amount_changes(monkeypatch):
    _wallet_on(monkeypatch)
    monkeypatch.setattr(base.FakeClient, "MARK", 503)
    monkeypatch.setattr(base.FakeClient, "WALLET_ORDER_RELEASE_STATUS", 503)
    order_id = 786
    _order(order_id)
    first = _pay(order_id, "wallet-order-786")
    assert first.status_code == 200

    base.FakeClient.ORDERS[order_id]["total_toman"] = 6000
    retry = _pay(order_id, "wallet-order-786")
    assert retry.status_code == 200
    db = base.TestingSession()
    try:
        payment = db.query(Payment).filter_by(order_id=order_id, gateway_code="wallet").one()
        assert payment.status == "wallet_order_sync_pending"
        assert "wallet release pending" in payment.note
    finally:
        db.close()

    monkeypatch.setattr(base.FakeClient, "WALLET_ORDER_RELEASE_STATUS", 200)
    released = _pay(order_id, "wallet-order-786")
    assert released.status_code == 409
    assert any(url.endswith("/release") for url, _ in base.FakeClient.post_bodies)
    db = base.TestingSession()
    try:
        payment = db.query(Payment).filter_by(order_id=order_id, gateway_code="wallet").one()
        assert payment.status == "failed"
    finally:
        db.close()


def test_wallet_order_feature_flag_off_does_not_touch_wallet_or_orders(monkeypatch):
    monkeypatch.setattr(base.main_mod.settings, "feature_wallet", False)
    monkeypatch.setattr(base.main_mod.settings, "feature_wallet_pay_orders", False)
    order_id = 784
    _order(order_id)
    before = len(base.FakeClient.post_bodies)
    response = _pay(order_id, "wallet-order-784")
    assert response.status_code == 503
    assert base.FakeClient.post_bodies[before:] == []


def test_internal_wallet_order_payment_requires_internal_token():
    response = base.client.post("/internal/wallet/pay-order", json={
        "order_id": 785, "user_id": 7, "idempotency_key": "wallet-order-785",
    })
    assert response.status_code == 403
