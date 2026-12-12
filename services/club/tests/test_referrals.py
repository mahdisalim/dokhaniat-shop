from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from app import referral_engine, referrals
from app.points.models import (
    ClubAccount,
    ClubBatch,
    ClubLedger,
    ClubOrderSync,
    ClubReferral,
    ClubReferralCampaign,
    ClubReferralCode,
    ClubSettings,
)


def _campaign(db, **values):
    campaign = ClubReferralCampaign(name_fa="دعوت دوستان", active=True, **values)
    db.add(campaign)
    db.flush()
    return campaign


def _referral(db, campaign_id: int, *, inviter=99, invitee=44, status="registered"):
    row = ClubReferral(campaign_id=campaign_id, inviter_user_id=inviter,
                       invitee_user_id=invitee, status=status)
    db.add(row)
    db.flush()
    return row


def test_referral_profile_creates_one_stable_code_and_shows_active_campaign(db, club_client):
    db.add(ClubSettings(id=1, enabled=True, return_window_days=7))
    _campaign(db, inviter_kind="points", inviter_points=12, invitee_kind="code",
              invitee_discount_kind="fixed", invitee_discount_value=500)
    db.commit()

    first = club_client.get("/me/referral")
    second = club_client.get("/me/referral")

    assert first.status_code == second.status_code == 200
    assert first.json()["active"] is True
    assert first.json()["code"] == second.json()["code"]
    assert first.json()["link_path"] == f"/?ref={first.json()['code']}"
    assert first.json()["campaign"]["inviter"] == {"kind": "points", "points": 12}
    assert db.query(ClubReferralCode).filter_by(user_id=44).count() == 1


def test_referral_claim_success_then_replay_is_rejected(db, club_client, monkeypatch):
    db.add(ClubSettings(id=1, enabled=True, return_window_days=7))
    campaign = _campaign(db)
    db.add(ClubReferralCode(user_id=99, code="FRIEND99"))
    db.commit()
    monkeypatch.setattr(referrals, "_orders_get", lambda *_args, **_kwargs: {"eligible": True})

    first = club_client.post("/referral/claim", json={"code": " friend-99 "})
    replay = club_client.post("/referral/claim", json={"code": "FRIEND99"})

    assert first.status_code == 200
    assert first.json()["status"] == "registered"
    assert db.query(ClubReferral).filter_by(campaign_id=campaign.id, inviter_user_id=99,
                                            invitee_user_id=44).count() == 1
    assert replay.status_code == 409
    assert replay.json()["detail"]["code"] == "referral_exists"


def test_referral_claim_rejects_invalid_self_admin_and_existing_order(db, club_client, monkeypatch):
    db.add(ClubSettings(id=1, enabled=True, return_window_days=7))
    _campaign(db)
    db.add_all([ClubReferralCode(user_id=99, code="FRIEND99"),
                ClubReferralCode(user_id=44, code="OWNCODE44")])
    db.commit()
    monkeypatch.setattr(referrals, "_orders_get", lambda *_args, **_kwargs: {"eligible": True})

    invalid = club_client.post("/referral/claim", json={"code": "MISSING"})
    self_invite = club_client.post("/referral/claim", json={"code": "OWNCODE44"})
    assert invalid.status_code == 404
    assert invalid.json()["detail"]["code"] == "referral_invalid"
    assert self_invite.status_code == 409
    assert self_invite.json()["detail"]["code"] == "referral_self"

    monkeypatch.setattr(referrals, "_orders_get", lambda *_args, **_kwargs: {"eligible": False})
    prior_order = club_client.post("/referral/claim", json={"code": "FRIEND99"})
    assert prior_order.status_code == 409
    assert prior_order.json()["detail"]["code"] == "referral_not_new_customer"

    from app.main import app
    app.dependency_overrides[referrals._auth_payload] = lambda: {
        "sub": "44", "role": "super_admin", "type": "access",
    }
    try:
        admin = club_client.post("/referral/claim", json={"code": "FRIEND99"})
    finally:
        app.dependency_overrides[referrals._auth_payload] = lambda: {
            "sub": "44", "role": "customer", "type": "access",
        }
    assert admin.status_code == 409
    assert admin.json()["detail"]["code"] == "referral_admin_forbidden"


