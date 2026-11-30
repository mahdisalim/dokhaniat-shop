"""Quote-hold sweep worker (#30).

Runs as its own compose service (`orders-worker`) so the API can be scaled without
several processes sweeping at once. Every QUOTE_SWEEP_INTERVAL_SEC seconds it releases
inventory holds of quotes that expired, were rejected/cancelled or superseded.
A heartbeat file lets the container healthcheck see that the loop is alive.
"""
from __future__ import annotations

import logging
import signal
import threading
import time
from pathlib import Path

from app.config import settings

log = logging.getLogger("orders.sweep")
HEARTBEAT = Path("/tmp/sweep-heartbeat")
_stop = threading.Event()


def sweep_once() -> int:
    from app.db import SessionLocal
    from app.quote_inventory import sweep_expired_holds

    db = SessionLocal()
    try:
        return sweep_expired_holds(db)
    except Exception:
        log.exception("quote hold sweep failed")
        return -1
    finally:
        db.close()


def expire_once() -> int:
    """Phase 3a: cancel unpaid orders whose payment deadline passed."""
    from app.db import SessionLocal
    from app.payment_expiry import expire_unpaid

    db = SessionLocal()
    try:
        return expire_unpaid(db)
    except Exception:
        log.exception("unpaid order expiry failed")
        db.rollback()
        return -1
    finally:
        db.close()


def remind_licenses() -> None:
    from zoneinfo import ZoneInfo
    from datetime import datetime
    from app.b2b import update_license_reminders
    from app.db import SessionLocal

    try:
        with SessionLocal() as db:
            update_license_reminders(db, datetime.now(ZoneInfo("Asia/Tehran")).date())
    except Exception:
        log.exception("license reminder sweep failed")


def deliver_once() -> int:
    """Phase 1: retry pending vendor-ecosystem events from the outbox."""
    if not (settings.vendor_events_url or "").strip():
        return 0
    from app.db import SessionLocal
    from app.vendor_orders import deliver_pending

    db = SessionLocal()
    try:
        return deliver_pending(db)
    except Exception:
        log.exception("outbox delivery failed")
        return -1
    finally:
        db.close()


def rate_sellers_once() -> None:
    from datetime import datetime, timezone
    from app.db import SessionLocal
    from app.seller_rating import run_batch
    from app.seller_reviews import check_historical_identities

    with SessionLocal() as db:
        try:
            stamp = datetime.now(timezone.utc)
            check_historical_identities(db, stamp, limit=24)
            run_batch(db, stamp, limit=12)
        except Exception:
            db.rollback()
            log.exception("seller rating run failed")


def _beat() -> None:
    try:
        HEARTBEAT.write_text(str(int(time.time())))
    except OSError:
        pass


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: _stop.set())
    interval = max(10, int(settings.quote_sweep_interval_sec))
    log.info("quote-hold sweep worker started, every %ss", interval)
    next_run = 0.0
    next_scores = 0.0
    while not _stop.is_set():
        _beat()
        deliver_once()
        if time.monotonic() >= next_scores:
            rate_sellers_once()
            next_scores = time.monotonic() + 300
        if time.monotonic() >= next_run:
            remind_licenses()
            n = sweep_once()
            if n:
                log.info("released %s quote hold(s)", n)
            n = expire_once()
            if n:
                log.info("expired %s unpaid order(s)", n)
            next_run = time.monotonic() + interval
        _stop.wait(15)
    log.info("sweep worker stopped")


def healthy(max_age: int = 90) -> bool:
    try:
        return time.time() - int(HEARTBEAT.read_text().strip()) <= max_age
    except (OSError, ValueError):
        return False


if __name__ == "__main__":
    main()
