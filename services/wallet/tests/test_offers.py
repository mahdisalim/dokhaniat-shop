from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import Base
from app.ledger import PostingSpec, ensure_account, post_txn, reconcile_balances
from app.models import OfferPurchase, OfferPurchaseDecision, PlatformOffer, WalletAccount, WalletBalance, WalletGiftLot, WalletPosting, WalletTransaction
from app.offers import OfferError, buy_offer, decide_purchase


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db
        db.rollback()
    engine.dispose()


def _offer(session, *, holders=None, starts_at=None, ends_at=None, capacity=None, per_holder_limit=None, price=100):
    now = datetime.now(timezone.utc)
    row = PlatformOffer(
        code=f"OFFER-{id(session)}-{now.microsecond}",
        title_fa="پیشنهاد دستی",
        description_fa="",
        holder_types=holders or ["customer"],
        price_toman=price,
        starts_at=starts_at or now - timedelta(days=1),
        ends_at=ends_at or now + timedelta(days=1),
        capacity=capacity,
        per_holder_limit=per_holder_limit,
        fulfillment_type="manual",
        fulfillment_config_json={},
        requires_approval=True,
        active=True,
        created_by="admin-1",
    )
    session.add(row)
    session.flush()
    return row


def _fund(session, holder_type, holder_id, bucket, amount, key, *, lot_id=None):
    return post_txn(session, "opening_balance", [
        PostingSpec(holder_type, str(holder_id), bucket, amount, lot_id),
        PostingSpec("system", "offer-test-opening", "adjustments", -amount),
    ], key, actor="system:test")


def _balance(session, holder_type, holder_id, bucket):
    return int(session.scalar(
        select(WalletBalance.balance_toman)
        .join(WalletAccount, WalletAccount.id == WalletBalance.account_id)
        .where(WalletAccount.holder_type == holder_type,
               WalletAccount.holder_id == str(holder_id),
               WalletAccount.bucket == bucket)
    ) or 0)


def _enable(monkeypatch):
    monkeypatch.setattr(settings, "feature_wallet", True)
    monkeypatch.setattr(settings, "feature_wallet_offers", True)
    monkeypatch.setattr(settings, "feature_wallet_vendor", True)
    monkeypatch.setattr(settings, "feature_wallet_creator", True)


def test_purchase_is_idempotent_uses_full_wallet_and_posts_revenue(session, monkeypatch):
    _enable(monkeypatch)
    offer = _offer(session, price=100)
    _fund(session, "customer", "701", "topup", 160, "offer-topup-seed")

    first = buy_offer(session, offer_id=offer.id, holder_type="customer", holder_id="701",
                      idempotency_key="customer-offer-buy-01")
    replay = buy_offer(session, offer_id=offer.id, holder_type="customer", holder_id="701",
                       idempotency_key="customer-offer-buy-01")

    assert first.id == replay.id
    assert first.status == "paid"
    assert first.price_toman_snapshot == 100
    assert _balance(session, "customer", "701", "topup") == 60
    assert _balance(session, "system", "platform_revenue", "revenue") == 100
    assert session.scalar(select(func.count()).select_from(OfferPurchase)) == 1
    assert session.scalar(select(func.sum(WalletPosting.amount_toman))) == 0
    assert reconcile_balances(session) == []


