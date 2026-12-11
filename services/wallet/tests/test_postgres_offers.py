import os
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings
from app.ledger import PostingSpec, post_txn, reconcile_balances
from app.models import OfferPurchase, PlatformOffer
from app.offers import OfferError, buy_offer


RUN_TESTS = os.getenv("RUN_POSTGRES_WALLET_TESTS") == "1"
DATABASE_URL = os.getenv("DATABASE_URL", "")
pytestmark = pytest.mark.skipif(not RUN_TESTS or not DATABASE_URL.startswith("postgresql"),
                                reason="requires PostgreSQL CI database")


def test_offer_capacity_is_serialized_under_concurrent_purchase(monkeypatch):
    monkeypatch.setattr(settings, "feature_wallet", True)
    monkeypatch.setattr(settings, "feature_wallet_offers", True)
    monkeypatch.setattr(settings, "feature_wallet_vendor", True)
    monkeypatch.setattr(settings, "feature_wallet_creator", True)
    engine = create_engine(DATABASE_URL, pool_pre_ping=True, pool_size=8, max_overflow=0)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
    suffix = uuid.uuid4().hex
    holder_ids = [f"wallet-offer-race-{suffix}-{index}" for index in (1, 2)]
    try:
        with SessionLocal.begin() as session:
            offer = PlatformOffer(
                code="RACE-" + suffix[:24].upper(),
                title_fa="آزمون ظرفیت هم‌زمان",
                description_fa="",
                holder_types=["customer"],
                price_toman=75,
                starts_at=datetime.now(timezone.utc) - timedelta(minutes=1),
                ends_at=datetime.now(timezone.utc) + timedelta(hours=1),
                capacity=1,
                per_holder_limit=1,
                fulfillment_type="manual",
                fulfillment_config_json={},
                requires_approval=True,
                active=True,
                created_by="pg-test",
            )
            session.add(offer)
            session.flush()
            offer_id = offer.id
            for holder_id in holder_ids:
                post_txn(session, "opening_balance", [
                    PostingSpec("system", "offer-race-opening", "adjustments", -200),
                    PostingSpec("customer", holder_id, "topup", 200),
                ], f"wallet-offer-race-seed:{holder_id}", actor="system:test")

        barrier = threading.Barrier(2)

        def purchase(holder_id):
            barrier.wait(timeout=15)
            try:
                with SessionLocal.begin() as session:
                    buy_offer(session, offer_id=offer_id, holder_type="customer", holder_id=holder_id,
                              idempotency_key="wallet-offer-race:" + holder_id)
                return "paid"
            except OfferError as exc:
                return exc.code

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(purchase, holder_ids))
        assert sorted(outcomes) == ["paid", "platform_offer_sold_out"]

        with SessionLocal() as session:
            assert session.scalar(select(func.count()).select_from(OfferPurchase)
                                  .where(OfferPurchase.offer_id == offer_id)) == 1
            assert reconcile_balances(session) == []
    finally:
        engine.dispose()
