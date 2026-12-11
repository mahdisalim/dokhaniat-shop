import os
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, func, select, text, update, delete
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.db import Base
from app.finance_api import book_customer_topup
from app.ledger import InsufficientBalance, PostingSpec, create_hold, post_txn, write_audit
from app.models import WalletAccount, WalletAuditLog, WalletBalance, WalletHold, WalletPosting, WalletTransaction


RUN_TESTS = os.getenv("RUN_POSTGRES_WALLET_TESTS") == "1"
DATABASE_URL = os.getenv("DATABASE_URL", "")
pytestmark = pytest.mark.skipif(not RUN_TESTS or not DATABASE_URL.startswith("postgresql"), reason="requires PostgreSQL CI database")


def _session_factory():
    engine = create_engine(DATABASE_URL, pool_pre_ping=True, pool_size=8, max_overflow=0)
    return engine, sessionmaker(bind=engine, expire_on_commit=False)


def test_concurrent_holds_cannot_overspend_postgres():
    engine, SessionLocal = _session_factory()
    holder_id = f"wallet-race-{uuid.uuid4().hex}"
    try:
        with SessionLocal.begin() as session:
            post_txn(session, "opening_balance", [
                PostingSpec("system", "wallet-race-opening", "adjustments", -1000),
                PostingSpec("customer", holder_id, "topup", 1000),
            ], f"wallet-race-seed:{holder_id}", actor="system:test")

        barrier = threading.Barrier(2)

        def reserve(index):
            barrier.wait(timeout=15)
            try:
                with SessionLocal.begin() as session:
                    create_hold(
                        session, holder_type="customer", holder_id=holder_id, purpose="order",
                        amount_toman=700, idempotency_key=f"wallet-race-hold:{holder_id}:{index}",
                        expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
                        ref_id=f"race-order-{index}",
                    )
                return "created"
            except InsufficientBalance:
                return "insufficient"

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(reserve, (1, 2)))
        assert sorted(outcomes) == ["created", "insufficient"]

        with SessionLocal() as session:
            assert session.scalar(select(func.count()).select_from(WalletHold).where(
                WalletHold.holder_id == holder_id, WalletHold.status == "active"
            )) == 1
            account = session.execute(select(WalletAccount).where(
                WalletAccount.holder_type == "customer",
                WalletAccount.holder_id == holder_id,
                WalletAccount.bucket == "topup",
            )).scalar_one()
            assert session.get(WalletBalance, account.id).balance_toman == 300
    finally:
        engine.dispose()


def test_wallet_runtime_role_can_read_and_attempt_insert_on_every_wallet_table_postgres():
    engine, SessionLocal = _session_factory()
    try:
        with SessionLocal() as session:
            assert session.scalar(text("SELECT current_user")) == "wallet_app"
            table_names = sorted(name for name in Base.metadata.tables if name != "alembic_version")
            for name in table_names:
                quoted = '"' + name.replace('"', '""') + '"'
                can_select, can_insert = session.execute(text(
                    "SELECT has_table_privilege('wallet_app', :table_name, 'SELECT'), "
                    "has_table_privilege('wallet_app', :table_name, 'INSERT')"
                ), {"table_name": f"public.{name}"}).one()
                assert can_select and can_insert, f"wallet_app lacks SELECT/INSERT on {name}"
                session.execute(text(f"SELECT 1 FROM {quoted} LIMIT 0"))

                nested = session.begin_nested()
                try:
                    session.execute(text(f"INSERT INTO {quoted} DEFAULT VALUES"))
                except DBAPIError as exc:
                    nested.rollback()
                    sqlstate = getattr(exc.orig, "sqlstate", getattr(exc.orig, "pgcode", None))
                    assert sqlstate != "42501", f"wallet_app lacks INSERT on {name}"
                else:
                    nested.rollback()

            sequences = session.execute(text(
                "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE c.relkind = 'S' AND n.nspname = current_schema() ORDER BY c.relname"
            )).scalars().all()
            for sequence in sequences:
                allowed = session.scalar(text(
                    "SELECT has_sequence_privilege('wallet_app', :sequence_name, 'USAGE')"
                ), {"sequence_name": f"public.{sequence}"})
                assert allowed, f"wallet_app lacks USAGE on sequence {sequence}"
    finally:
        engine.dispose()


def test_concurrent_withdrawals_cannot_spend_deposit_or_overspend_available_postgres():
    engine, SessionLocal = _session_factory()
    holder_id = f"wallet-withdraw-race-{uuid.uuid4().hex}"
    try:
        with SessionLocal.begin() as session:
            post_txn(session, "opening_balance", [
                PostingSpec("system", "wallet-withdraw-race-opening", "adjustments", -1300),
                PostingSpec("vendor", holder_id, "available", 1000),
                PostingSpec("vendor", holder_id, "deposit", 200),
                PostingSpec("vendor", holder_id, "gift", 100),
            ], f"wallet-withdraw-race-seed:{holder_id}", actor="system:test")

        barrier = threading.Barrier(2)

        def reserve(index):
            barrier.wait(timeout=15)
            try:
                with SessionLocal.begin() as session:
                    create_hold(
                        session, holder_type="vendor", holder_id=holder_id, purpose="withdrawal",
                        amount_toman=700, idempotency_key=f"wallet-withdraw-race-hold:{holder_id}:{index}",
                        expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
                        ref_id=f"withdraw-race-{index}",
                    )
                return "created"
            except InsufficientBalance:
                return "insufficient"

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(reserve, (1, 2)))
        assert sorted(outcomes) == ["created", "insufficient"]

        with SessionLocal() as session:
            balances = {
                bucket: int(session.scalar(select(WalletBalance.balance_toman)
                    .join(WalletAccount, WalletAccount.id == WalletBalance.account_id)
                    .where(WalletAccount.holder_type == "vendor", WalletAccount.holder_id == holder_id,
                           WalletAccount.bucket == bucket)) or 0)
                for bucket in ("available", "reserved", "deposit", "gift")
            }
            assert balances == {"available": 300, "reserved": 700, "deposit": 200, "gift": 100}
    finally:
        engine.dispose()


