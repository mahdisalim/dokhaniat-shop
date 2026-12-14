import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import test_payments as base
from app.models import Payment


def _start_deposit(monkeypatch, *, amount=2500, key="vendor-deposit-w4-1"):
    monkeypatch.setattr(base.main_mod.settings, "feature_wallet", True)
    monkeypatch.setattr(base.main_mod.settings, "feature_wallet_vendor", True)
    monkeypatch.setattr(base.main_mod.settings, "vendor_panel_url", "https://seller.example")
    monkeypatch.setattr(base.main_mod, "_vendor_deposit_payable", lambda vendor_id, user_id: {
        "payable": True, "vendor_id": vendor_id, "user_id": user_id,
    })
    return base.client.post("/pay", json={
        "purpose": "vendor_deposit", "subject_id": 77, "amount_toman": amount,
        "gateway_code": "fake", "idempotency_key": key,
    }, headers=base.auth("seller"))


def test_vendor_deposit_gateway_callback_is_idempotent(monkeypatch):
    base.FakeClient.posts.clear()
    base.FakeClient.post_bodies.clear()
    monkeypatch.setattr(base.FakeClient, "WALLET_DEPOSIT_STATUS", 200)
    started = _start_deposit(monkeypatch)
    assert started.status_code == 200, started.text
    data = started.json()
    repeated_start = _start_deposit(monkeypatch)
    assert repeated_start.status_code == 200
    assert repeated_start.json()["payment_id"] == data["payment_id"]
    changed_amount = _start_deposit(monkeypatch, amount=3000)
    assert changed_amount.status_code == 409
    assert changed_amount.json()["detail"]["code"] == "idempotency_conflict"
    redirect = data["redirect_url"]
    authority = parse_qs(urlsplit(redirect).query)["Authority"][0]
    order_checks = []
    monkeypatch.setattr(base.main_mod, "_payable", lambda order_id: order_checks.append(order_id) or None)

    callback = base.client.get("/callback", params={"Authority": authority, "Status": "OK", "Amount": "2500"},
                               follow_redirects=False)
    assert callback.status_code == 302
    assert callback.headers["location"].startswith("https://seller.example/finance?deposit=paid")
    assert order_checks == []
    wallet_calls = [(url, body) for url, body in base.FakeClient.post_bodies if str(url).endswith("/deposits")]
    assert len(wallet_calls) == 1
    assert wallet_calls[0][1] == {"payment_id": data["payment_id"], "amount_toman": 2500}

    repeated = base.client.get("/callback", params={"Authority": authority, "Status": "OK", "Amount": "2500"},
                               follow_redirects=False)
    assert repeated.status_code == 302
    assert len([url for url, _ in base.FakeClient.post_bodies if str(url).endswith("/deposits")]) == 1
    db = base.TestingSession()
    try:
        saved = db.get(Payment, data["payment_id"])
        assert saved.status == "paid"
        assert saved.user_realm == "seller"
    finally:
        db.close()


def test_wallet_sync_failed_callback_retries_without_gateway_verification(monkeypatch):
    base.FakeClient.posts.clear()
    base.FakeClient.post_bodies.clear()
    monkeypatch.setattr(base.FakeClient, "WALLET_DEPOSIT_STATUS", 503)
    started = _start_deposit(monkeypatch, key="vendor-deposit-w4-callback-retry")
    assert started.status_code == 200, started.text
    authority = parse_qs(urlsplit(started.json()["redirect_url"]).query)["Authority"][0]

    verified = []
    gateway = SimpleNamespace(verify=lambda **kwargs: (
        verified.append(kwargs) or SimpleNamespace(success=True, ref_id="deposit-ref", amount_toman=2500)
    ))
    monkeypatch.setattr(base.main_mod, "get_gateway", lambda _code: gateway)
    first = base.client.get("/callback", params={"Authority": authority, "Status": "OK", "Amount": "2500"},
                             follow_redirects=False)
    assert "pending=1" in first.headers["location"]
    assert len(verified) == 1

    monkeypatch.setattr(base.FakeClient, "WALLET_DEPOSIT_STATUS", 200)
    retried = base.client.get("/callback", params={"Authority": authority, "Status": "OK", "Amount": "2500"},
                              follow_redirects=False)
    assert retried.headers["location"].startswith("https://seller.example/finance?deposit=paid")
    assert len(verified) == 1
    assert len([url for url, _ in base.FakeClient.post_bodies if str(url).endswith("/deposits")]) == 2


def test_reconciliation_lists_vendor_deposit_separately_from_club(monkeypatch):
    from app import recon

    started = _start_deposit(monkeypatch, key="vendor-deposit-w4-recon")
    assert started.status_code == 200, started.text
    payment_id = started.json()["payment_id"]
    authority = parse_qs(urlsplit(started.json()["redirect_url"]).query)["Authority"][0]
    callback = base.client.get("/callback", params={"Authority": authority, "Status": "OK", "Amount": "2500"},
                               follow_redirects=False)
    assert callback.status_code == 302

    now = datetime.now(timezone.utc)
    monkeypatch.setattr(recon, "day_bounds", lambda _day: (now - timedelta(minutes=1), now + timedelta(minutes=1)))
    monkeypatch.setattr(recon, "fetch_paid_orders", lambda *_args: [])
    db = base.TestingSession()
    try:
        run = recon.reconcile(db, now.date())
        summary = json.loads(run.summary_json)
        assert any(row["payment_id"] == payment_id for row in summary["vendor_deposits"])
        assert not any(row["payment_id"] == payment_id for row in summary["club_payments"])
    finally:
        db.close()


def test_wallet_sync_failure_is_retried_without_reverifying_gateway(monkeypatch):
    from app import recon

    base.FakeClient.posts.clear()
    base.FakeClient.post_bodies.clear()
    monkeypatch.setattr(base.FakeClient, "WALLET_DEPOSIT_STATUS", 503)
    monkeypatch.setattr(recon.settings, "wallet_service_url", "http://wallet")
    started = _start_deposit(monkeypatch, key="vendor-deposit-w4-retry")
    assert started.status_code == 200, started.text
    data = started.json()
    authority = parse_qs(urlsplit(data["redirect_url"]).query)["Authority"][0]
    callback = base.client.get("/callback", params={"Authority": authority, "Status": "OK", "Amount": "2500"},
                               follow_redirects=False)
    assert "pending=1" in callback.headers["location"]

    db = base.TestingSession()
    try:
        payment = db.get(Payment, data["payment_id"])
        assert payment.status == "paid_wallet_sync_failed"
        monkeypatch.setattr(base.FakeClient, "WALLET_DEPOSIT_STATUS", 200)
        assert recon.retry_pending_wallet_deposits(db) == 1
        db.refresh(payment)
        assert payment.status == "paid"
        calls = [url for url, _ in base.FakeClient.post_bodies if str(url).endswith("/deposits")]
        assert len(calls) == 2
    finally:
        db.close()