def test_offer_purchase_checks_date_holder_capacity_and_per_holder_limit(session, monkeypatch):
    _enable(monkeypatch)
    now = datetime.now(timezone.utc)
    future = _offer(session, starts_at=now + timedelta(hours=1))
    with pytest.raises(OfferError) as outside_window:
        buy_offer(session, offer_id=future.id, holder_type="customer", holder_id="702",
                  idempotency_key="customer-offer-buy-02")
    assert outside_window.value.code == "platform_offer_inactive"

    customer_only = _offer(session, holders=["customer"], capacity=1, per_holder_limit=1)
    _fund(session, "vendor", "vendor-702", "deposit", 100, "offer-vendor-seed")
    with pytest.raises(OfferError) as wrong_holder:
        buy_offer(session, offer_id=customer_only.id, holder_type="vendor", holder_id="vendor-702",
                  idempotency_key="vendor-offer-buy-01")
    assert wrong_holder.value.status_code == 404

    _fund(session, "customer", "702", "topup", 500, "offer-customer-702-seed")
    _fund(session, "customer", "703", "topup", 500, "offer-customer-703-seed")
    buy_offer(session, offer_id=customer_only.id, holder_type="customer", holder_id="702",
              idempotency_key="customer-offer-buy-03")
    with pytest.raises(OfferError) as holder_limit:
        buy_offer(session, offer_id=customer_only.id, holder_type="customer", holder_id="702",
                  idempotency_key="customer-offer-buy-04")
    assert holder_limit.value.code == "platform_offer_holder_limit"
    with pytest.raises(OfferError) as sold_out:
        buy_offer(session, offer_id=customer_only.id, holder_type="customer", holder_id="703",
                  idempotency_key="customer-offer-buy-05")
    assert sold_out.value.code == "platform_offer_sold_out"


def test_rejection_refunds_exact_source_buckets_and_gift_lot(session, monkeypatch):
    _enable(monkeypatch)
    holder_id = "704"
    offer = _offer(session, price=100)
    gift_account = ensure_account(session, "customer", holder_id, "gift")
    lot = WalletGiftLot(account_id=gift_account.id, amount_toman=40, remaining_toman=0,
                        expires_at=datetime.now(timezone.utc) + timedelta(days=3))
    session.add(lot)
    session.flush()
    _fund(session, "customer", holder_id, "gift", 40, "offer-refund-gift-seed", lot_id=lot.id)
    _fund(session, "customer", holder_id, "topup", 100, "offer-refund-topup-seed")

    purchase = buy_offer(session, offer_id=offer.id, holder_type="customer", holder_id=holder_id,
                         idempotency_key="customer-offer-buy-refund")
    assert _balance(session, "customer", holder_id, "gift") == 0
    assert _balance(session, "customer", holder_id, "topup") == 40
    decide_purchase(session, purchase_id=purchase.id, action="start", actor="admin-1",
                     idempotency_key="offer-start-704")
    refunded = decide_purchase(session, purchase_id=purchase.id, action="reject", actor="admin-2",
                               idempotency_key="offer-reject-704",
                               reason_fa="اجرای خدمت ممکن نشد.")
    replay = decide_purchase(session, purchase_id=purchase.id, action="reject", actor="admin-2",
                             idempotency_key="offer-reject-704", reason_fa="اجرای خدمت ممکن نشد.")

    assert refunded.status == "refunded"
    assert replay.id == refunded.id
    assert _balance(session, "customer", holder_id, "gift") == 40
    assert _balance(session, "customer", holder_id, "topup") == 100
    assert _balance(session, "customer", holder_id, "refund") == 0
    assert _balance(session, "system", "platform_revenue", "revenue") == 0
    assert session.get(WalletGiftLot, lot.id).remaining_toman == 40
    assert session.scalar(select(func.sum(WalletPosting.amount_toman))) == 0
    assert session.scalar(select(func.count()).select_from(OfferPurchaseDecision)) == 2
    assert reconcile_balances(session) == []


