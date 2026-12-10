"""Idempotent order-feed projection into pending/final/reversed point batches."""
from __future__ import annotations
from datetime import datetime, timedelta, timezone
from sqlalchemy import or_
from sqlalchemy.orm import Session
from app.points import core
from app.points.models import ClubAccount, ClubBatch, ClubLedger, ClubOrderSync, ClubSettings, ClubTier

DELIVERED = {"delivered", "completed"}
RETURN_POINTS = {"approved", "return_in_transit", "received", "refund_pending", "refunded"}


def _dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return result if result.tzinfo else result.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def eligible_base(order: dict, vendor_order: dict) -> int:
    items = vendor_order.get("items") or []
    gross = sum(max(0, int(item.get("unit_price_toman") or 0)) * max(0, int(item.get("qty") or 0)) for item in items)
    order_gross = sum(max(0, int(item.get("unit_price_toman") or 0)) * max(0, int(item.get("qty") or 0))
                      for vo in (order.get("vendor_orders") or []) for item in (vo.get("items") or []))
    discount = max(0, int(order.get("discount_toman") or 0))
    allocated_discount = (discount * gross // order_gross) if order_gross else 0
    returned = 0
    item_prices = {int(i["id"]): int(i.get("unit_price_toman") or 0) for i in items if i.get("id") is not None}
    for ret in order.get("returns") or []:
        if ret.get("status") not in RETURN_POINTS or int(ret.get("vendor_order_id") or 0) != int(vendor_order.get("id") or 0):
            continue
        for line in ret.get("items") or []:
            item_id = int(line.get("order_item_id") or 0)
            returned += max(0, int(line.get("qty") or 0)) * item_prices.get(item_id, int(line.get("unit_price_toman") or 0))
    return max(0, gross - allocated_discount - returned)


def _write_ledger(db: Session, *, user_id: int, kind: str, channel: str, points: int, ref_type: str,
                  ref_id: int, note: str = "") -> ClubLedger | None:
    # Each source version has its own ref_type; replaying the same cursor is a no-op.
    exists = db.query(ClubLedger.id).filter_by(kind=kind, ref_type=ref_type, ref_id=ref_id).first()
    if exists:
        return None
    row = ClubLedger(user_id=user_id, kind=kind, channel=channel, points=points,
                     ref_type=ref_type, ref_id=ref_id, note=note, actor="worker")
    db.add(row)
    return row


def process_order(db: Session, order: dict, vendor_order: dict, settings: ClubSettings) -> bool:
    vo_id = int(vendor_order["id"])
    user_id = int(order["user_id"])
    channel = vendor_order.get("channel") or order.get("channel") or "retail"
    touched = str(order.get("touched_at") or "")
    sync = db.get(ClubOrderSync, vo_id)
    if sync and sync.touched_at == touched:
        return False
    if sync is None:
        sync = ClubOrderSync(vendor_order_id=vo_id, order_id=int(order["order_id"]), user_id=user_id)
        db.add(sync)
        db.flush()
    if hasattr(sync, "channel"):
        sync.channel = channel
    if vendor_order.get("self_dealing"):
        batch = db.query(ClubBatch).filter_by(vendor_order_id=vo_id).first()
        if batch and batch.status == "pending":
            batch.status, batch.points_left = "reversed", 0
            sync.reversed_points = int(batch.points_total)
            _write_ledger(db, user_id=user_id, kind="reverse", channel=channel,
                          points=-int(batch.points_total), ref_type=f"self-dealing:{touched}",
                          ref_id=vo_id, note="خرید خودفروشی")
        elif batch and batch.status == "available":
            delta = max(0, int(batch.points_total) - int(sync.reversed_points or 0))
            deducted = min(delta, int(batch.points_left or 0))
            batch.points_left, batch.status = 0, "reversed"
            batch.shortfall_points = int(batch.shortfall_points or 0) + delta - deducted
            sync.reversed_points = int(sync.reversed_points or 0) + delta
            account = core.ensure_account(db, user_id)
            account.balance_cache = max(0, int(account.balance_cache or 0) - deducted)
            _write_ledger(db, user_id=user_id, kind="reverse", channel=channel, points=-delta,
                          ref_type=f"self-dealing:{touched}", ref_id=vo_id, note="خرید خودفروشی")
        sync.skipped_reason = "self_dealing"
        sync.eligible_base_toman = 0
        sync.points_planned = 0
        if hasattr(sync, "eligible_at"):
            sync.eligible_at = None
        sync.touched_at = touched
        return True
    base = eligible_base(order, vendor_order)
    if order.get("quote_id") and not settings.earn_on_quote_orders:
        base = 0
    if channel == "wholesale":
        if not settings.b2b_points_enabled:
            points = 0
        else:
            points = core.points_for(base, settings.b2b_toman_per_point, settings.earn_points,
                                    settings.b2b_points_cap_per_order)
    else:
        points = core.points_for(base, settings.earn_every_toman, settings.earn_points,
                                 settings.points_cap_per_order)
        if settings.enabled and settings.tiers_enabled and int(settings.tier_window_days or 0) > 0:
            account = db.get(ClubAccount, user_id)
            tier = db.get(ClubTier, account.tier_id) if account and account.tier_id else None
            multiplier = min(1000, max(0, int(tier.earn_multiplier_percent or 0))) if tier and tier.active else 100
            points = points * multiplier // 100
    delivered_at = _dt(vendor_order.get("delivered_at"))
    status = vendor_order.get("status") or order.get("status")
    cancel_fault = vendor_order.get("cancel_fault")
    if hasattr(sync, "eligible_at"):
        sync.eligible_at = (delivered_at if channel == "retail" and delivered_at and status in DELIVERED
                            and cancel_fault not in {"vendor", "platform", "system"} and base > 0 else None)
    if status not in DELIVERED or cancel_fault in {"vendor", "platform", "system"}:
        points = 0
    sync.eligible_base_toman = base
    sync.points_planned = points
    sync.touched_at = touched
    sync.skipped_reason = "" if points else ("self_dealing" if vendor_order.get("self_dealing") else "ineligible")
    batch = db.query(ClubBatch).filter_by(vendor_order_id=vo_id).first()
    now = core.now_utc()
    if points > 0 and delivered_at:
        finalize_at = delivered_at + timedelta(days=max(0, int(settings.return_window_days or 0)))
        if batch is None:
            batch = ClubBatch(user_id=user_id, points_total=points, points_left=0, status="pending", channel=channel,
                              vendor_order_id=vo_id, earned_at=now, finalize_at=finalize_at)
            db.add(batch)
            db.flush()
            pending = _write_ledger(db, user_id=user_id, kind="earn_pending", channel=channel, points=points,
                                    ref_type="vendor_order", ref_id=vo_id, note="امتیاز در انتظار پایان مهلت مرجوعی")
            db.flush()
            batch.source_ledger_id = pending.id if pending else None
        elif batch.status == "pending":
            if points != int(batch.points_total):
                diff = points - int(batch.points_total)
                _write_ledger(db, user_id=user_id, kind="adjust", channel=channel, points=diff,
                              ref_type=f"pending:{touched}", ref_id=vo_id, note="اصلاح امتیاز سفارش")
                batch.points_total = points
            batch.finalize_at = finalize_at
        elif batch.status == "available" and points < int(batch.points_total):
            target_reversed = int(batch.points_total) - points
            delta = max(0, target_reversed - int(sync.reversed_points or 0))
            if delta:
                deducted = min(delta, int(batch.points_left))
                batch.points_left -= deducted
                account = core.ensure_account(db, user_id)
                account.balance_cache = max(0, int(account.balance_cache or 0) - deducted)
                sync.reversed_points = int(sync.reversed_points or 0) + delta
                batch.shortfall_points = int(batch.shortfall_points or 0) + delta - deducted
                if points <= 0:
                    batch.status = "reversed"
                _write_ledger(db, user_id=user_id, kind="reverse", channel=channel, points=-delta,
                              ref_type=f"return:{touched}", ref_id=vo_id, note="برگشت کالا")
    elif batch is not None:
        if batch.status == "pending":
            _write_ledger(db, user_id=user_id, kind="reverse", channel=channel, points=-int(batch.points_total),
                          ref_type=f"cancel:{touched}", ref_id=vo_id, note="لغو پیش از قطعی شدن امتیاز")
            batch.status, batch.points_left = "reversed", 0
            sync.reversed_points = int(batch.points_total)
        elif batch.status == "available":
            delta = max(0, int(batch.points_total) - int(sync.reversed_points or 0))
            deducted = int(batch.points_left)
            batch.points_left, batch.status = 0, "reversed"
            batch.shortfall_points = int(batch.shortfall_points or 0) + delta - deducted
            sync.reversed_points = int(sync.reversed_points or 0) + delta
            account = core.ensure_account(db, user_id)
            account.balance_cache = max(0, int(account.balance_cache or 0) - deducted)
            _write_ledger(db, user_id=user_id, kind="reverse", channel=channel, points=-delta,
                          ref_type=f"cancel:{touched}", ref_id=vo_id, note="لغو سفارش پس از قطعی شدن امتیاز")
    return True


def finalize_due(db: Session, settings: ClubSettings, now: datetime | None = None, limit: int = 500) -> int:
    now = now or core.now_utc()
    rows = db.query(ClubBatch).filter(ClubBatch.status == "pending", ClubBatch.finalize_at <= now).order_by(
        ClubBatch.finalize_at, ClubBatch.id).limit(limit).all()
    for batch in rows:
        if batch.points_total <= 0:
            batch.status = "reversed"
            continue
        batch.status = "available"
        batch.points_left = batch.points_total
        batch.expires_at = core.expiry_at(now, settings.expiry_days)
        batch_user = core.ensure_account(db, batch.user_id)
        batch_user.balance_cache = max(0, int(batch_user.balance_cache or 0) + batch.points_total)
        _write_ledger(db, user_id=batch.user_id, kind="earn_final", channel=batch.channel,
                      points=batch.points_total, ref_type="vendor_order", ref_id=batch.vendor_order_id,
                      note="امتیاز قطعی سفارش")
        sync = db.get(ClubOrderSync, batch.vendor_order_id)
        if sync:
            sync.finalized_at = now
    db.flush()
    return len(rows)


def recalculate_retail_tiers(db: Session, settings: ClubSettings, now: datetime | None = None) -> int:
    """Refresh retail tiers daily from finalized, non-self-dealing orders in the configured window."""
    now = now or core.now_utc()
    window_days = max(0, int(settings.tier_window_days or 0))
    if not settings.enabled or not settings.tiers_enabled or window_days <= 0:
        return 0
    last = settings.tier_recalc_at
    if last and last.tzinfo is None:
        last = last.replace(tzinfo=timezone.utc)
    if last and now - last < timedelta(days=1):
        return 0

    cutoff = now - timedelta(days=window_days)
    spend_by_user: dict[int, int] = {}
    query = db.query(ClubOrderSync, ClubBatch).join(
        ClubBatch, ClubBatch.vendor_order_id == ClubOrderSync.vendor_order_id
    ).filter(
        ClubBatch.status == "available",
        ClubBatch.channel == "retail",
        ClubOrderSync.eligible_base_toman > 0,
        ClubOrderSync.skipped_reason != "self_dealing",
    )
    eligible_at = getattr(ClubOrderSync, "eligible_at", None)
    if eligible_at is not None:
        query = query.filter(or_(
            eligible_at.is_(None),
            (eligible_at >= cutoff) & (eligible_at <= now),
        ))
        for sync, batch in query.all():
            delivered_at = sync.eligible_at
            if delivered_at is not None and delivered_at.tzinfo is None:
                delivered_at = delivered_at.replace(tzinfo=timezone.utc)
            if delivered_at is None:
                # Rows created before eligible_at was populated use the finalized batch's
                # delivery date approximation, matching the pre-migration path below.
                finalize_at = batch.finalize_at
                if finalize_at is not None and finalize_at.tzinfo is None:
                    finalize_at = finalize_at.replace(tzinfo=timezone.utc)
                if finalize_at is None:
                    continue
                delivered_at = finalize_at - timedelta(days=max(0, int(settings.return_window_days or 0)))
            if cutoff <= delivered_at <= now:
                spend_by_user[int(sync.user_id)] = spend_by_user.get(int(sync.user_id), 0) + int(sync.eligible_base_toman)
    else:
        # Before the wholesale schema migration, the finalized batch's due time is the
        # delivery time plus the then-configured return window.
        for sync, batch in query.all():
            finalize_at = batch.finalize_at
            # SQLite drops timezone metadata for DateTime(timezone=True) columns.
            # Treat those stored UTC timestamps as UTC before comparing to `now`.
            if finalize_at is not None and finalize_at.tzinfo is None:
                finalize_at = finalize_at.replace(tzinfo=timezone.utc)
            if finalize_at is None:
                continue
            delivered_at = finalize_at - timedelta(days=max(0, int(settings.return_window_days or 0)))
            if cutoff <= delivered_at <= now:
                spend_by_user[int(sync.user_id)] = spend_by_user.get(int(sync.user_id), 0) + int(sync.eligible_base_toman)

    tiers = db.query(ClubTier).filter(ClubTier.active.is_(True)).order_by(
        ClubTier.min_spend_toman, ClubTier.sort_order, ClubTier.id
    ).all()
    updated = 0
    for account in db.query(ClubAccount).all():
        spend = spend_by_user.get(int(account.user_id), 0)
        qualifying = [tier for tier in tiers if int(tier.min_spend_toman or 0) <= spend]
        selected = max(qualifying, key=lambda row: (int(row.min_spend_toman or 0), -int(row.sort_order or 0), -int(row.id))) if qualifying else None
        selected_id = selected.id if selected else None
        if account.tier_id != selected_id:
            account.tier_id = selected_id
            updated += 1
    settings.tier_recalc_at = now
    db.flush()
    return updated
