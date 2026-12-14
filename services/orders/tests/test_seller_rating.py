"""Score math, review ownership/moderation and an Orders-to-catalog worker batch."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json

import jwt
import test_orders as base

from app import seller_rating as rating, seller_reviews
from app.config import settings
from app.models import Order, VendorOrder
from app.rating_models import VendorScore


def authorization(uid, role="customer"):
    token = jwt.encode({"sub": str(uid), "role": role, "type": "access"}, settings.jwt_secret,
                       algorithm=settings.jwt_algorithm)
    return {"Authorization": f"Bearer {token}"}


def test_bayesian_mean_caps_and_rounding():
    config = rating.ScoreConfig()
    scores = rating.Metrics(n_due=10, n_on_time=9, n_paid=10, n_cancel_vendor=1,
                            n_delivered=10, n_return_vendor=1, stars_n=1, stars_sum=5)
    score, mean = rating.compute_score(scores, Decimal(4), config)
    assert mean == Decimal(25) / Decimal(6)
    assert score == Decimal("3.2")
    assert rating.compute_score(rating.Metrics(), Decimal(4), config) == (Decimal("4.7"), Decimal(4))


def test_review_moderation_and_channel_independent_score(monkeypatch):
    stamp = datetime.now(timezone.utc)
    buyer, vendor = 501, 602
    monkeypatch.setattr(settings, "seller_score_min_orders", 2)
    approved = authorization(801, "super_admin")
    paths = []
    with base.TestingSession() as db:
        for index, (channel, state) in enumerate((
            ("retail", "delivered"), ("wholesale", "delivered"), ("wholesale", "cancelled"),
            ("retail", "accepted"),
        )):
            order = Order(user_id=buyer, channel=channel, paid_at=stamp - timedelta(days=5))
            db.add(order)
            db.flush()
            vo = VendorOrder(order_id=order.id, vendor_id=vendor, channel=channel, status=state,
                             fulfillment_mode="vendor_direct", handover_due_at=stamp - timedelta(days=3),
                             created_at=stamp - timedelta(days=5))
            if state == "delivered":
                vo.delivered_at = stamp - timedelta(days=2)
                vo.on_time = index == 0
            if state == "cancelled":
                vo.cancel_fault = "vendor"
            db.add(vo)
            db.flush()
            paths.append(f"/orders/{order.id}/vendor-orders/{vo.id}/review")
        self_order = Order(user_id=800, paid_at=stamp - timedelta(days=5))
        db.add(self_order)
        db.flush()
        self_vo = VendorOrder(order_id=self_order.id, vendor_id=vendor, status="delivered",
                              delivered_at=stamp - timedelta(days=2), on_time=True)
        db.add(self_vo)
        db.flush()
        self_path = f"/orders/{self_order.id}/vendor-orders/{self_vo.id}/review"
        self_id = self_vo.id
        db.commit()

    def upstream(_url, path):
        if path.startswith("/internal/vendors/"):
            return {"owner_user_id": 800, "contact": {}}
        uid = int(path.split("/")[-2])
        phone = f"0912{uid:07d}"
        return {"phone": phone, "phone_verified": True, "full_name": "مهدی سلامی"}

    monkeypatch.setattr(seller_reviews, "upstream", upstream)
    assert base.client.post(paths[0], headers=authorization(999), json={"stars": 3}).status_code == 404
    assert base.client.post(paths[3], headers=authorization(buyer), json={"stars": 3}).status_code == 403
    response = base.client.post(paths[1], headers=authorization(buyer), json={"stars": 4, "comment": "سریع بود"})
    assert response.status_code == 201, response.text
    review_id = response.json()["id"]
    assert response.json()["display_name"] == "مهدی س."
    assert base.client.post(paths[1], headers=authorization(buyer), json={"stars": 4}).status_code == 409
    self_response = base.client.post(self_path, headers=authorization(800), json={"stars": 5})
    assert "detail" in self_response.json(), (self_response.status_code, self_response.text)
    assert self_response.json()["detail"]["code"] == "self_review"
    public = f"/public/vendors/{vendor}/reviews"
    assert base.client.get(public).json() == []
    admin_path = f"/admin/seller-reviews/{review_id}"
    assert base.client.post(admin_path + "/approve-comment", headers=approved, json={}).status_code == 200
    assert base.client.get(public).json()[0]["channel"] == "wholesale"
    assert base.client.post(admin_path + "/exclude", headers=approved, json={"reason": "آزمون"}).status_code == 200
    assert base.client.get(public).json() == []
    assert base.client.post(admin_path + "/include", headers=approved, json={"reason": "بازبینی"}).status_code == 200

    deliveries = []

    class Accepted:
        def raise_for_status(self):
            pass

    def publish(url, *, content, headers, timeout):
        deliveries.append((url, json.loads(content)))
        return Accepted()

    monkeypatch.setattr(rating.httpx, "put", publish)
    with base.TestingSession() as db:
        assert db.get(VendorOrder, self_id).self_dealing
        assert rating.run_batch(db, stamp + timedelta(seconds=1), limit=500) > 0
        score = db.get(VendorScore, vendor)
        assert not score.is_new and score.delivered_lifetime == 2 and score.window_days == 365
        assert score.n_paid == 4 and score.n_cancel_vendor == 1 and score.n_on_time == 1
        assert score.stars_sum == 4 and score.stars_n == 1
        assert json.loads(score.by_channel_json)["wholesale"]["n_paid"] == 2
    assert any(url.endswith(f"/vendors/{vendor}/rating") and payload["reviews_n"] == 1 for url, payload in deliveries)


def test_rating_retains_the_handover_deadline_after_the_operational_sla_clears(monkeypatch):
    from app.vendor_orders import VendorStatusIn, change_status
    from app import inventory_client

    stamp = datetime.now(timezone.utc)
    monkeypatch.setattr(inventory_client, "sync_suborder_inventory", lambda *_: None)
    with base.TestingSession() as db:
        order = Order(user_id=876, paid_at=stamp)
        db.add(order)
        db.flush()
        shipment = VendorOrder(order_id=order.id, vendor_id=22, status="accepted",
                               fulfillment_mode="vendor_direct", sla_due_at=stamp + timedelta(hours=1),
                               sla_kind="ship")
        db.add(shipment)
        db.flush()
        change_status(db, shipment, VendorStatusIn(vendor_id=22, status="shipped", tracking_code="1234"))
        assert shipment.sla_due_at is None
        assert rating.aware(shipment.handover_due_at) == stamp + timedelta(hours=1)
        assert shipment.on_time is True


def test_review_burst_holds_new_accounts_and_repeated_source(monkeypatch):
    stamp = datetime.now(timezone.utc)
    monkeypatch.setattr(settings, "review_burst_n", 1)

    def contacts(_, path):
        if "/vendors/" in path:
            return {"owner_user_id": None, "contact": {}}
        user_id = int(path.split("/")[-2])
        created = stamp - timedelta(days=1 if user_id < 904 else 30)
        return {"phone": None, "created_at": created.isoformat()}

    monkeypatch.setattr(seller_reviews, "upstream", contacts)
    for uid, vendor_id, ip, expected in (
        (901, 941, "192.0.2.1", "counted"), (902, 941, "192.0.2.2", "held"),
        (904, 942, "192.0.2.3", "counted"), (905, 942, "192.0.2.3", "held"),
    ):
        with base.TestingSession() as db:
            order = Order(user_id=uid, paid_at=stamp)
            db.add(order)
            db.flush()
            shipment = VendorOrder(order_id=order.id, vendor_id=vendor_id, status="delivered", delivered_at=stamp)
            db.add(shipment)
            db.flush()
            path = f"/orders/{order.id}/vendor-orders/{shipment.id}/review"
            db.commit()
        headers = {**authorization(uid), "X-Real-IP": ip}
        response = base.client.post(path, headers=headers, json={"stars": 4})
        assert response.status_code == 201
        assert response.json()["score_status"] == expected
        if expected == "held":
            edited = base.client.patch(path, headers=headers, json={"stars": 5})
            assert edited.json()["score_status"] == "held"


def test_identity_evidence_owner_member_mobile_and_no_evidence():
    from types import SimpleNamespace
    stamp=datetime.now(timezone.utc)
    vo=SimpleNamespace(vendor_id=725,rating_owner_user_id=314,created_at=stamp)
    vendor={"owner_user_id":999,"contact":{"phone":"09121234567"},"rating_memberships":[
        {"user_id":412,"start":(stamp-timedelta(days=1)).isoformat(),"end":(stamp+timedelta(days=1)).isoformat()},
        {"user_id":415,"start":(stamp+timedelta(days=1)).isoformat(),"end":None}]}
    def lookup(_,path):
        if "/vendors/" in path:
            return vendor
        user_id = int(path.split("/")[-2])
        return {"phone": {314: "09120000314", 412: "09120000412", 415: "09120000415"}.get(user_id)}
    assert not seller_reviews.identity_match(vo,314,{"phone":"09129999999","phone_verified":True},lookup)
    assert seller_reviews.identity_match(vo,314,{"phone":"09120000314","phone_verified":True},lookup)
    assert seller_reviews.identity_match(vo,412,{"phone":"09120000412","phone_verified":True},lookup)
    assert not seller_reviews.identity_match(vo,415,{"phone":"09120000415","phone_verified":True},lookup)
    assert seller_reviews.identity_match(vo,555,{"phone":"+989121234567","phone_verified":True},lookup)
    assert not seller_reviews.identity_match(vo,555,{"phone":"+989121234567","phone_verified":False},lookup)
    assert not seller_reviews.identity_match(vo,555,{},lookup)
