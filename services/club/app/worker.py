"""Background order synchronizer. No order/checkout path waits for the club service."""
from __future__ import annotations
import json
import logging
import os
import time
from datetime import datetime, timedelta, timezone
import httpx
from sqlalchemy import func, text
from app.config import settings
from app.db import SessionLocal, engine as db_engine
from app import subscriptions
from app import vendor_program
from app import referral_engine
from app import notify_client
from app.jalali import TEHRAN, to_jalali
from app.points import core, engine as points_engine, affiliate_engine, missions_engine
from app.points.models import (ClubBatch, ClubCursor, ClubOrderSync, VendorCampaign, VendorCampaignEnrollment,
    VendorRebate, VendorStatus, VendorTier)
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


def sync_catalog_mission_events(client: httpx.Client, db) -> int:
    """Consume catalog's transactional outbox with a cursor committed alongside mission events."""
    catalog_url = (settings.catalog_service_url or "").strip().rstrip("/")
    if not catalog_url:
        return 0
    cursor = db.get(ClubCursor, "catalog_missions")
    try:
        after_id = max(0, int(cursor.value or 0)) if cursor else 0
    except (TypeError, ValueError):
        after_id = 0
    processed = 0
    try:
        for _page in range(5):
            response = client.get(f"{catalog_url}/internal/club/mission-events",
                params={"after_id": after_id, "limit": 200}, headers=_headers())
            response.raise_for_status()
            payload = response.json()
            events = payload.get("events") or []
            for row in events:
                event = row.get("payload") or {}
                if event.get("verified_buyer") is True:
                    processed += missions_engine.track_external(db, user_id=int(event["user_id"]),
                        event_type=str(event["event_type"]), ref_id=str(event["ref_id"]),
                        product_id=int(event["product_id"]) if event.get("product_id") is not None else None,
                        verified_buyer=True)
                after_id = max(after_id, int(row["id"]))
            if cursor is None:
                cursor = ClubCursor(key="catalog_missions", value="0")
                db.add(cursor)
            cursor.value = str(after_id)
            db.commit()
            if not payload.get("more") or not events:
                break
        return processed
    except Exception:
        db.rollback()
        log.exception("catalog mission outbox sync failed; the cursor will retry next worker iteration")
        return 0


def sync_vendor_tiers(client: httpx.Client, db, enabled: bool) -> int:
    catalog_url = (settings.catalog_service_url or "").strip().rstrip("/")
    statuses = []
    status_snapshot_valid = not enabled
    if enabled:
        try:
            response = client.get(f"{settings.orders_service_url.rstrip('/')}/internal/club/vendor-metrics", headers=_headers())
            response.raise_for_status()
            metrics = response.json().get("vendors", [])
            statuses = vendor_program.evaluate_vendor_tiers(db, metrics)
            status_snapshot_valid = True
        except Exception:
            log.exception("vendor tier evaluation failed; it will retry on the next worker iteration")
    if catalog_url and status_snapshot_valid:
        try:
            result = client.post(f"{catalog_url}/internal/club/vendor-tier-status", headers=_headers(), json={"vendors": statuses})
            result.raise_for_status()
        except Exception:
            log.exception("vendor badge sync failed; it will retry on the next worker iteration")
    if catalog_url:
        try:
            member_status = vendor_program.member_price_vendors(db)
            synced = client.post(f"{catalog_url}/internal/club/vendor-member-prices", headers=_headers(), json=member_status)
            synced.raise_for_status()
        except Exception:
            log.exception("vendor member-price sync failed; it will retry on the next worker iteration")
        try:
            featured = vendor_program.internal_featured_slots(db)
            synced = client.put(f"{catalog_url}/internal/promotions", headers=_headers(), json={"placements": featured})
            synced.raise_for_status()
        except Exception:
            log.exception("featured slot sync failed; it will retry on the next worker iteration")
    return len(statuses)


def _previous_jalali_period(now: datetime | None = None) -> str:
    local = (now or datetime.now(timezone.utc)).astimezone(TEHRAN)
    year, month, _ = to_jalali(local.year, local.month, local.day)
    if month == 1:
        year, month = year - 1, 12
    else:
        month -= 1
    return f"{year:04d}-{month:02d}"


