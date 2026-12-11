import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app import main
from app.config import settings
from app.security import require_admin


def test_health_checks_database(monkeypatch):
    test_engine = create_engine("sqlite://")
    monkeypatch.setattr(main, "engine", test_engine)
    response = TestClient(main.app).get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "wallet"}
    test_engine.dispose()


def test_feature_flags_start_disabled():
    for name in (
        "feature_wallet",
        "feature_wallet_customer_topup",
        "feature_wallet_pay_orders",
        "feature_wallet_mixed_pay",
        "feature_wallet_vendor",
        "feature_wallet_creator",
        "feature_wallet_offers",
        "feature_wallet_gifts",
        "maker_checker_enabled",
    ):
        assert getattr(settings, name) is False

    # D6: deposits automatically offset vendor debt unless explicitly disabled.
    assert settings.auto_offset_debt_from_deposit is True


def test_business_thresholds_have_no_invented_numeric_defaults():
    for name in (
        "topup_min_toman",
        "topup_max_toman",
        "wallet_max_balance_toman",
        "withdraw_min_toman",
        "withdraw_max_per_day_toman",
        "withdraw_max_requests_per_day",
        "hold_ttl_minutes",
        "payable_after_days",
        "gift_refund_grace_days",
        "debt_block_spend_above_toman",
        "debt_block_new_listings_above_toman",
        "debt_hide_products_above_toman",
        "debt_reminder_days",
    ):
        assert getattr(settings, name) is None
    assert settings.payout_adapter == "csv_manual"
    assert settings.customer_refund_default_destination == "wallet"


def test_admin_dependency_uses_shared_jwt_role_contract():
    payload = {"sub": "1", "role": "super_admin", "type": "access"}
    assert require_admin(payload) is payload
    with pytest.raises(HTTPException) as exc:
        require_admin({"sub": "12", "role": "vendor", "type": "access"})
    assert exc.value.status_code == 403


def test_internal_routes_are_closed_without_token(monkeypatch):
    monkeypatch.setenv("INTERNAL_API_TOKEN", "wallet-test-internal-token")
    client = TestClient(main.app)
    assert client.get("/internal/wallet-test").status_code == 403
    assert client.get("/internal/wallet-test", headers={"X-Internal-Token": "wallet-test-internal-token"}).status_code == 404
