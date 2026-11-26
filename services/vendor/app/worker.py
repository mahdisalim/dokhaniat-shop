"""vendor-worker: periodic jobs of the vendor ecosystem.

* resync of every approved vendor's sub-orders from orders (events are the main path; this sweep
  repairs the projection after an outage of either side);
* Phase 2a licence job (app.selling.sweep): expiry reminders, auto-block of selling when a mandatory
  licence expires, and catalog reconcile (catalog vendor status follows the selling gate).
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


def licence_sweep_once() -> dict:
    from app.db import SessionLocal
    from app.selling import sweep

    db = SessionLocal()
    try:
        return sweep(db)
    finally:
        db.close()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: _stop.set())
    interval = max(30, int(settings.resync_interval_sec))
    log.info("vendor resync worker started, every %ss", interval)
    next_run = time.monotonic() + 20
    lic_interval = max(60, int(settings.license_sweep_interval_sec))
    next_lic = time.monotonic() + 30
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
        if time.monotonic() >= next_lic:
            try:
                out = licence_sweep_once()
                if any(out.values()):
                    log.info("licence sweep: %s", out)
            except Exception:
                log.exception("licence sweep failed")
            next_lic = time.monotonic() + lic_interval
        _stop.wait(15)


def healthy(max_age: int = 90) -> bool:
    try:
        return time.time() - int(HEARTBEAT.read_text().strip()) <= max_age
    except (OSError, ValueError):
        return False


if __name__ == "__main__":
    main()