def test_referral_claim_requires_club_campaign_and_return_window(db, club_client, monkeypatch):
    db.add(ClubSettings(id=1, enabled=False, return_window_days=7))
    _campaign(db)
    db.add(ClubReferralCode(user_id=99, code="FRIEND99"))
    db.commit()
    monkeypatch.setattr(referrals, "_orders_get", lambda *_args, **_kwargs: {"eligible": True})

    disabled = club_client.post("/referral/claim", json={"code": "FRIEND99"})
    assert disabled.status_code == 409
    assert disabled.json()["detail"]["code"] == "club_disabled"

    db.get(ClubSettings, 1).enabled = True
    db.query(ClubReferralCampaign).update({"active": False})
    db.commit()
    inactive = club_client.post("/referral/claim", json={"code": "FRIEND99"})
    assert inactive.status_code == 409
    assert inactive.json()["detail"]["code"] == "referral_no_campaign"

    db.query(ClubReferralCampaign).update({"active": True})
    db.get(ClubSettings, 1).return_window_days = None
    db.commit()
    unconfigured = club_client.post("/referral/claim", json={"code": "FRIEND99"})
    assert unconfigured.status_code == 409
    assert unconfigured.json()["detail"]["code"] == "referral_not_configured"


def test_order_points_is_private_and_reports_earned_pending_and_spent(db, club_client, monkeypatch):
    now = datetime.now(timezone.utc)
    db.add(ClubSettings(id=1, enabled=True))
    db.add(ClubOrderSync(vendor_order_id=7001, order_id=700, vendor_id=2, user_id=44,
                         channel="retail", touched_at="", reversed_points=3))
    batch = ClubBatch(user_id=44, points_total=20, points_left=10, status="available",
                      channel="retail", vendor_order_id=7001, earned_at=now,
                      finalize_at=now, expires_at=now + timedelta(days=30))
    pending = ClubBatch(user_id=44, points_total=5, points_left=5, status="pending",
                        channel="retail", vendor_order_id=7002, earned_at=now,
                        finalize_at=now + timedelta(days=3), expires_at=now + timedelta(days=30))
    db.add_all([batch, pending])
    db.flush()
    db.add_all([
        ClubOrderSync(vendor_order_id=7002, order_id=700, vendor_id=2, user_id=44,
                      channel="retail", touched_at="", reversed_points=0),
        ClubLedger(user_id=44, kind="spend", channel="retail", points=-4, batch_id=batch.id,
                   ref_type="test-spend", ref_id=1),
    ])
    db.commit()
    monkeypatch.setattr(referrals, "_orders_get", lambda path, **_kwargs: {
        "owned": path.endswith("/700/ownership"),
    })

    own = club_client.get("/me/orders/700")
    others = club_client.get("/me/orders/701")

    assert own.status_code == 200
    assert own.json()["points_earned"] == 17
    assert own.json()["pending_points"] == 5
    assert own.json()["spent_points"] == 4
    assert own.json()["state"] == "mixed"
    assert others.status_code == 404
    assert others.json()["detail"]["code"] == "order_not_found"


def test_order_points_disabled_does_not_query_orders(db, club_client, monkeypatch):
    db.add(ClubSettings(id=1, enabled=False))
    db.commit()
    monkeypatch.setattr(referrals, "_orders_get", lambda *_args, **_kwargs: (_ for _ in ()).throw(
        AssertionError("disabled club must not contact Orders")))

    response = club_client.get("/me/orders/700")

    assert response.status_code == 200
    assert response.json() == {"enabled": False}


class _FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


class _FakeOrdersClient:
    def __init__(self):
        self.payloads = []

    def post(self, url, *, headers, json):
        self.payloads.append({"url": url, "headers": headers, "body": json})
        return _FakeResponse({"id": len(self.payloads), "code": f"CLUBCODE{len(self.payloads)}"})


def test_referral_rewards_wait_for_return_window_and_replay_once(db, monkeypatch):
    now = datetime(2026, 12, 10, 12, tzinfo=timezone.utc)
    db.add(ClubSettings(id=1, enabled=True, return_window_days=5, expiry_days=90))
    campaign = _campaign(db, inviter_kind="points", inviter_points=25,
                         invitee_kind="points", invitee_points=10)
    referral = _referral(db, campaign.id)
    db.commit()
    order = {"order_id": 700, "user_id": 44, "returns": [], "vendor_orders": [{
        "status": "delivered", "delivered_at": now.isoformat(), "self_dealing": False,
    }]}
    cfg = db.get(ClubSettings, 1)

    assert referral_engine.process_order(db, order, cfg, now=now) is True
    assert referral.status == "pending"
    assert referral.reward_eligible_at == now + timedelta(days=5)
    db.flush()
    assert referral_engine.finalize_due(db, _FakeOrdersClient(), cfg, now=now + timedelta(days=4)) == 0
    assert db.query(ClubLedger).filter_by(kind="earn_referral").count() == 0

    eligible_at = now + timedelta(days=5)
    assert referral_engine.finalize_due(db, _FakeOrdersClient(), cfg, now=eligible_at) == 1
    assert referral_engine.finalize_due(db, _FakeOrdersClient(), cfg, now=eligible_at) == 0
    db.commit()
    assert referral.status == "rewarded"
    assert db.query(ClubLedger).filter_by(kind="earn_referral").count() == 2
    assert db.query(ClubBatch).filter(ClubBatch.user_id.in_([44, 99]),
                                     ClubBatch.source_kind == "earn_referral").count() == 2


