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


def test_payment_worker_retries_club_activation(monkeypatch):
    from app import recon

    monkeypatch.setattr(recon.settings, "club_service_url", "http://club")
    db = base.TestingSession()
    try:
        payment = Payment(order_id=0, purpose="club_subscription", subject_id=34, user_id=7,
                          amount_toman=12000, gateway_code="fake", status="paid_club_sync_failed")
        db.add(payment)
        db.commit()
        assert recon.retry_pending_club_payments(db) == 1
        db.refresh(payment)
        assert payment.status == "paid"
        assert any("/purchases/34/mark-paid" in url for url, _ in base.FakeClient.posts)
    finally:
        db.close()
