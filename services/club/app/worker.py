"""Background order synchronizer. No order/checkout path waits for the club service."""
from __future__ import annotations
import json
import logging
import os
import time
from datetime import datetime, timezone
import httpx
from sqlalchemy import text
from app.config import settings
from app.db import SessionLocal
from app.points import core, engine as points_engine, affiliate_engine, missions_engine
from app.points.models import ClubCursor
from app.points.models import SubscriptionPerkUsage

log = logging.getLogger("club.worker")
HEARTBEAT = "/tmp/club-heartbeat"


def _headers() -> dict[str, str]:
    return {"X-Internal-Token": settings.internal_api_token} if settings.internal_api_token else {}


def run_once(client: httpx.Client | None = None) -> int:
    own_client = client is None
    client = client or httpx.Client(timeout=5.0)
    try:
        with SessionLocal() as db:
            if db.bind.dialect.name == "postgresql":
                if db.execute(text("SELECT pg_try_advisory_xact_lock(730041)")).scalar() is not True:
                    db.rollback()
                    return 0
            setting = core.get_settings(db)
            if not setting.enabled:
                db.commit()
                return 0
            processed = 0
            cursor = db.get(ClubCursor, "orders")
            after = cursor.value if cursor else ""
            caught_up = False
            for _page in range(5):
                response = client.get(f"{settings.orders_service_url.rstrip('/')}/internal/club/order-feed",
                                      params={"after": after, "limit": 200}, headers=_headers())
                response.raise_for_status()
                payload = response.json()
                for order in payload.get("orders", []):
                    for vo in order.get("vendor_orders", []):
                        processed += int(points_engine.process_order(db, order, vo, setting))
                        processed += int(affiliate_engine.process_order(db, order, vo, setting))
                    processed += missions_engine.track_order(db, order, setting)
                if cursor is None:
                    cursor = ClubCursor(key="orders", value="")
                    db.add(cursor)
                cursor.value = payload.get("next") or after
                after = cursor.value
                db.commit()
                if not payload.get("more"):
                    caught_up = True
                    break
            if not caught_up:
                # Do not finalize or expire while an older order-feed page may still hold a return/cancel.
                return processed
            points_engine.finalize_due(db, setting)
            affiliate_engine.finalize_due(db, setting)
            missions_engine.finalize_due(db)
            core.expire_due(db)
            db.query(SubscriptionPerkUsage).filter(SubscriptionPerkUsage.status == "reserved",
                SubscriptionPerkUsage.reserved_until <= datetime.now(timezone.utc)).update(
                    {"status": "released"}, synchronize_session=False)
            setting.worker_last_run_at = datetime.now(timezone.utc)
            db.commit()
            return processed
    except Exception:
        log.exception("club worker iteration failed")
        raise
    finally:
        if own_client:
            client.close()


def serve() -> None:
    interval = max(5, int(settings.worker_interval_sec))
    while True:
        try:
            run_once()
            with open(HEARTBEAT, "w", encoding="ascii") as stream:
                stream.write(str(int(time.time())))
        except Exception:
            log.exception("club worker will retry")
        time.sleep(interval)


if __name__ == "__main__":
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
    serve()
