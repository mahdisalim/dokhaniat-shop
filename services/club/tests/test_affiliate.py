from datetime import datetime, timedelta, timezone
import jwt
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from app.config import settings
from app.db import get_db
from app import affiliate as affiliate_module
from app.main import app
from app.points.models import (AffiliateAttribution, AffiliateCommission, AffiliateCommissionAdjustment, AffiliatePartner,
    AffiliatePayout, AffiliatePayoutItem, AffiliateCategoryRate, AffiliateLink, ClubSettings,
    AffiliateCashBatch, AffiliateCashBatchItem, AffiliateLevel, AffiliateTargetedInvite,
    VendorAffiliateBonus)
from app.points.affiliate_engine import process_order
from test_admin import token


def realm_token(user_id, role, realm):
    payload = {
        "sub": str(user_id), "role": role, "type": "access", "realm": realm,
        "iss": f"https://auth.dokhaniat.invalid/{realm}", "aud": "dokhaniat-api",
        "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def test_affiliate_application_link_tracking_and_admin_controls(db, monkeypatch):
    db.add(ClubSettings(id=1, enabled=True, affiliate_enabled=True, affiliate_attribution_days=30))
    partner = AffiliatePartner(user_realm="creator", user_id=51, kind="creator", status="active", age_confirmed_at=datetime.now(timezone.utc))
    db.add(partner); db.commit()
    monkeypatch.setattr(settings, "internal_api_token", "affiliate-test-secret")
    def override_db():
        yield db
    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            user_token = realm_token(51, "content_creator", "creator")
            user = {"Authorization": f"Bearer {user_token}"}
            created = client.post("/club/affiliate/links", headers=user, json={"target_path": "/product/4", "product_id": 4})
            assert created.status_code == 200
            code = created.json()["code"]
            response = client.get(f"/r/{code}", follow_redirects=False)
            assert response.status_code == 302 and response.headers["location"] == "/product/4"
            cookie_name = affiliate_module.AFFILIATE_COOKIE_NAME
            assert f"{cookie_name}=" in response.headers["set-cookie"]
            assert client.get("/club/affiliate/report", headers=user).json()["clicks"] == 1
            visitor = response.cookies[cookie_name]
            resolved = client.get("/internal/club/affiliate/resolve", params={"visitor": visitor, "user_id": 52},
                                  headers={"X-Internal-Token": "affiliate-test-secret"})
            assert resolved.json()["affiliate_code"] == code
            secure_response = client.get(f"/r/{code}", headers={"X-Forwarded-Proto": "https"}, follow_redirects=False)
            assert "; Secure" in secure_response.headers["set-cookie"]
            assert client.get("/club/affiliate/report", headers=user).json()["clicks"] == 2
            admin = {"Authorization": f"Bearer {token(role='admin')}"}
            suspended = client.put(f"/admin/club/affiliate/partners/{partner.id}", headers=admin,
                json={"status": "suspended", "reason": "review"})
            assert suspended.status_code == 200 and suspended.json()["status"] == "suspended"
            assert client.get(f"/r/{code}").status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_affiliate_redirect_without_attribution_window_fails_open(db, monkeypatch):
    db.add(ClubSettings(id=1, enabled=True, affiliate_enabled=True, affiliate_attribution_days=0))
    partner = AffiliatePartner(user_id=61, kind="creator", status="active")
    db.add(partner); db.flush()
    link = AffiliateLink(partner_id=partner.id, code="AFFOPEN01", target_path="/products/4")
    db.add(link); db.commit()
    monkeypatch.setattr(settings, "internal_api_token", "affiliate-test-secret")

    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            response = client.get("/r/AFFOPEN01", follow_redirects=False)
            assert response.status_code == 302
            assert response.headers["location"] == "/products/4"
            assert f"{affiliate_module.AFFILIATE_COOKIE_NAME}=" not in response.headers.get("set-cookie", "")
            assert db.query(AffiliateAttribution).count() == 0
    finally:
        app.dependency_overrides.clear()


def test_affiliate_commission_is_idempotent_self_purchase_blocked_and_waits_for_return_window(db):
    cfg = ClubSettings(id=1, affiliate_enabled=True, return_window_days=14)
    partner = AffiliatePartner(user_id=17, status="active", payout_mode="points")
    db.add_all([cfg, partner]); db.flush()
    link = AffiliateLink(partner_id=partner.id, code="AFFILIATE01", target_path="/")
    db.add_all([link, AffiliateCategoryRate(category_id=None, rate_percent=5, active=True)]); db.commit()
    order = {"order_id": 100, "user_id": 18, "affiliate_code": "AFFILIATE01", "discount_toman": 0,
        "vendor_orders": [], "returns": []}
    vo = {"id": 200, "status": "delivered", "delivered_at": datetime.now(timezone.utc).isoformat(),
        "items": [{"id": 1, "unit_price_toman": 10000, "qty": 2}]}
    assert process_order(db, order, vo, cfg)
    row = db.query(__import__("app.points.models", fromlist=["AffiliateCommission"]).AffiliateCommission).one()
    assert row.base_toman == 20000 and row.amount_toman == 1000 and row.status == "pending"
    assert process_order(db, order, vo, cfg)
    assert db.query(__import__("app.points.models", fromlist=["AffiliateCommission"]).AffiliateCommission).count() == 1
    self_order = {**order, "order_id": 101, "user_id": partner.user_id}
    assert process_order(db, self_order, {**vo, "id": 201}, cfg) is False


def test_return_after_payout_keeps_paid_state_and_records_one_negative_adjustment(db):
    cfg = ClubSettings(id=1, affiliate_enabled=True, affiliate_points_per_toman=1)
    partner = AffiliatePartner(user_id=171, status="active", payout_mode="cash")
    db.add_all([cfg, partner]); db.flush()
    link = AffiliateLink(partner_id=partner.id, code="AFFPAID01", target_path="/")
    payout = AffiliatePayout(partner_id=partner.id, mode="cash", amount_toman=500, status="paid")
    db.add_all([link, payout]); db.flush()
    commission = AffiliateCommission(partner_id=partner.id, order_id=710, vendor_order_id=720,
        base_toman=10000, rate_percent=5, amount_toman=500, payout_mode="cash", status="paid")
    db.add(commission); db.flush()
    db.add(AffiliatePayoutItem(payout_id=payout.id, commission_id=commission.id)); db.commit()
    order = {"order_id": 710, "user_id": 172, "affiliate_code": link.code, "returns": []}
    vendor_order = {"id": 720, "status": "refunded", "items": []}

    assert process_order(db, order, vendor_order, cfg)
    assert process_order(db, order, vendor_order, cfg)
    db.refresh(commission)
    adjustments = db.query(AffiliateCommissionAdjustment).all()
    assert commission.status == "paid"
    assert commission.amount_toman == 500
    assert len(adjustments) == 1
    assert adjustments[0].amount_toman == -500
    assert adjustments[0].status == "needs_review"


def test_affiliate_uses_targeted_level_direct_and_vendor_rates_on_discounted_item_lines(db, monkeypatch):
    from app.points.models import AffiliateCommission

    monkeypatch.setattr(settings, "payments_service_url", "http://payments")
    cfg = ClubSettings(id=1, affiliate_enabled=True, affiliate_direct_bonus_bp=300)
    level = AffiliateLevel(code="silver", name_fa="Silver", min_orders=1, bonus_bp=200, active=True)
    partner = AffiliatePartner(user_id=701, kind="creator", status="active", payout_mode="cash")
    db.add_all([cfg, level, partner]); db.flush()
    partner.level_id = level.id
    link = AffiliateLink(partner_id=partner.id, code="AFFTARGET01", target_path="/", product_id=101,
                         vendor_id=9)
    invite = AffiliateTargetedInvite(vendor_id=9, partner_id=partner.id, scope="all", rate_bp=700,
        status="accepted", starts_at=datetime.now(timezone.utc) - timedelta(days=1))
    category_rate = AffiliateCategoryRate(category_id=7, rate_bp=500, active=True)
    vendor_bonus = VendorAffiliateBonus(vendor_id=9, scope="all", extra_bp=100, active=True)
    db.add_all([link, invite, category_rate, vendor_bonus]); db.commit()

    now = datetime.now(timezone.utc)
    item = {"id": 88, "product_id": 101, "category_id": 7, "unit_price_toman": 10_000, "qty": 2}
    vendor_order = {"id": 301, "vendor_id": 9, "channel": "retail", "status": "delivered",
        "delivered_at": now.isoformat(), "items": [item]}
    order = {"order_id": 300, "user_id": 702, "affiliate_code": link.code, "paid_at": now.isoformat(),
        "discount_toman": 2_000, "vendor_orders": [vendor_order], "returns": []}

    assert process_order(db, order, vendor_order, cfg)
    commission = db.query(AffiliateCommission).one()
    assert commission.base_toman == 18_000
    assert commission.platform_amount_toman == 1_800
    assert commission.vendor_amount_toman == 1_440
    assert commission.amount_toman == 3_240
    assert commission.rate_bp == 1_800
    assert commission.vendor_fee_target_toman == 1_440

    # Declined and expired invitations fall back to the ordinary platform rate.
    for index, (status, ends_at) in enumerate([
        ("declined", None),
        ("accepted", now - timedelta(days=1)),
    ], start=1):
        fallback_partner = AffiliatePartner(user_id=710 + index, kind="creator", status="active")
        db.add(fallback_partner); db.flush()
        fallback_partner.level_id = level.id
        fallback_link = AffiliateLink(partner_id=fallback_partner.id, code=f"AFFBACK{index:02d}",
            target_path="/", product_id=101, vendor_id=9)
        fallback_invite = AffiliateTargetedInvite(vendor_id=9, partner_id=fallback_partner.id,
            scope="all", rate_bp=700, status=status,
            starts_at=now - timedelta(days=10), ends_at=ends_at)
        db.add_all([fallback_link, fallback_invite]); db.commit()
        fallback_vendor_order = {**vendor_order, "id": 301 + index}
        fallback_order = {**order, "order_id": 300 + index, "user_id": 720 + index,
            "affiliate_code": fallback_link.code, "vendor_orders": [fallback_vendor_order]}
        assert process_order(db, fallback_order, fallback_vendor_order, cfg)
        fallback_commission = db.query(AffiliateCommission).filter_by(order_id=300 + index).one()
        assert fallback_commission.platform_amount_toman == 1_800
        assert fallback_commission.vendor_amount_toman == 180


def test_targeted_invitation_rate_cannot_exceed_remaining_vendor_share(db):
    from app.affiliate import TargetedInviteIn, internal_create_vendor_affiliate_invite

    cfg = ClubSettings(id=1, enabled=True, affiliate_enabled=True, affiliate_direct_bonus_bp=300)
    level = AffiliateLevel(code="rate-check", name_fa="Rate", bonus_bp=200, active=True)
    partner = AffiliatePartner(user_id=731, kind="creator", status="active")
    db.add_all([cfg, level, partner]); db.flush()
    partner.level_id = level.id
    db.add(AffiliateCategoryRate(category_id=None, rate_bp=500, active=True))
    db.commit()

    body = TargetedInviteIn(partner_id=partner.id, scope="all", rate_bp=9001)
    with pytest.raises(HTTPException) as error:
        internal_create_vendor_affiliate_invite(9, body, db)
    assert error.value.status_code == 422
    assert error.value.detail["code"] == "targeted_rate_exceeds_vendor_share"
    assert "سهم باقی‌مانده" in error.value.detail["message_fa"]


def test_partial_return_after_paid_commission_records_only_returned_adjustment(db):
    cfg = ClubSettings(id=1, affiliate_enabled=True)
    partner = AffiliatePartner(user_id=811, status="active", payout_mode="cash")
    db.add_all([cfg, partner]); db.flush()
    link = AffiliateLink(partner_id=partner.id, code="AFFPARTIAL01", target_path="/")
    payout = AffiliatePayout(partner_id=partner.id, mode="cash", amount_toman=1_000, status="paid")
    db.add_all([link, payout, AffiliateCategoryRate(category_id=None, rate_percent=5, active=True)]); db.flush()
    commission = AffiliateCommission(partner_id=partner.id, order_id=910, vendor_order_id=920,
        base_toman=20_000, rate_percent=5, amount_toman=1_000, payout_mode="cash", status="paid")
    db.add(commission); db.flush()
    db.add(AffiliatePayoutItem(payout_id=payout.id, commission_id=commission.id)); db.commit()

    item = {"id": 99, "product_id": 7, "unit_price_toman": 10_000, "qty": 2}
    vendor_order = {"id": 920, "vendor_id": 4, "status": "delivered", "items": [item]}
    order = {"order_id": 910, "user_id": 812, "affiliate_code": link.code, "discount_toman": 0,
        "vendor_orders": [vendor_order], "returns": [{"vendor_order_id": 920, "status": "refunded",
            "items": [{"order_item_id": 99, "qty": 1}]}]}

    assert process_order(db, order, vendor_order, cfg)
    adjustment = db.query(AffiliateCommissionAdjustment).one()
    assert adjustment.amount_toman == -500
    assert adjustment.status == "needs_review"
    db.commit()
    assert process_order(db, order, vendor_order, cfg)
    assert db.query(AffiliateCommissionAdjustment).count() == 1
    db.refresh(adjustment)
    assert adjustment.amount_toman == -500


def test_vendor_funded_affiliate_fee_posts_and_reverses_idempotently(db, monkeypatch):
    from app.worker import post_affiliate_vendor_fees

    monkeypatch.setattr(settings, "payments_service_url", "http://payments")
    row = AffiliateCommission(partner_id=1, order_id=1001, vendor_order_id=1002, vendor_id=44,
        channel="retail", status="approved", vendor_fee_target_toman=100,
        vendor_fee_status="pending")
    db.add(row); db.commit()

    class Response:
        def raise_for_status(self):
            return None

    class Client:
        def __init__(self):
            self.posts = []

        def post(self, url, **kwargs):
            self.posts.append((url, kwargs["json"]))
            return Response()

    client = Client()
    assert post_affiliate_vendor_fees(client, db, True) == 1
    assert client.posts[0][1]["direction"] == "debit"
    assert client.posts[0][1]["amount_toman"] == 100
    db.refresh(row)
    assert row.vendor_fee_status == "posted" and row.vendor_fee_posted_toman == 100

    row.vendor_fee_target_toman = 40
    row.vendor_fee_status = "reversal_pending"
    db.commit()
    assert post_affiliate_vendor_fees(client, db, True) == 1
    assert client.posts[1][1]["direction"] == "credit"
    assert client.posts[1][1]["amount_toman"] == 60
    db.refresh(row)
    assert row.vendor_fee_status == "posted" and row.vendor_fee_reversed_toman == 60
    assert post_affiliate_vendor_fees(client, db, True) == 0
    assert len(client.posts) == 2


def test_creator_targeted_invitation_must_be_accepted_before_vendor_link(db):
    cfg = ClubSettings(id=1, affiliate_enabled=True, affiliate_attribution_days=30)
    partner = AffiliatePartner(user_realm="creator", user_id=951, kind="creator", status="active")
    db.add_all([cfg, partner]); db.flush()
    invite = AffiliateTargetedInvite(vendor_id=44, partner_id=partner.id, scope="all", rate_bp=100,
        status="invited")
    db.add(invite); db.commit()
    def override_db():
        yield db
    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            user_token = realm_token(951, "content_creator", "creator")
            user = {"Authorization": f"Bearer {user_token}"}
            assert client.post("/club/affiliate/links", headers=user,
                json={"target_path": "/", "vendor_id": 44}).status_code == 403
            invites = client.get("/club/affiliate/invites", headers=user)
            assert invites.status_code == 200 and invites.json()[0]["id"] == invite.id
            accepted = client.put(f"/club/affiliate/invites/{invite.id}", headers=user,
                                  json={"action": "accept"})
            assert accepted.status_code == 200 and accepted.json()["status"] == "accepted"
            assert client.post("/club/affiliate/links", headers=user,
                json={"target_path": "/", "vendor_id": 44}).status_code == 200
    finally:
        app.dependency_overrides.clear()


def test_customer_and_creator_affiliate_profiles_are_scoped_by_realm(db):
    db.add(ClubSettings(id=1, enabled=True, affiliate_enabled=True, affiliate_attribution_days=30))
    db.add_all([
        AffiliatePartner(user_realm="customer", user_id=88, kind="customer", status="active"),
        AffiliatePartner(user_realm="creator", user_id=88, kind="creator", status="active"),
    ])
    db.commit()
    def override_db():
        yield db
    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            customer = client.get("/club/affiliate/me", headers={
                "Authorization": f"Bearer {realm_token(88, 'customer', 'customer')}"})
            creator = client.get("/club/affiliate/me", headers={
                "Authorization": f"Bearer {realm_token(88, 'content_creator', 'creator')}"})
            assert customer.status_code == creator.status_code == 200
            assert customer.json()["kind"] == "customer"
            assert creator.json()["kind"] == "creator"
            assert customer.json()["id"] != creator.json()["id"]
    finally:
        app.dependency_overrides.clear()


def test_admin_cash_payout_csv_exports_each_approved_payout_once(db):
    partner = AffiliatePartner(user_id=981, status="active")
    db.add(partner); db.flush()
    payout = AffiliatePayout(partner_id=partner.id, mode="cash", amount_toman=123_456, status="approved")
    db.add(payout); db.commit()
    def override_db():
        yield db
    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            headers = {"Authorization": f"Bearer {token(role='super_admin')}"}
            response = client.post("/admin/club/affiliate/payouts/cash-batch.csv", headers=headers)
            assert response.status_code == 200
            assert response.headers["content-type"].startswith("text/csv")
            assert "123456" in response.text and "981" in response.text
            db.refresh(payout)
            assert payout.status == "exported"
            assert db.query(AffiliateCashBatch).count() == 1
            assert db.query(AffiliateCashBatchItem).filter_by(payout_id=payout.id).count() == 1
            assert client.post("/admin/club/affiliate/payouts/cash-batch.csv", headers=headers).status_code == 409
    finally:
        app.dependency_overrides.clear()


def test_legacy_cash_payout_writes_are_blocked_when_creator_wallet_is_enabled(db, monkeypatch):
    monkeypatch.setattr(settings, "feature_wallet", True)
    monkeypatch.setattr(settings, "feature_wallet_creator", True)
    partner = AffiliatePartner(user_id=982, status="active")
    cfg = ClubSettings(id=1, enabled=True, affiliate_enabled=True)
    payout = AffiliatePayout(partner_id=1, mode="cash", amount_toman=50, status="approved")
    db.add_all([cfg, partner]); db.flush()
    payout.partner_id = partner.id
    db.add(payout); db.commit()
    payout_id = payout.id

    def override_db():
        yield db
    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            admin = {"Authorization": f"Bearer {token(role='super_admin')}"}
            response = client.post("/admin/club/affiliate/payouts/cash-batch.csv", headers=admin)
            assert response.status_code == 409
            response = client.put(f"/admin/club/affiliate/payouts/{payout_id}", headers=admin,
                                  json={"status": "paid"})
            assert response.status_code == 409
        db.refresh(payout)
        assert payout.status == "approved"
        assert db.query(AffiliateCashBatch).count() == 0
    finally:
        app.dependency_overrides.clear()


def test_return_after_payout_request_holds_cash_payout_without_regressing_commission(db):
    cfg = ClubSettings(id=1, affiliate_enabled=True)
    partner = AffiliatePartner(user_id=181, status="active", payout_mode="cash")
    db.add_all([cfg, partner]); db.flush()
    link = AffiliateLink(partner_id=partner.id, code="AFFREQ01", target_path="/")
    payout = AffiliatePayout(partner_id=partner.id, mode="cash", amount_toman=700, status="requested")
    db.add_all([link, payout]); db.flush()
    commission = AffiliateCommission(partner_id=partner.id, order_id=810, vendor_order_id=820,
        base_toman=14000, rate_percent=5, amount_toman=700, payout_mode="cash", status="payout_requested")
    db.add(commission); db.flush()
    db.add(AffiliatePayoutItem(payout_id=payout.id, commission_id=commission.id)); db.commit()
    order = {"order_id": 810, "user_id": 182, "affiliate_code": link.code, "returns": []}
    vendor_order = {"id": 820, "status": "refunded", "items": []}

    assert process_order(db, order, vendor_order, cfg)
    db.refresh(commission); db.refresh(payout)
    adjustment = db.query(AffiliateCommissionAdjustment).one()
    assert commission.status == "payout_requested"
    assert payout.status == "review_required"
    assert adjustment.amount_toman == -700
    assert adjustment.status == "needs_review"