@pytest.mark.parametrize("grace_days", [0, 5])
def test_rejection_refunds_expired_gift_by_order_refund_policy(session, monkeypatch, grace_days):
    _enable(monkeypatch)
    monkeypatch.setattr(settings, "gift_refund_grace_days", grace_days)
    holder_id = f"expired-gift-{grace_days}"
    offer = _offer(session, price=100)
    gift_account = ensure_account(session, "customer", holder_id, "gift")
    lot = WalletGiftLot(account_id=gift_account.id, amount_toman=100,
                        remaining_toman=0, expires_at=datetime.now(timezone.utc) + timedelta(days=2))
    session.add(lot)
    session.flush()
    _fund(session, "customer", holder_id, "gift", 100,
          f"offer-expired-gift-seed-{grace_days}", lot_id=lot.id)

    purchase = buy_offer(session, offer_id=offer.id, holder_type="customer", holder_id=holder_id,
                         idempotency_key=f"customer-expired-gift-buy-{grace_days}")
    lot.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    decide_purchase(session, purchase_id=purchase.id, action="start", actor="admin-1",
                    idempotency_key=f"offer-expired-gift-start-{grace_days}")
    refunded = decide_purchase(session, purchase_id=purchase.id, action="reject", actor="admin-2",
                               idempotency_key=f"offer-expired-gift-reject-{grace_days}",
                               reason_fa="بازپرداخت آزمایشی")

    assert refunded.status == "refunded"
    assert _balance(session, "system", "platform_revenue", "revenue") == 0
    if grace_days == 0:
        assert _balance(session, "customer", holder_id, "gift") == 0
        assert _balance(session, "system", "expired-order-gifts", "gift_expired") == 100
        assert session.scalar(select(func.count()).select_from(WalletGiftLot).where(
            WalletGiftLot.account_id == gift_account.id
        )) == 1
    else:
        assert _balance(session, "customer", holder_id, "gift") == 100
        lots = session.execute(select(WalletGiftLot).where(
            WalletGiftLot.account_id == gift_account.id
        ).order_by(WalletGiftLot.id)).scalars().all()
        assert len(lots) == 2
        assert lots[0].remaining_toman == 0
        assert lots[1].remaining_toman == 100
        new_expiry = lots[1].expires_at
        if new_expiry.tzinfo is None:
            new_expiry = new_expiry.replace(tzinfo=timezone.utc)
        assert new_expiry > datetime.now(timezone.utc)
    assert reconcile_balances(session) == []


def test_offer_decision_idempotency_rejects_key_reuse_with_different_action(session, monkeypatch):
    _enable(monkeypatch)
    offer = _offer(session)
    _fund(session, "customer", "706", "topup", 500, "offer-decision-idem-seed")
    purchase = buy_offer(session, offer_id=offer.id, holder_type="customer", holder_id="706",
                         idempotency_key="customer-offer-decision-buy")
    start = decide_purchase(session, purchase_id=purchase.id, action="start", actor="admin-1",
                            idempotency_key="offer-decision-key-706")
    replay = decide_purchase(session, purchase_id=purchase.id, action="start", actor="admin-1",
                             idempotency_key="offer-decision-key-706")
    assert replay.id == start.id and replay.status == "fulfilling"
    with pytest.raises(OfferError) as conflict:
        decide_purchase(session, purchase_id=purchase.id, action="reject", actor="admin-1",
                         idempotency_key="offer-decision-key-706", reason_fa="رد")
    assert conflict.value.code == "idempotency_conflict"
    assert purchase.status == "fulfilling"


def test_same_idempotency_key_with_different_offer_conflicts(session, monkeypatch):
    _enable(monkeypatch)
    first_offer = _offer(session)
    second_offer = _offer(session)
    _fund(session, "customer", "705", "topup", 500, "offer-idem-seed")
    buy_offer(session, offer_id=first_offer.id, holder_type="customer", holder_id="705",
              idempotency_key="customer-offer-idem")

    with pytest.raises(OfferError) as conflict:
        buy_offer(session, offer_id=second_offer.id, holder_type="customer", holder_id="705",
                  idempotency_key="customer-offer-idem")
    assert conflict.value.code == "idempotency_conflict"
    assert session.scalar(select(func.count()).select_from(WalletTransaction)
                          .where(WalletTransaction.kind == "platform_offer_sale")) == 1