def test_referral_cancel_or_open_return_before_finalization_is_not_rewarded(db):
    now = datetime(2026, 12, 10, 12, tzinfo=timezone.utc)
    db.add(ClubSettings(id=1, enabled=True, return_window_days=2))
    campaign = _campaign(db, inviter_kind="points", inviter_points=25,
                         invitee_kind="points", invitee_points=10)
    referral = _referral(db, campaign.id)
    db.commit()
    cfg = db.get(ClubSettings, 1)
    order = {"order_id": 701, "user_id": 44, "returns": [{"status": "requested"}],
             "vendor_orders": [{"status": "delivered", "delivered_at": now.isoformat()}]}

    assert referral_engine.process_order(db, order, cfg, now=now) is True
    assert referral.status == "rejected"
    assert referral.reject_reason
    db.flush()
    assert referral_engine.finalize_due(db, _FakeOrdersClient(), cfg, now=now + timedelta(days=3)) == 0
    assert db.query(ClubLedger).filter_by(kind="earn_referral").count() == 0


def test_referral_inviter_cap_applies_across_same_worker_batch(db):
    now = datetime(2026, 12, 10, 12, tzinfo=timezone.utc)
    db.add(ClubSettings(id=1, enabled=True, return_window_days=0))
    campaign = _campaign(db, inviter_kind="points", inviter_points=10,
                         invitee_kind="none", max_rewards_per_inviter=1)
    first = _referral(db, campaign.id, invitee=44, status="pending")
    second = _referral(db, campaign.id, invitee=45, status="pending")
    first.reward_eligible_at = second.reward_eligible_at = now
    db.commit()
    cfg = db.get(ClubSettings, 1)

    assert referral_engine.finalize_due(db, _FakeOrdersClient(), cfg, now=now) == 2
    db.commit()

    assert db.query(ClubLedger).filter_by(user_id=99, kind="earn_referral").count() == 1
    assert sum(row.inviter_rewarded_at is not None for row in (first, second)) == 1
    assert sum(bool(row.inviter_reward_note) for row in (first, second)) == 1


def test_referral_code_rewards_use_stable_orders_sources_and_store_codes(db, monkeypatch):
    now = datetime(2026, 12, 10, 12, tzinfo=timezone.utc)
    db.add(ClubSettings(id=1, enabled=True, return_window_days=0, code_prefix="CLUB"))
    campaign = _campaign(db, inviter_kind="code", inviter_discount_kind="percent",
                         inviter_discount_value=5, inviter_code_valid_days=20,
                         invitee_kind="code", invitee_discount_kind="fixed",
                         invitee_discount_value=500, invitee_code_valid_days=10)
    referral = _referral(db, campaign.id)
    referral.status = "pending"
    referral.invitee_first_order_id = 702
    referral.reward_eligible_at = now
    db.commit()
    cfg = db.get(ClubSettings, 1)
    monkeypatch.setattr(referral_engine.app_settings, "orders_service_url", "http://orders")
    monkeypatch.setattr(referral_engine.app_settings, "internal_api_token", "test-token")
    client = _FakeOrdersClient()
    notifications = []

    assert referral_engine.finalize_due(db, client, cfg, now=now, notifications=notifications) == 1
    db.commit()
    assert referral.status == "rewarded"
    assert referral.inviter_code_id == 1 and referral.inviter_reward_code == "CLUBCODE1"
    assert referral.invitee_code_id == 2 and referral.invitee_reward_code == "CLUBCODE2"
    assert {item["body"]["source_ref"] for item in client.payloads} == {
        f"club_referral:{referral.id}:inviter", f"club_referral:{referral.id}:invitee",
    }
    assert {item["user_id"] for item in notifications} == {44, 99}
    assert all(item["event"] == "club_reward_code" for item in notifications)
    assert len({item["idempotency_key"] for item in notifications}) == 2
    assert referral_engine.finalize_due(db, client, cfg, now=now) == 0
    assert len(client.payloads) == 2
