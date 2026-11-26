"""Delivery worker: polls the outbox, sends due messages, retries with backoff.

Writes a heartbeat to /tmp/notif-heartbeat for the container healthcheck.
"""
from __future__ import annotations

import logging
import signal
import time

from app import outbox
from app.config import settings
from app.db import SessionLocal

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("marketplace.notifications.worker")
_stop = False


def _sig(*_):
    global _stop
    _stop = True


def beat() -> None:
    try:
        with open("/tmp/notif-heartbeat", "w") as f:
            f.write(str(int(time.time())))
    except OSError:
        pass


def run_once() -> int:
    done = 0
    db = SessionLocal()
    try:
        for mid in outbox.due_ids(db):
            if outbox.process_one(db, mid) is not None:
                done += 1
    finally:
        db.close()
    return done


def main() -> None:
    signal.signal(signal.SIGTERM, _sig)
    signal.signal(signal.SIGINT, _sig)
    log.info("notifications worker started (poll %.1fs)", settings.worker_poll_sec)
    last_purge = 0.0
    while not _stop:
        beat()
        try:
            n = run_once()
            if time.time() - last_purge > 3600:
                db = SessionLocal()
                try:
                    outbox.purge_old(db)
                finally:
                    db.close()
                last_purge = time.time()
        except Exception:
            log.exception("worker loop error")
            n = 0
        if not n:
            time.sleep(settings.worker_poll_sec)


if __name__ == "__main__":
    main()
