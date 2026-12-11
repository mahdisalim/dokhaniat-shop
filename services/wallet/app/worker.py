"""Run wallet maintenance outside the quiet hours required by the operations plan."""
from __future__ import annotations

import logging
import signal
import threading
from datetime import datetime
from zoneinfo import ZoneInfo

from app.db import SessionLocal
from app.ledger import expire_holds, reconcile_balances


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
    with SessionLocal.begin() as session:
        expired = expire_holds(session)
        discrepancies = reconcile_balances(session) if reconcile else []
    return expired, discrepancies


def main() -> None:
    signal.signal(signal.SIGTERM, _request_stop)
    signal.signal(signal.SIGINT, _request_stop)
    last_reconciliation_day = None
    while not _stop.wait(60):
        now = datetime.now(_TEHRAN)
        if not maintenance_window_open(now):
            continue
        reconcile_today = last_reconciliation_day != now.date()
        try:
            expired, discrepancies = run_maintenance_once(reconcile=reconcile_today)
            if expired:
                _logger.info("released %s expired wallet holds", expired)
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
