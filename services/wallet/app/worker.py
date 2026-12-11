"""Run wallet maintenance outside the quiet hours required by the operations plan."""
from __future__ import annotations

import logging
import signal
import threading
from datetime import datetime
from zoneinfo import ZoneInfo

from app.db import SessionLocal
from app.ledger import expire_holds, offset_vendor_debt_from_existing_deposits, reconcile_balances
from app.gifts import expire_gift_lots
from app.config import settings
from app.ledger_sync import sync_club, sync_payments


_stop = threading.Event()
_TEHRAN = ZoneInfo("Asia/Tehran")
_logger = logging.getLogger("wallet.worker")


def _request_stop(_signum, _frame):
    _stop.set()


def maintenance_window_open(now: datetime | None = None) -> bool:
    now = now or datetime.now(_TEHRAN)
    if now.tzinfo is None:
        raise ValueError("maintenance time must be timezone-aware")
    return now.astimezone(_TEHRAN).hour >= 8


def run_maintenance_once(*, reconcile: bool = True) -> tuple[int, list[dict[str, int]]]:
    if not settings.feature_wallet:
        return 0, []
    with SessionLocal.begin() as session:
        expired = expire_holds(session) + expire_gift_lots(session)
        offsets = offset_vendor_debt_from_existing_deposits(session)
        if offsets:
            _logger.info("offset %s toman of vendor debt from existing deposits", offsets)
        discrepancies = reconcile_balances(session) if reconcile else []
    return expired, discrepancies


def run_sync_once() -> dict[str, int]:
    with SessionLocal() as session:
        try:
            counts = {}
            if settings.feature_wallet and settings.feature_wallet_vendor:
                counts["payments"] = sync_payments(session)
            if settings.feature_wallet and settings.feature_wallet_creator:
                counts["club"] = sync_club(session)
            return counts
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()


def main() -> None:
    signal.signal(signal.SIGTERM, _request_stop)
    signal.signal(signal.SIGINT, _request_stop)
    last_reconciliation_day = None
    last_sync = None
    while not _stop.wait(60):
        now = datetime.now(_TEHRAN)
        if not maintenance_window_open(now):
            continue
        reconcile_today = last_reconciliation_day != now.date()
        try:
            wallet_sync_enabled = settings.feature_wallet and (settings.feature_wallet_vendor or settings.feature_wallet_creator)
            if wallet_sync_enabled and (last_sync is None or (now - last_sync).total_seconds() >= 300):
                counts = run_sync_once()
                last_sync = now
                _logger.info("wallet ledger mirror sync completed: %s", counts)
            expired, discrepancies = run_maintenance_once(reconcile=reconcile_today)
            if expired:
                _logger.info("released or expired %s wallet items", expired)
            if reconcile_today:
                last_reconciliation_day = now.date()
                if discrepancies:
                    _logger.error("wallet balance reconciliation found discrepancies: %s", discrepancies)
                else:
                    _logger.info("wallet balance reconciliation is clean")
        except Exception:
            _logger.exception("wallet maintenance failed; it will retry on the next cycle")


if __name__ == "__main__":
    main()
