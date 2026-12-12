"""Unit tests for the local inventory backend: reserve/commit/release/restock, idempotency, concurrency."""
import os
os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "test-secret")

import threading
from concurrent.futures import ThreadPoolExecutor, as_completed

from fastapi import HTTPException
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import Base
from app import models  # noqa: F401
from app.models import Product
from app.inventory.local import LocalDbInventory

engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base.metadata.create_all(bind=engine)

inv = LocalDbInventory()


def _product(stock=5, reserved=0, sku="INV-1"):
    db = TestingSession()
    p = Product(sku=sku, name_fa="آزمایش انبار", price_toman=1000, stock=stock, reserved=reserved, is_active=True)
    db.add(p)
    db.commit()
    db.refresh(p)
    pid = p.id
    db.close()
    return pid


def test_reserve_commit_release_restock_and_idempotency():
    pid = _product(stock=5, sku="INV-flow")
    db = TestingSession()
    r = inv.reserve(db, 101, [{"product_id": pid, "qty": 2}])
    assert r["state"] == "reserved" and r["idempotent"] is False
    db = TestingSession()
    p = db.query(Product).get(pid)
    assert p.stock == 5 and p.reserved == 2
    # idempotent reserve
    r2 = inv.reserve(db, 101, [{"product_id": pid, "qty": 2}])
    assert r2["idempotent"] is True
    db = TestingSession()
    p = db.query(Product).get(pid)
    assert p.reserved == 2
    # commit
    r = inv.commit(db, 101)
    assert r["state"] == "committed"
    db = TestingSession()
    p = db.query(Product).get(pid)
    assert p.stock == 3 and p.reserved == 0
    r2 = inv.commit(db, 101)
    assert r2["idempotent"] is True
    db = TestingSession()
    p = db.query(Product).get(pid)
    assert p.stock == 3 and p.reserved == 0
    # restock after accept
    r = inv.restock(db, 101)
    assert r["state"] == "restocked"
    db = TestingSession()
    p = db.query(Product).get(pid)
    assert p.stock == 5 and p.reserved == 0
    r2 = inv.restock(db, 101)
    assert r2["idempotent"] is True
    db.close()


def test_release_before_accept():
    pid = _product(stock=4, sku="INV-rel")
    db = TestingSession()
    inv.reserve(db, 202, [{"product_id": pid, "qty": 1}])
    db = TestingSession()
    inv.release(db, 202)
    db = TestingSession()
    p = db.query(Product).get(pid)
    assert p.stock == 4 and p.reserved == 0
    r = inv.release(db, 202)
    assert r["idempotent"] is True
    db.close()


def test_insufficient_is_all_or_nothing():
    a = _product(stock=1, sku="INV-a")
    b = _product(stock=5, sku="INV-b")
    db = TestingSession()
    try:
        inv.reserve(db, 303, [{"product_id": a, "qty": 2}, {"product_id": b, "qty": 1}])
        assert False, "should fail"
    except HTTPException as e:
        assert e.status_code == 409
    db = TestingSession()
    assert db.query(Product).get(a).reserved == 0
    assert db.query(Product).get(b).reserved == 0
    db.close()


def test_adopt_legacy_keeps_available(monkeypatch):
    from app import stock_alerts

    monkeypatch.setattr(stock_alerts._stock_alert_pool, "submit", lambda *args, **kwargs: None)
    pid = _product(stock=3, sku="INV-legacy")  # already decremented by old payment path
    db = TestingSession()
    inv.adopt_legacy_reserve(db, 404, [{"product_id": pid, "qty": 2}])
    db = TestingSession()
    p = db.query(Product).get(pid)
    assert p.stock == 5 and p.reserved == 2  # available still 3
    r = inv.adopt_legacy_reserve(db, 404, [{"product_id": pid, "qty": 2}])
    assert r["idempotent"] is True
    db = TestingSession()
    p = db.query(Product).get(pid)
    assert p.stock == 5 and p.reserved == 2
    db.close()


