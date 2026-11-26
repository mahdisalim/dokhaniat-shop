"""vendor-worker: periodic resync of every approved vendor's sub-orders from orders.

Events are the main path; this sweep repairs the projection after an outage of either side.
"""
from __future__ import annotations

import logging
import signal
import threading
import time
from pathlib import Path

from app.config import settings

log = logging.getLogger("vendor.worker")
HEARTBEAT = Path("/tmp/vendor-worker-heartbeat")
_stop = threading.Event()


def sweep_once() -> int:
    from app.db import SessionLocal
    from app.main import resync_vendor
    from app.models import VendorProfile

    db = SessionLocal()
    total = 0
    try:
        for p in db.query(VendorProfile).filter(VendorProfile.status == "approved", VendorProfile.catalog_vendor_id.isnot(None)).all():
            try:
                total += resync_vendor(db, p)
            except Exception:
                db.rollback()
                log.warning("resync failed for vendor profile %s", p.id)
        return total
    finally:
        db.close()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: _stop.set())
    interval = max(30, int(settings.resync_interval_sec))
    log.info("vendor resync worker started, every %ss", interval)
    next_run = time.monotonic() + 20
    while not _stop.is_set():
        try:
            HEARTBEAT.write_text(str(int(time.time())))
        except OSError:
            pass
        if time.monotonic() >= next_run:
            try:
                n = sweep_once()
                if n:
                    log.info("resynced %s sub-order(s)", n)
            except Exception:
                log.exception("resync sweep failed")
            next_run = time.monotonic() + interval
        _stop.wait(15)


def healthy(max_age: int = 90) -> bool:
    try:
        return time.time() - int(HEARTBEAT.read_text().strip()) <= max_age
    except (OSError, ValueError):
        return False


if __name__ == "__main__":
    main()
