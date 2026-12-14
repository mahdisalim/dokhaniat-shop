"""Idempotent order-feed projection into pending/final/reversed point batches."""
from __future__ import annotations
from datetime import datetime, timedelta, timezone
from sqlalchemy import or_
from sqlalchemy.orm import Session
from app.points import core
from app.points.models import ClubAccount, ClubBatch, ClubLedger, ClubOrderSync, ClubSettings, ClubTier
from app.jalali import TEHRAN, to_jalali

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
    exists = db.query(ClubLedger.id).filter_by(user_realm="customer", kind=kind,
                                                ref_type=ref_type, ref_id=ref_id).first()
    if exists:
        return None
    row = ClubLedger(user_realm="customer", user_id=user_id, kind=kind, channel=channel, points=points,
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
    sync.channel = channel
    sync.vendor_id = int(vendor_order.get("vendor_id") or 0) or None
    delivered_at = _dt(vendor_order.get("delivered_at"))
    sync.delivered_at = delivered_at
    sync.commission_period = ""
    sync.commission_base_toman = 0
    if delivered_at and str(vendor_order.get("status") or "").lower() in DELIVERED \
            and str(vendor_order.get("cancel_fault") or "").lower() not in {"vendor", "platform", "system"}:
        commission_by_item = {int(item.get("id") or 0): item for item in (vendor_order.get("items") or [])}
        returned_qty: dict[int, int] = {}
        for ret in order.get("returns") or []:
            if int(ret.get("vendor_order_id") or 0) != vo_id or ret.get("status") not in RETURN_POINTS:
                continue
            for line in ret.get("items") or []:
                item_id = int(line.get("order_item_id") or 0)
                returned_qty[item_id] = returned_qty.get(item_id, 0) + max(0, int(line.get("qty") or 0))
        commission_base = 0
        for item_id, item in commission_by_item.items():
            qty = max(0, int(item.get("qty") or 0))
            commission = max(0, int(item.get("commission_toman") or 0))
            returned = min(qty, returned_qty.get(item_id, 0))
            commission_base += max(0, commission - (commission * returned // qty if qty else 0))
        sync.commission_base_toman = commission_base
        jy, jm, _ = to_jalali(*delivered_at.astimezone(TEHRAN).timetuple()[:3])
        sync.commission_period = f"{jy:04d}-{jm:02d}"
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
            core.reverse_batch(db, user_id, batch, delta, kind="reverse",
                ref_type=f"self-dealing:{touched}", ref_id=vo_id, note="خرید خودفروشی")
            sync.reversed_points = int(sync.reversed_points or 0) + delta
        sync.skipped_reason = "self_dealing"
        sync.cashback_points_planned = 0
        sync.cashback_period = ""
        sync.eligible_base_toman = 0
        sync.points_planned = 0
        if hasattr(sync, "eligible_at"):
            sync.eligible_at = None
        sync.touched_at = touched
        return True
    wholesale_spend = eligible_base(order, vendor_order)
    base = wholesale_spend
    quote_earning = settings.b2b_quote_earn if channel == "wholesale" else settings.earn_on_quote_orders
    if order.get("quote_id") and not quote_earning:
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
    snapshot = order.get("club_snapshot") or {}
    if isinstance(snapshot, str):
        try:
            import json
            snapshot = json.loads(snapshot or "{}")
        except ValueError:
            snapshot = {}
    account = db.get(ClubAccount, ("customer", user_id))
    tier = db.get(ClubTier, account.tier_id) if account and account.tier_id else None
    if settings.enabled and settings.tiers_enabled and int(settings.tier_window_days or 0) > 0:
        tier_multiplier = min(1000, max(0, int(tier.earn_multiplier_percent or 0))) if tier and tier.active else 100
        points = points * tier_multiplier // 100
    points = points * min(1000, max(100, int(snapshot.get("point_multiplier_percent") or 100))) // 100
    status = str(vendor_order.get("status") or order.get("status") or "").lower()
    cancel_fault = str(vendor_order.get("cancel_fault") or "").lower()
    if status not in DELIVERED or cancel_fault in {"vendor", "platform", "system"}:
        points = 0
    cashback_points = 0
    cashback_period = ""
    cashback_percent = min(100, max(0, int(snapshot.get("cashback_percent") or 0))) if channel != "wholesale" else 0
    if points > 0 and cashback_percent > 0 and settings.earn_every_toman and settings.earn_points:
        cashback_period_dt = delivered_at or core.now_utc()
        jy, jm, _ = to_jalali(*cashback_period_dt.astimezone(TEHRAN).timetuple()[:3])
        cashback_period = f"{jy:04d}-{jm:02d}"
        cashback_toman = max(0, base * cashback_percent // 100)
        cap_order = max(0, int(snapshot.get("cashback_cap_per_order") or 0))
        cap_month = max(0, int(snapshot.get("cashback_cap_per_month") or 0))
        cap_value = cap_order or None
        if cap_month:
            from sqlalchemy import func
            used = int(db.query(func.coalesce(func.sum(ClubOrderSync.cashback_points_planned), 0)).filter(
                ClubOrderSync.user_id == user_id, ClubOrderSync.cashback_period == cashback_period,
                ClubOrderSync.vendor_order_id != vo_id).scalar() or 0)
            remaining = max(0, cap_month - used)
            cap_value = min(cap_value, remaining) if cap_value is not None else remaining
        cashback_points = 0 if cap_value == 0 else core.points_for(
            cashback_toman, settings.earn_every_toman, settings.earn_points, cap_value)
        points += cashback_points
    wholesale_eligible = (channel == "wholesale" and status in DELIVERED and
                          cancel_fault not in {"vendor", "platform", "system"} and
                          delivered_at is not None and wholesale_spend > 0)
    retail_eligible = (channel == "retail" and status in DELIVERED and
                       cancel_fault not in {"vendor", "platform", "system"} and
                       delivered_at is not None and base > 0)
    sync.eligible_base_toman = (wholesale_spend if wholesale_eligible else 0) if channel == "wholesale" else base
    if hasattr(sync, "eligible_at"):
        sync.eligible_at = delivered_at if retail_eligible or wholesale_eligible else None
    sync.points_planned = points
    sync.cashback_points_planned = cashback_points
    sync.cashback_period = cashback_period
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
                core.reverse_batch(db, user_id, batch, delta, kind="reverse",
                    ref_type=f"return:{touched}", ref_id=vo_id, note="برگشت کالا")
                sync.reversed_points = int(sync.reversed_points or 0) + delta
                if points <= 0:
                    batch.status = "reversed"
    elif batch is not None:
        if batch.status == "pending":
            _write_ledger(db, user_id=user_id, kind="reverse", channel=channel, points=-int(batch.points_total),
                          ref_type=f"cancel:{touched}", ref_id=vo_id, note="لغو پیش از قطعی شدن امتیاز")
            batch.status, batch.points_left = "reversed", 0
            sync.reversed_points = int(batch.points_total)
        elif batch.status == "available":
            delta = max(0, int(batch.points_total) - int(sync.reversed_points or 0))
            core.reverse_batch(db, user_id, batch, delta, kind="reverse",
                ref_type=f"cancel:{touched}", ref_id=vo_id, note="لغو سفارش پس از قطعی شدن امتیاز")
            sync.reversed_points = int(sync.reversed_points or 0) + delta
    return True


def finalize_due(db: Session, settings: ClubSettings, now: datetime | None = None, limit: int = 500) -> int:
    now = now or core.now_utc()
    rows = db.query(ClubBatch).filter(ClubBatch.status == "pending", ClubBatch.finalize_at <= now).order_by(
        ClubBatch.finalize_at, ClubBatch.id).limit(limit).all()
    for batch in rows:
        if batch.points_total <= 0:
            batch.status = "reversed"
            continue
        core.credit(db, batch.user_id, batch.points_total, "earn_final", "vendor_order",
                    int(batch.vendor_order_id), batch.channel, settings.expiry_days,
                    batch=batch, note="امتیاز قطعی سفارش", actor="worker", now=now)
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
    for account in db.query(ClubAccount).filter(ClubAccount.user_realm == "customer").all():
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