def _jalali_date(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    local = value.astimezone(TEHRAN)
    year, month, day = to_jalali(local.year, local.month, local.day)
    return f"{year:04d}/{month:02d}/{day:02d}"


def post_vendor_rebates(client: httpx.Client, db, enabled: bool) -> int:
    if not enabled:
        return 0
    payments_url = (settings.payments_service_url or "").strip().rstrip("/")
    if not payments_url:
        return 0
    period = _previous_jalali_period()
    vendors = db.query(ClubOrderSync.vendor_id, ClubOrderSync.channel,
        func.sum(ClubOrderSync.commission_base_toman)).filter(
        ClubOrderSync.vendor_id.is_not(None), ClubOrderSync.commission_period == period,
        ClubOrderSync.commission_base_toman > 0).group_by(
            ClubOrderSync.vendor_id, ClubOrderSync.channel).all()
    posted = 0
    for vendor_id, channel, total in vendors:
        vendor_id = int(vendor_id or 0)
        if vendor_id <= 1:
            continue
        channel = "wholesale" if channel == "wholesale" else "retail"
        ref_key = f"club:rebate:{vendor_id}:{period.replace('-', '')}:{channel}"
        row = db.query(VendorRebate).filter_by(ledger_ref_key=ref_key).with_for_update().first()
        if row is None:
            status = db.get(VendorStatus, vendor_id)
            tier = db.get(VendorTier, status.tier_id) if status and status.tier_id else None
            pct = max(0, min(100, int(tier.commission_rebate_pct or 0))) if tier and tier.active else 0
            amount = max(0, int(total or 0)) * pct // 100
            row = VendorRebate(vendor_id=vendor_id, period_key=period, source="tier",
                commission_base_toman=max(0, int(total or 0)), pct=pct, amount_toman=amount,
                ledger_ref_key=ref_key, status="computed")
            db.add(row); db.flush()
        if row.status == "posted" or int(row.amount_toman or 0) <= 0:
            continue
        try:
            response = client.post(f"{payments_url}/internal/ledger/club-entries", headers=_headers(), timeout=10.0,
                json={"ref_key": row.ledger_ref_key, "vendor_id": row.vendor_id, "kind": "club_rebate",
                      "amount_toman": row.amount_toman, "direction": "credit", "channel": channel,
                      "note_fa": f"بازپرداخت کمیسیون باشگاه {period}"})
            response.raise_for_status()
            row.status, row.posted_at = "posted", datetime.now(timezone.utc)
            db.commit()
            posted += 1
        except Exception:
            row.status = "failed"
            db.commit()
            log.exception("vendor commission rebate post failed; it will retry on the next worker iteration")
    return posted


def post_vendor_campaign_rebates(client: httpx.Client, db, enabled: bool) -> int:
    """Settle seller-funded new-vendor campaign rebates after the return window."""
    if not enabled:
        return 0
    payments_url = (settings.payments_service_url or "").strip().rstrip("/")
    if not payments_url:
        return 0
    now = datetime.now(timezone.utc)
    config = core.get_settings(db)
    settle_after = timedelta(days=max(0, int(config.return_window_days or 0)),
                             seconds=max(0, int(settings.order_feed_lag_sec or 0)))
    campaigns = db.query(VendorCampaign).filter(VendorCampaign.kind == "new_vendor_rebate").all()
    posted = 0
    for campaign in campaigns:
        try:
            params = json.loads(campaign.params_json or "{}")
            days = max(0, int(params.get("days") or 0))
            pct = min(100, max(0, int(params.get("pct") or 0)))
            cap = max(0, int(params.get("cap_toman") or 0))
        except (TypeError, ValueError):
            log.error("invalid vendor campaign values; campaign %s skipped", campaign.id)
            continue
        if days <= 0 or pct <= 0 or cap <= 0:
            continue
        enrollments = db.query(VendorCampaignEnrollment).filter(
            VendorCampaignEnrollment.campaign_id == campaign.id,
            VendorCampaignEnrollment.status == "active").all()
        for enrollment in enrollments:
            start = enrollment.created_at
            if start.tzinfo is None:
                start = start.replace(tzinfo=timezone.utc)
            campaign_start = campaign.starts_at
            if campaign_start is not None:
                if campaign_start.tzinfo is None:
                    campaign_start = campaign_start.replace(tzinfo=timezone.utc)
                start = max(start, campaign_start)
            campaign_end = campaign.ends_at
            if campaign_end is not None:
                if campaign_end.tzinfo is None:
                    campaign_end = campaign_end.replace(tzinfo=timezone.utc)
                if start >= campaign_end:
                    continue
            end = start + timedelta(days=days)
            if now < end + settle_after:
                continue
            totals = db.query(ClubOrderSync.channel, func.sum(ClubOrderSync.commission_base_toman)).filter(
                ClubOrderSync.vendor_id == enrollment.vendor_id,
                ClubOrderSync.delivered_at >= start, ClubOrderSync.delivered_at < end,
                ClubOrderSync.commission_base_toman > 0).group_by(ClubOrderSync.channel).all()
            channel_bases = {("wholesale" if channel == "wholesale" else "retail"): max(0, int(raw or 0))
                             for channel, raw in totals}
            total_base = sum(channel_bases.values())
            total_amount = min(cap, total_base * pct // 100)
            if total_base <= 0 or total_amount <= 0:
                continue
            allocated = 0
            channels = sorted(channel_bases)
            for index, channel in enumerate(channels):
                total = channel_bases[channel]
                amount = (total_amount - allocated if index == len(channels) - 1
                          else total_amount * total // total_base)
                allocated += amount
                ref_key = f"club:campaign:{campaign.id}:{enrollment.vendor_id}:{channel}"
                row = db.query(VendorRebate).filter_by(ledger_ref_key=ref_key).with_for_update().first()
                if row is None:
                    row = VendorRebate(vendor_id=enrollment.vendor_id,
                        period_key=f"campaign-{campaign.id}", source="campaign",
                        commission_base_toman=total, pct=pct, amount_toman=amount,
                        ledger_ref_key=ref_key, status="computed")
                    db.add(row)
                    db.flush()
                elif row.status != "posted":
                    row.commission_base_toman = total
                    row.pct = pct
                    row.amount_toman = amount
                    row.status = "computed"
                if row.status == "posted" or amount <= 0:
                    continue
                try:
                    response = client.post(f"{payments_url}/internal/ledger/club-entries", headers=_headers(), timeout=10.0,
                        json={"ref_key": row.ledger_ref_key, "vendor_id": row.vendor_id, "kind": "club_rebate",
                              "amount_toman": row.amount_toman, "direction": "credit", "channel": channel,
                              "note_fa": f"بازپرداخت کمپین فروشنده {campaign.id}"})
                    response.raise_for_status()
                    row.status, row.posted_at = "posted", now
                    db.commit()
                    posted += 1
                except Exception:
                    row.status = "failed"
                    db.commit()
                    log.exception("vendor campaign rebate post failed; it will retry on the next worker iteration")
    return posted


def post_affiliate_vendor_fees(client: httpx.Client, db, enabled: bool) -> int:
    """Record seller-funded affiliate bonuses after the commission passed the return window."""
    payments_url = (settings.payments_service_url or "").strip().rstrip("/")
    if not enabled or not payments_url:
        return 0
    from app.points.models import AffiliateCommission

    rows = (db.query(AffiliateCommission).filter(
        AffiliateCommission.status.in_(("approved", "paid", "payout_requested")),
        AffiliateCommission.vendor_fee_status.in_(("pending", "failed", "reversal_pending", "reversal_failed")),
    ).order_by(AffiliateCommission.id).limit(500).all())
    posted_count = 0
    for row in rows:
        try:
            reversing = row.vendor_fee_status in {"reversal_pending", "reversal_failed"}
            posted_amount = max(0, int(row.vendor_fee_posted_toman or 0))
            reversed_total = max(0, int(row.vendor_fee_reversed_toman or 0))
            if reversing:
                amount = max(0, posted_amount - reversed_total - int(row.vendor_fee_target_toman or 0))
                if amount <= 0:
                    remaining = posted_amount - reversed_total
                    target = int(row.vendor_fee_target_toman or 0)
                    row.vendor_fee_status = "posted" if remaining == target and target > 0 else ("reversed" if remaining == 0 else "reversal_pending")
                    db.commit()
                    continue
                ref_key = f"club:affiliate:{row.id}:return:{posted_amount - (reversed_total + amount)}"
                direction = "credit"
            else:
                amount = max(0, int(row.vendor_fee_target_toman or 0) - posted_amount)
                if amount <= 0:
                    row.vendor_fee_status = "posted" if posted_amount else "none"
                    db.commit()
                    continue
                ref_key = f"club:affiliate:{row.id}"
                direction = "debit"
            response = client.post(f"{payments_url}/internal/ledger/club-entries", headers=_headers(), timeout=10.0,
                json={"ref_key": ref_key, "vendor_id": row.vendor_id,
                      "kind": "affiliate_vendor_fee", "amount_toman": amount,
                      "direction": direction, "channel": row.channel,
                      "note_fa": "هزینهٔ همکاری فروش برای سفارش ارجاع‌شده"})
            response.raise_for_status()
            if reversing:
                row.vendor_fee_reversed_toman = reversed_total + amount
                remaining = posted_amount - int(row.vendor_fee_reversed_toman or 0)
                target = int(row.vendor_fee_target_toman or 0)
                row.vendor_fee_status = "posted" if remaining == target and target > 0 else ("reversed" if remaining == 0 else "reversal_pending")
            else:
                row.vendor_fee_posted_toman = posted_amount + amount
                row.vendor_fee_status = "posted"
            db.commit()
            posted_count += 1
        except Exception:
            row.vendor_fee_status = "reversal_failed" if row.vendor_fee_status in {"reversal_pending", "reversal_failed"} else "failed"
            db.commit()
            log.exception("affiliate vendor fee post failed; it will retry on the next worker iteration")
    return posted_count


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
            sync_vendor_tiers(client, db, bool(setting.vendor_program_enabled))
            post_vendor_rebates(client, db, bool(setting.vendor_program_enabled))
            post_vendor_campaign_rebates(client, db, bool(setting.vendor_program_enabled))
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
                    processed += int(referral_engine.process_order(db, order, setting))
                    processed += missions_engine.track_order(db, order, setting)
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
            processed += sync_catalog_mission_events(client, db)
            point_notifications: list[dict] = []
            reward_notifications: list[dict] = []
            finalize_at = datetime.now(timezone.utc)
            due_batches = db.query(ClubBatch).filter(
                ClubBatch.status == "pending", ClubBatch.finalize_at <= finalize_at,
            ).order_by(ClubBatch.finalize_at, ClubBatch.id).limit(500).all()
            due_ids = [int(batch.id) for batch in due_batches]
            points_engine.finalize_due(db, setting)
            for batch in db.query(ClubBatch).filter(
                ClubBatch.id.in_(due_ids), ClubBatch.status == "available",
            ).all() if due_ids else []:
                point_notifications.append({
                    "event": "club_points_final",
                    "user_id": int(batch.user_id),
                    "user_realm": batch.user_realm,
                    "data": {"points": int(batch.points_total), "balance": core.balance(
                        db, int(batch.user_id), finalize_at, batch.user_realm)},
                    "idempotency_key": f"club:points-final:{int(batch.id)}",
                })
            processed += referral_engine.finalize_due(db, client, setting, notifications=reward_notifications)
            affiliate_engine.finalize_due(db, setting)
            missions_engine.finalize_due(db)
            affiliate_engine.evaluate_monthly_levels(db, setting)
            post_affiliate_vendor_fees(client, db, bool(setting.affiliate_enabled))
            points_engine.recalculate_retail_tiers(db, setting)
            expiry_notifications: list[dict] = []
            if setting.expiry_notice_enabled and int(setting.expiry_notice_days or 0) > 0:
                expiry_at = finalize_at + timedelta(days=int(setting.expiry_notice_days))
                expiring = db.query(ClubBatch).filter(
                    ClubBatch.status == "available", ClubBatch.points_left > 0,
                    ClubBatch.expires_at.is_not(None), ClubBatch.expires_at > finalize_at,
                    ClubBatch.expires_at <= expiry_at,
                ).order_by(ClubBatch.expires_at, ClubBatch.id).limit(500).all()
                expiry_notifications = [{
                    "event": "club_points_expiring",
                    "user_id": int(batch.user_id),
                    "user_realm": batch.user_realm,
                    "data": {"points": int(batch.points_left), "expires_at": _jalali_date(batch.expires_at)},
                    "idempotency_key": f"club:points-expiring:{int(batch.id)}",
                } for batch in expiring]
            core.expire_due(db)
            db.query(SubscriptionPerkUsage).filter(SubscriptionPerkUsage.status == "reserved",
                SubscriptionPerkUsage.reserved_until <= datetime.now(timezone.utc)).update(
                    {"status": "released"}, synchronize_session=False)
            setting.worker_last_run_at = datetime.now(timezone.utc)
            db.commit()
            for notice in point_notifications + expiry_notifications + reward_notifications:
                notify_client.send(notice["event"], user_id=notice["user_id"], data=notice["data"],
                                   idempotency_key=notice["idempotency_key"],
                                   user_realm=notice.get("user_realm", "customer"))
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