def test_concurrent_customer_topup_callbacks_credit_once_postgres():
    engine, SessionLocal = _session_factory()
    holder_id = str(int(uuid.uuid4().int % 2_000_000_000) + 1)
    payment_id = int(uuid.uuid4().int % 2_000_000_000) + 1
    try:
        barrier = threading.Barrier(2)

        def credit(_index):
            barrier.wait(timeout=15)
            with SessionLocal.begin() as session:
                return book_customer_topup(session, customer_id=holder_id, payment_id=payment_id,
                                            amount_toman=2500)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(credit, (1, 2)))
        assert results[0]["transaction_id"] == results[1]["transaction_id"]

        with SessionLocal() as session:
            transactions = session.query(WalletTransaction).filter_by(
                idempotency_key=f"payment:{payment_id}"
            ).all()
            assert len(transactions) == 1
            account = session.execute(select(WalletAccount).where(
                WalletAccount.holder_type == "customer",
                WalletAccount.holder_id == holder_id,
                WalletAccount.bucket == "topup",
            )).scalar_one()
            assert session.get(WalletBalance, account.id).balance_toman == 2500
    finally:
        engine.dispose()


def test_postgres_triggers_and_runtime_grants_enforce_immutability():
    engine, SessionLocal = _session_factory()
    holder_id = f"wallet-immutable-{uuid.uuid4().hex}"
    try:
        with SessionLocal.begin() as session:
            txn = post_txn(session, "opening_balance", [
                PostingSpec("system", "wallet-immutable-opening", "adjustments", -20),
                PostingSpec("customer", holder_id, "topup", 20),
            ], f"wallet-immutable-seed:{holder_id}", actor="system:test")
            txn_id = txn.id
            posting_id = session.scalar(select(WalletPosting.id).where(WalletPosting.txn_id == txn_id))
            audit = write_audit(
                session, actor_type="system", actor_id=holder_id,
                action="ledger.test", entity="wallet_transaction", entity_id=txn_id,
            )
            audit_id = audit.id

        with SessionLocal() as session:
            permissions = session.execute(text("""
                SELECT has_table_privilege('wallet_app', 'wallet_transactions', 'SELECT'),
                       has_table_privilege('wallet_app', 'wallet_transactions', 'INSERT'),
                       has_table_privilege('wallet_app', 'wallet_transactions', 'UPDATE'),
                       has_table_privilege('wallet_app', 'wallet_transactions', 'DELETE'),
                       has_table_privilege('wallet_app', 'wallet_postings', 'SELECT'),
                       has_table_privilege('wallet_app', 'wallet_postings', 'INSERT'),
                       has_table_privilege('wallet_app', 'wallet_postings', 'UPDATE'),
                       has_table_privilege('wallet_app', 'wallet_postings', 'DELETE'),
                       has_table_privilege('wallet_app', 'wallet_audit_log', 'INSERT'),
                       has_table_privilege('wallet_app', 'wallet_audit_log', 'UPDATE'),
                       has_table_privilege('wallet_app', 'wallet_audit_log', 'DELETE')
            """)).one()
            assert tuple(permissions) == (True, True, False, False, True, True, False, False, True, False, False)

        with pytest.raises(DBAPIError):
            with SessionLocal.begin() as session:
                session.execute(update(WalletPosting).where(WalletPosting.id == posting_id).values(amount_toman=21))
        with pytest.raises(DBAPIError):
            with SessionLocal.begin() as session:
                session.execute(delete(WalletTransaction).where(WalletTransaction.id == txn_id))
        with pytest.raises(DBAPIError):
            with SessionLocal.begin() as session:
                session.execute(update(WalletTransaction).where(WalletTransaction.id == txn_id).values(note_fa="changed"))
        with pytest.raises(DBAPIError):
            with SessionLocal.begin() as session:
                session.execute(delete(WalletAuditLog).where(WalletAuditLog.id == audit_id))

        with pytest.raises(IntegrityError):
            with SessionLocal.begin() as session:
                account_ids = []
                for holder, bucket in (("wallet-unbalanced-a", "clearing"), ("wallet-unbalanced-b", "clearing")):
                    account = WalletAccount(holder_type="system", holder_id=holder, bucket=bucket, allow_negative=True)
                    session.add(account)
                    session.flush()
                    account_ids.append(account.id)
                broken = WalletTransaction(kind="test", idempotency_key=f"wallet-unbalanced:{uuid.uuid4().hex}")
                session.add(broken)
                session.flush()
                session.add_all([
                    WalletPosting(txn_id=broken.id, account_id=account_ids[0], amount_toman=-10),
                    WalletPosting(txn_id=broken.id, account_id=account_ids[1], amount_toman=9),
                ])
    finally:
        engine.dispose()