def test_manual_adjust_requires_reason():
    pid = _product(stock=2, sku="INV-adj")
    db = TestingSession()
    try:
        inv.set_on_hand(db, pid, 8, reason="manual_adjust", note="")
        assert False
    except HTTPException as e:
        assert e.status_code == 400
    inv.set_on_hand(db, pid, 8, reason="manual_adjust", note="شمارش انبار")
    db = TestingSession()
    p = db.query(Product).get(pid)
    assert p.stock == 8
    led = inv.ledger(db, pid)
    assert any(x["reason"] == "manual_adjust" and x["delta_on_hand"] == 6 for x in led)
    db.close()


def test_parallel_reserve_last_unit_only_one_succeeds():
    """Two callers race for the last unit. Each session needs its own connection
    (the shared in-memory StaticPool would let one rollback wipe the other)."""
    import tempfile, pathlib
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    try:
        eng = create_engine(
            f"sqlite+pysqlite:///{path}",
            connect_args={"check_same_thread": False, "timeout": 15},
        )
        Base.metadata.create_all(bind=eng)
        Session = sessionmaker(bind=eng, autoflush=False, autocommit=False)
        db = Session()
        p = Product(sku="INV-race", name_fa="آزمایش انبار", price_toman=1000, stock=1, reserved=0, is_active=True)
        db.add(p); db.commit(); db.refresh(p)
        pid = p.id
        db.close()

        def attempt(order_id: int):
            db = Session()
            try:
                inv.reserve(db, order_id, [{"product_id": pid, "qty": 1}])
                return True
            except HTTPException:
                return False
            finally:
                db.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futs = [pool.submit(attempt, oid) for oid in (501, 502)]
            results = [f.result() for f in as_completed(futs)]
        assert results.count(True) == 1, results
        assert results.count(False) == 1
        db = Session()
        p = db.get(Product, pid)
        assert p.reserved == 1 and p.stock == 1
        db.close()
        eng.dispose()
    finally:
        pathlib.Path(path).unlink(missing_ok=True)


def test_quote_hold_adjust_release_and_transfer():
    pid = _product(stock=5, sku="INV-qh")
    db = TestingSession()
    r = inv.quote_hold(db, 77, [{"product_id": pid, "qty": 2}])
    assert r["state"] == "held"
    db = TestingSession()
    p = db.query(Product).get(pid)
    assert p.stock == 5 and p.reserved == 2
    r = inv.quote_adjust(db, 77, [{"product_id": pid, "qty": 3}])
    assert r["state"] == "held"
    db = TestingSession()
    p = db.query(Product).get(pid)
    assert p.reserved == 3
    r = inv.quote_transfer_to_order(db, 77, 501)
    assert r["held"] is True and r["state"] == "transferred"
    db = TestingSession()
    p = db.query(Product).get(pid)
    assert p.reserved == 3  # no double count
    # second transfer is idempotent
    r2 = inv.quote_transfer_to_order(db, 77, 501)
    assert r2.get("state") == "transferred" and r2.get("held") is False
    db = TestingSession()
    p = db.query(Product).get(pid)
    assert p.reserved == 3
    # release of transferred hold must not drop reserved
    r = inv.quote_release(db, 77)
    assert r["state"] == "transferred"
    db = TestingSession()
    p = db.query(Product).get(pid)
    assert p.reserved == 3
    db.close()


def test_quote_hold_insufficient_and_release():
    pid = _product(stock=2, sku="INV-qh-short")
    db = TestingSession()
    try:
        inv.quote_hold(db, 88, [{"product_id": pid, "qty": 3}])
        assert False, "expected 409"
    except HTTPException as e:
        assert e.status_code == 409
        assert "موجودی کافی" in str(e.detail)
    db = TestingSession()
    p = db.query(Product).get(pid)
    assert p.reserved == 0
    inv.quote_hold(db, 88, [{"product_id": pid, "qty": 2}])
    db = TestingSession()
    inv.quote_release(db, 88)
    db = TestingSession()
    p = db.query(Product).get(pid)
    assert p.reserved == 0
    db.close()
