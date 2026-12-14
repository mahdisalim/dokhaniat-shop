from datetime import datetime, timedelta, timezone

from app.points import core
from app.points.models import ClubAccount, ClubBatch, ClubLedger


def test_points_and_idempotency_are_scoped_by_identity_realm(db):
    now = datetime.now(timezone.utc)
    customer = core.credit(db, 77, 12, "affiliate", "affiliate_payout", 9,
                           now=now, user_realm="customer")
    creator = core.credit(db, 77, 30, "affiliate", "affiliate_payout", 9,
                          now=now, user_realm="creator")
    db.commit()

    assert customer is not None and creator is not None and customer.id != creator.id
    assert core.balance(db, 77, now, "customer") == 12
    assert core.balance(db, 77, now, "creator") == 30
    assert db.get(ClubAccount, ("customer", 77)).balance_cache == 12
    assert db.get(ClubAccount, ("creator", 77)).balance_cache == 30
    assert db.query(ClubLedger).filter_by(user_realm="customer", user_id=77).count() == 1
    assert db.query(ClubLedger).filter_by(user_realm="creator", user_id=77).count() == 1


def test_creator_point_expiry_does_not_change_customer_balance(db):
    now = datetime.now(timezone.utc)
    db.add_all([
        ClubAccount(user_realm="customer", user_id=91, balance_cache=8),
        ClubAccount(user_realm="creator", user_id=91, balance_cache=21),
        ClubBatch(user_realm="customer", user_id=91, points_total=8, points_left=8, status="available",
                  earned_at=now, finalize_at=now, expires_at=now + timedelta(days=5)),
        ClubBatch(user_realm="creator", user_id=91, points_total=21, points_left=21, status="available",
                  earned_at=now, finalize_at=now, expires_at=now - timedelta(seconds=1)),
    ])
    db.commit()

    core.expire_due(db, now=now)
    db.commit()
    assert core.balance(db, 91, now, "customer") == 8
    assert core.balance(db, 91, now, "creator") == 0
