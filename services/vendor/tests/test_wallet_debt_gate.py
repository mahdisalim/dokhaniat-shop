from types import SimpleNamespace

import pytest
from fastapi import HTTPException

import test_vendor_service as base
from conftest import INTERNAL_HEADERS
from app import core
from app.main import _assert_debt_allows_new_listing
from app.models import VendorProfile
from app.config import settings


def test_internal_deposit_payable_is_limited_to_approved_owner():
    db = base.Session()
    profile = VendorProfile(user_id=81077, shop_name_fa="W4 deposit test shop", slug="w4-deposit-owner",
                            catalog_vendor_id=81077, status="approved")
    db.add(profile)
    db.commit()
    try:
        path = "/internal/vendors/81077/deposit-payable"
        assert base.client.get(path, params={"user_id": 81077}).status_code == 403
        owner = base.client.get(path, params={"user_id": 81077}, headers=INTERNAL_HEADERS)
        assert owner.status_code == 200 and owner.json()["payable"] is True
        stranger = base.client.get(path, params={"user_id": 81078}, headers=INTERNAL_HEADERS)
        assert stranger.status_code == 404
    finally:
        db.query(VendorProfile).filter(VendorProfile.catalog_vendor_id == 81077).delete()
        db.commit()
        db.close()


def test_new_listing_gate_uses_wallet_debt_status_only_when_wallet_vendor_enabled(monkeypatch):
    profile = SimpleNamespace(id=77, catalog_vendor_id=77)
    calls = []
    monkeypatch.setattr(settings, "feature_wallet", True)
    monkeypatch.setattr(settings, "feature_wallet_vendor", True)
    monkeypatch.setattr(core, "request", lambda *args, **kwargs: (calls.append(args[2]) or (200, {"can_create_listing": True})))
    _assert_debt_allows_new_listing(profile)
    assert calls == ["/internal/holders/vendor/77/debt-status"]

    monkeypatch.setattr(core, "request", lambda *args, **kwargs: (200, {"can_create_listing": False}))
    with pytest.raises(HTTPException) as blocked:
        _assert_debt_allows_new_listing(profile)
    assert blocked.value.status_code == 409

    monkeypatch.setattr(core, "request", lambda *args, **kwargs: (503, {"detail": "wallet_unavailable"}))
    _assert_debt_allows_new_listing(profile)
    monkeypatch.setattr(core, "request", lambda *args, **kwargs: (200, []))
    _assert_debt_allows_new_listing(profile)

    monkeypatch.setattr(settings, "feature_wallet_vendor", False)
    _assert_debt_allows_new_listing(profile)
