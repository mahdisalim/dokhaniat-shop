import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import test_payments as base
from app.models import Payment


def _start_topup(monkeypatch, *, amount=2500, key="wallet-topup-w5-1"):
    monkeypatch.setattr(base.main_mod.settings, "feature_wallet", True)
    monkeypatch.setattr(base.main_mod.settings, "feature_wallet_customer_topup", True)
    monkeypatch.setattr(base.main_mod.settings, "wallet_service_url", "http://wallet")
    monkeypatch.setattr(base.main_mod.settings, "notifications_service_url", "http://notifications")
    return base.client.post("/pay", json={
        "order_id": 0, "purpose": "wallet_topup", "amount_toman": amount,
        "gateway_code": "fake", "idempotency_key": key,
    }, headers=base.auth())


def _authority(started):
    return parse_qs(urlsplit(started.json()["redirect_url"]).query)["Authority"][0]


def test_customer_topup_callback_credits_once_and_notifies(monkeypatch):
    base.FakeClient.posts.clear()
    base.FakeClient.post_bodies.clear()
    started = _start_topup(monkeypatch, key="wallet-topup-success-1")
    assert started.status_code == 200, started.text
    payment_id = started.json()["payment_id"]
    callback = base.client.get("/callback", params={"Authority": _authority(started), "Status": "OK", "Amount": "2500"},
                               follow_redirects=False)
    assert callback.status_code == 302
    assert callback.headers["location"].startswith("http://shop.local/account/wallet?topup=paid")
    topups = [(url, body) for url, body in base.FakeClient.post_bodies if url.endswith("/topups")]
    assert len(topups) == 1
    assert topups[0][1] == {"payment_id": payment_id, "amount_toman": 2500}
    notices = [(url, body) for url, body in base.FakeClient.post_bodies if url.endswith("/internal/send")]
    assert len(notices) == 1 and notices[0][1]["event"] == "wallet_topup"
    assert notices[0][1]["user_id"] == 7

    repeated = base.client.get("/callback", params={"Authority": _authority(started), "Status": "OK", "Amount": "2500"},
                               follow_redirects=False)
    assert repeated.status_code == 302
    assert len([url for url, _ in base.FakeClient.post_bodies if url.endswith("/topups")]) == 1
    assert len([url for url, _ in base.FakeClient.post_bodies if url.endswith("/internal/send")]) == 1
    db = base.TestingSession()
    try:
        assert db.get(Payment, payment_id).status == "paid"
    finally:
        db.close()


def test_topup_idempotency_rejects_changed_amount_and_limits_parallel_attempts(monkeypatch):
    first = _start_topup(monkeypatch, amount=2500, key="wallet-topup-same-key")
    assert first.status_code == 200
    replay = _start_topup(monkeypatch, amount=2500, key="wallet-topup-same-key")
    assert replay.status_code == 200 and replay.json()["payment_id"] == first.json()["payment_id"]
    changed = _start_topup(monkeypatch, amount=3000, key="wallet-topup-same-key")
    assert changed.status_code == 409 and changed.json()["detail"]["code"] == "idempotency_conflict"
    parallel = _start_topup(monkeypatch, amount=3000, key="wallet-topup-different-key")
    assert parallel.status_code == 409 and parallel.json()["detail"]["code"] == "wallet_topup_in_progress"


def test_late_success_callback_after_gateway_timeout_still_credits(monkeypatch):
    started = _start_topup(monkeypatch, key="wallet-topup-late-success")
    assert started.status_code == 200
    answers = [False, True]
    checks = []

    def verify(**kwargs):
        checks.append(kwargs)
        success = answers.pop(0)
        return SimpleNamespace(success=success, ref_id="late-topup-ref" if success else None,
                               amount_toman=2500 if success else None)

    monkeypatch.setattr(base.main_mod, "get_gateway", lambda _code: SimpleNamespace(verify=verify))
    params = {"Authority": _authority(started), "Status": "OK", "Amount": "2500"}
    failed = base.client.get("/callback", params=params, follow_redirects=False)
    assert "topup=failed" in failed.headers["location"]
    credited = base.client.get("/callback", params=params, follow_redirects=False)
    assert "topup=paid" in credited.headers["location"]
    assert len(checks) == 2
    assert len([url for url, _ in base.FakeClient.post_bodies if url.endswith("/topups")]) >= 1


def test_wallet_credit_retry_does_not_reverify_gateway(monkeypatch):
    from app import recon

    base.FakeClient.posts.clear()
    base.FakeClient.post_bodies.clear()
    monkeypatch.setattr(base.FakeClient, "WALLET_TOPUP_STATUS", 503)
    started = _start_topup(monkeypatch, key="wallet-topup-sync-retry")
    assert started.status_code == 200
    authority = _authority(started)
    checks = []
    gateway = SimpleNamespace(verify=lambda **kwargs: (
        checks.append(kwargs) or SimpleNamespace(success=True, ref_id="topup-retry-ref", amount_toman=2500)
    ))
    monkeypatch.setattr(base.main_mod, "get_gateway", lambda _code: gateway)
    first = base.client.get("/callback", params={"Authority": authority, "Status": "OK", "Amount": "2500"},
                             follow_redirects=False)
    assert "pending=1" in first.headers["location"]
    assert len(checks) == 1

    db = base.TestingSession()
    try:
        payment = db.query(Payment).filter_by(purpose="wallet_topup", id=started.json()["payment_id"]).one()
        assert payment.status == "paid_wallet_sync_failed"
        monkeypatch.setattr(base.FakeClient, "WALLET_TOPUP_STATUS", 200)
        assert recon.retry_pending_customer_topups(db) == 1
        db.refresh(payment)
        assert payment.status == "paid"
        assert len(checks) == 1
    finally:
        db.close()


def test_reconciliation_counts_customer_topups_separately(monkeypatch):
    from app import recon

    started = _start_topup(monkeypatch, key="wallet-topup-recon")
    assert started.status_code == 200
    authority = _authority(started)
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
        payment_id = started.json()["payment_id"]
        assert any(row["payment_id"] == payment_id for row in summary["wallet_topups"])
        assert all(row["payment_id"] != payment_id for row in summary["other_non_order_payments"])
        assert summary["wallet_topups_attention"] == []
    finally:
        db.close()
