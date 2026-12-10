from datetime import datetime, timezone
import jwt
from fastapi.testclient import TestClient
from app.config import settings
from app.db import get_db
from app.main import app
from app.points.models import AffiliatePartner, AffiliateCategoryRate, AffiliateLink, ClubSettings
from app.points.affiliate_engine import process_order
from test_admin import token


def test_affiliate_application_link_tracking_and_admin_controls(db, monkeypatch):
    db.add(ClubSettings(id=1, enabled=True, affiliate_enabled=True, affiliate_attribution_days=30))
    partner = AffiliatePartner(user_id=51, kind="creator", status="active", age_confirmed_at=datetime.now(timezone.utc))
    db.add(partner); db.commit()
    monkeypatch.setattr(settings, "internal_api_token", "affiliate-test-secret")
    def override_db():
        yield db
    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            user_token = jwt.encode({"sub": "51", "role": "customer", "type": "access",
                "exp": datetime.now(timezone.utc).timestamp() + 300}, settings.jwt_secret, algorithm=settings.jwt_algorithm)
            user = {"Authorization": f"Bearer {user_token}"}
            created = client.post("/club/affiliate/links", headers=user, json={"target_path": "/product/4", "product_id": 4})
            assert created.status_code == 200
            code = created.json()["code"]
            response = client.get(f"/r/{code}", follow_redirects=False)
            assert response.status_code == 302 and response.headers["location"] == "/product/4"
            assert "dkh_aff=" in response.headers["set-cookie"]
            assert client.get("/club/affiliate/report", headers=user).json()["clicks"] == 1
            visitor = response.cookies["dkh_aff"]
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


def test_affiliate_commission_is_idempotent_self_purchase_blocked_and_waits_for_return_window(db):
    cfg = ClubSettings(id=1, affiliate_enabled=True, return_window_days=14)
    partner = AffiliatePartner(user_id=17, status="active", payout_mode="points")
    db.add_all([cfg, partner]); db.flush()
    link = AffiliateLink(partner_id=partner.id, code="AFFILIATE01", target_path="/")
    db.add_all([link, AffiliateCategoryRate(category_id=None, rate_percent=5)]); db.commit()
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
