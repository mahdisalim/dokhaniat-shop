from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx

from app.points import core
from app.points.models import ClubAccount, ClubBatch, ClubLedger, ClubReward, ClubRewardPurchase, ClubSettings
from app.points import rewards_api


def _wallet(db, points=20, channel="retail"):
    now = datetime.now(timezone.utc)
    db.add_all([
        ClubSettings(id=1, enabled=True, expiry_days=90),
        ClubAccount(user_id=44, balance_cache=points),
        ClubBatch(user_id=44, points_total=points, points_left=points, status="available", channel=channel,
                  earned_at=now, finalize_at=now, expires_at=now + timedelta(days=30)),
        ClubReward(id=1, title_fa="تخفیف خرید", points_cost=10, discount_kind="fixed", discount_value=5_000,
                   code_valid_days=7, channel_scope="all", active=True),
    ])
    db.flush()
    # The API and test setup share a session in this SQLite fixture. Persist the
    # pre-request wallet so an expected request rollback cannot undo the fixture.
    db.commit()


def _points_invariant(db):
    available = sum(row.points_left for row in db.query(ClubBatch).filter_by(user_id=44, status="available").all())
    assert available == core.balance(db, 44)


class _Response:
    def __init__(self, url, status, payload):
        self.status_code = status
        self.payload = payload
        self.request = httpx.Request("POST", url)

    def raise_for_status(self):
        if self.status_code >= 400:
            response = httpx.Response(self.status_code, request=self.request)
            raise httpx.HTTPStatusError("mock failure", request=self.request, response=response)

    def json(self):
        return self.payload


def _mock_orders(monkeypatch, *, fail_create=False):
    calls = []

    class Client:
        def __init__(self, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def post(self, url, **_kwargs):
            calls.append(url)
            if url.endswith("/close-by-source"):
                return _Response(url, 200, {"found": False, "active": False, "safe_to_refund": True})
            if fail_create:
                return _Response(url, 500, {"detail": "unavailable"})
            return _Response(url, 200, {"id": 71, "code": "CLB1234567890", "active": True, "created": True})

    monkeypatch.setattr(rewards_api, "httpx", SimpleNamespace(Client=Client))
    monkeypatch.setattr(rewards_api.settings, "orders_service_url", "http://orders")
    monkeypatch.setattr(rewards_api.settings, "internal_api_token", "test-token")
    return calls


def test_reward_redeem_spends_once_and_returns_same_code_for_replay(db, club_client, monkeypatch):
    _wallet(db)
    calls = _mock_orders(monkeypatch)
    body = {"idempotency_key": "redeem-once-0001", "channel": "retail"}

    first = club_client.post("/rewards/1/redeem", json=body)
    second = club_client.post("/rewards/1/redeem", json=body)

    assert first.status_code == second.status_code == 200
    assert first.json()["code"] == second.json()["code"] == "CLB1234567890"
    assert first.json()["points_spent"] == 10
    assert core.balance(db, 44) == 10
    assert db.query(ClubLedger).filter_by(kind="spend").count() == 1
    assert db.query(ClubRewardPurchase).filter_by(user_id=44).count() == 1
    assert len(calls) == 1
    _points_invariant(db)


def test_reward_redeem_insufficient_points_does_not_change_wallet(db, club_client, monkeypatch):
    _wallet(db, points=5)
    _mock_orders(monkeypatch)

    response = club_client.post("/rewards/1/redeem", json={"idempotency_key": "redeem-short-0001"})

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "insufficient_points"
    assert core.balance(db, 44) == 5
    assert db.query(ClubRewardPurchase).count() == 0
    assert db.query(ClubLedger).filter_by(kind="spend").count() == 0
    _points_invariant(db)


def test_reward_redeem_refunds_points_when_orders_confirms_no_code_was_created(db, club_client, monkeypatch):
    _wallet(db)
    calls = _mock_orders(monkeypatch, fail_create=True)

    response = club_client.post("/rewards/1/redeem", json={"idempotency_key": "redeem-fail-0001"})

    assert response.status_code == 502
    assert response.json()["detail"]["code"] == "reward_issue_failed"
    assert calls[-1].endswith("/close-by-source")
    assert core.balance(db, 44) == 20
    assert db.query(ClubRewardPurchase).filter_by(user_id=44).one().status == "failed"
    assert db.query(ClubLedger).filter_by(kind="spend").count() == 1
    assert db.query(ClubLedger).filter_by(kind="reward_refund").one().points == 10
    _points_invariant(db)
