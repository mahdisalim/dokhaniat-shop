"""Background order synchronizer. No order/checkout path waits for the club service."""
from __future__ import annotations
import json
import logging
import os
import time
from datetime import datetime, timedelta, timezone
import httpx
from sqlalchemy import text
from app.config import settings
from app.db import SessionLocal, engine as db_engine
from app import subscriptions
from app.points import core, engine as points_engine, affiliate_engine
from app.points.models import ClubCursor
from app.points.models import SubscriptionPerkUsage

log = logging.getLogger("club.worker")
HEARTBEAT = "/tmp/club-heartbeat"


def _headers() -> dict[str, str]:
    return {"X-Internal-Token": settings.internal_api_token} if settings.internal_api_token else {}


def _cursor_key(value: str | None) -> tuple[datetime, int] | None:
    if not value:
        return None
    stamp, separator, raw_id = value.partition("|")
    try:
        parsed = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc), int(raw_id or 0) if separator else 0
    except (TypeError, ValueError):
        return None


def _cursor_max(left: str | None, right: str | None) -> str:
    left_key, right_key = _cursor_key(left), _cursor_key(right)
    if left_key is None:
        return right or ""
    if right_key is None or left_key >= right_key:
        return left or ""
    return right or ""


def _rewind_cursor(value: str | None, lag_seconds: int) -> str:
    key = _cursor_key(value)
    if key is None:
        return ""
    stamp = key[0] - timedelta(seconds=max(0, int(lag_seconds)))
    return f"{stamp.isoformat()}|0"


def run_once(client: httpx.Client | None = None) -> int:
    own_client = client is None
    client = client or httpx.Client(timeout=5.0)
    lock_conn = None
    try:
        if db_engine.dialect.name == "postgresql":
            lock_conn = db_engine.connect()
            acquired = lock_conn.execute(text("SELECT pg_try_advisory_lock(730041)")).scalar() is True
            lock_conn.commit()
            if not acquired:
                lock_conn.close()
                lock_conn = None
                return 0
        with SessionLocal() as db:
            setting = core.get_settings(db)
            if not setting.enabled:
                db.commit()
                return 0
            processed = 0
            cursor = db.get(ClubCursor, "orders")
            high_water = cursor.value if cursor else ""
            after = _rewind_cursor(high_water, settings.order_feed_lag_sec)
            caught_up = False
            for _page in range(5):
                response = client.get(f"{settings.orders_service_url.rstrip('/')}/internal/club/order-feed",
                                      params={"after": after, "limit": 200}, headers=_headers())
                response.raise_for_status()
                payload = response.json()
                for order in payload.get("orders", []):
                    subscriptions.bind_reservations_from_feed(db, order)
                    for vo in order.get("vendor_orders", []):
                        processed += int(points_engine.process_order(db, order, vo, setting))
                        processed += int(affiliate_engine.process_order(db, order, vo, setting))
                        processed += int(affiliate_engine.process_order(db, order, vo, setting))
                if cursor is None:
                    cursor = ClubCursor(key="orders", value="")
                    db.add(cursor)
                page_next = payload.get("next") or after
                after = page_next
                high_water = _cursor_max(high_water, page_next)
                cursor.value = high_water
                db.commit()
                if not payload.get("more"):
                    caught_up = True
                    break
            if not caught_up:
                # Do not finalize or expire while an older order-feed page may still hold a return/cancel.
                return processed
            points_engine.finalize_due(db, setting)
            affiliate_engine.finalize_due(db, setting)
            core.expire_due(db)
            db.query(SubscriptionPerkUsage).filter(SubscriptionPerkUsage.status == "reserved",
                SubscriptionPerkUsage.reserved_until <= datetime.now(timezone.utc)).update(
                    {"status": "released"}, synchronize_session=False)
            db.commit()
            return processed
    except Exception:
        log.exception("club worker iteration failed")
        raise
    finally:
        if own_client:
            client.close()
        if lock_conn is not None:
            try:
                lock_conn.execute(text("SELECT pg_advisory_unlock(730041)"))
                lock_conn.commit()
            except Exception:
                log.exception("failed to release club worker advisory lock")
            finally:
                lock_conn.close()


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
