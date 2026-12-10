"""Idempotent mission qualification, Jalali periods and delayed progress finalization."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.jalali import TEHRAN, to_jalali
from app.points import core
from app.points.models import ClubBatch, ClubLedger, ClubSettings, Mission, MissionEvent, MissionProgress


def _period(kind: str, at: datetime) -> str:
    jy, jm, _ = to_jalali(*at.astimezone(TEHRAN).timetuple()[:3])
    if kind == "first_order":
        return "lifetime"
    if kind == "verified_review":
        return f"{jy:04d}"
    if kind == "orders_in_month":
        return f"{jy:04d}-{jm:02d}"
    return "campaign"


def _params(row: Mission) -> dict:
    try:
        return json.loads(row.params_json or "{}")
    except (ValueError, TypeError):
        return {}


def _target(row: Mission) -> int:
    params = _params(row)
    raw = params.get("target_count", params.get("count"))
    if raw is None and row.type != "orders_in_month":
        return 1
    try:
        return max(0, int(raw or 0))
    except (TypeError, ValueError):
        return 0


def _event(db: Session, row: Mission, user_id: int, ref_type: str, ref_id: str,
           event_at: datetime, finalize_at: datetime, product_id: int | None = None) -> bool:
    found = db.query(MissionEvent.id).filter_by(mission_id=row.id, ref_type=ref_type, ref_id=ref_id).first()
    if found:
        return False
    db.add(MissionEvent(mission_id=row.id, user_id=user_id, period_key=_period(row.type, event_at),
        ref_type=ref_type, ref_id=ref_id, product_id=product_id, event_at=event_at, finalize_at=finalize_at))
    # The worker can encounter the same feed row more than once in one batch.
    db.flush()
    return True


def _final_returns(order: dict) -> list[dict]:
    return [ret for ret in order.get("returns") or []
        if (ret.get("status") or "") in {"refunded", "replaced"}
        or (ret.get("refund_status") or "") == "refunded"]


def _returned_item_ids(order: dict, returns: list[dict]) -> set[int]:
    ids = {int(item.get("order_item_id") or 0)
        for ret in returns for item in ret.get("items") or [] if int(item.get("order_item_id") or 0) > 0}
    for ret in returns:
        if ret.get("items"):
            continue
        returned_vendor_order = int(ret.get("vendor_order_id") or 0)
        ids.update(int(item.get("id") or 0) for vendor_order in order.get("vendor_orders") or []
            if int(vendor_order.get("id") or 0) == returned_vendor_order
            for item in vendor_order.get("items") or [] if int(item.get("id") or 0) > 0)
    return ids


def _reverse_event(db: Session, event: MissionEvent, now: datetime) -> bool:
    """Reverse one event once and keep any earned points in the wallet ledger consistent."""
    if event.status not in {"pending", "qualified"}:
        return False
    was_qualified = event.status == "qualified"
    event.status = "reversed"
    event.processed_at = now
    if not was_qualified:
        return True

    progress = db.query(MissionProgress).filter_by(mission_id=event.mission_id,
        user_id=event.user_id, period_key=event.period_key).with_for_update().first()
    if progress is None:
        return True
    progress.count = max(0, int(progress.count or 0) - 1)
    mission = db.get(Mission, event.mission_id)
    target = _target(mission) if mission else 0
    if progress.count < target:
        if progress.claimed_at is None:
            progress.completed_at = None
            progress.claimable_until = None
        else:
            claim = db.query(ClubLedger).filter_by(kind="mission_claim",
                ref_type=f"mission:{event.mission_id}", ref_id=progress.id).first()
            batch = db.get(ClubBatch, claim.batch_id) if claim and claim.batch_id else None
            if claim and batch:
                core.reverse_batch(db, event.user_id, batch, int(claim.points or 0), kind="mission_reversal",
                    ref_type=f"mission_return:{event.mission_id}", ref_id=progress.id,
                    note="Mission progress reversed after a completed return", now=now)
    return True


def _reverse_returned_events(db: Session, order: dict, now: datetime) -> int:
    final_returns = _final_returns(order)
    if not final_returns:
        return 0
    order_id = int(order.get("order_id") or 0)
    returned_item_ids = _returned_item_ids(order, final_returns)
    events = db.query(MissionEvent).filter(MissionEvent.status.in_(("pending", "qualified"))).filter(
        ((MissionEvent.ref_type == "order") & (MissionEvent.ref_id == str(order_id)))
        | ((MissionEvent.ref_type == "order_item") & MissionEvent.ref_id.like(f"{order_id}:%"))).all()
    affected = 0
    for event in events:
        if event.ref_type == "order":
            affected += int(_reverse_event(db, event, now))
            continue
        if not returned_item_ids:
            continue
        try:
            source_order, source_item = event.ref_id.split(":", 1)
            if int(source_order) == order_id and int(source_item) in returned_item_ids:
                affected += int(_reverse_event(db, event, now))
        except (TypeError, ValueError):
            continue
    return affected


def track_order(db: Session, order: dict, cfg: ClubSettings, now: datetime | None = None) -> int:
    """Store delivered orders and product buys once; reverse completed returns."""
    now = now or datetime.now(timezone.utc)
    vendor_orders = order.get("vendor_orders") or []
    if not vendor_orders:
        return 0

    reversed_count = _reverse_returned_events(db, order, now)
    if any((vo.get("status") or "") not in {"delivered", "completed"} for vo in vendor_orders):
        pending = db.query(MissionEvent).filter(MissionEvent.ref_type == "order",
            MissionEvent.ref_id == str(order.get("order_id")), MissionEvent.status == "pending").all()
        for event in pending:
            _reverse_event(db, event, now)
        return reversed_count

    delivered = [datetime.fromisoformat((vo.get("delivered_at") or now.isoformat()).replace("Z", "+00:00"))
                 for vo in vendor_orders]
    delivered_at = max(d if d.tzinfo else d.replace(tzinfo=timezone.utc) for d in delivered)
    due = delivered_at + timedelta(days=max(0, int(cfg.return_window_days or 0)))
    rows = db.query(Mission).filter(Mission.is_active.is_(True),
        (Mission.starts_at.is_(None) | (Mission.starts_at <= now)),
        (Mission.ends_at.is_(None) | (Mission.ends_at >= now)),
        Mission.type.in_(("first_order", "orders_in_month", "buy_product"))).all()
    added = reversed_count
    final_returns = _final_returns(order)
    returned_item_ids = _returned_item_ids(order, final_returns)
    order_has_return = bool(final_returns)
    prior_orders = max(0, int(order.get("previous_paid_order_count") or 0))
    for mission in rows:
        if mission.type == "first_order":
            if prior_orders == 0 and not order_has_return:
                added += int(_event(db, mission, int(order["user_id"]), "order", str(order["order_id"]), delivered_at, due))
            continue
        if mission.type == "orders_in_month":
            if not order_has_return:
                added += int(_event(db, mission, int(order["user_id"]), "order", str(order["order_id"]), delivered_at, due))
            continue
        params = _params(mission)
        wanted = params.get("product_id")
        for vo in vendor_orders:
            for item in vo.get("items") or []:
                item_id = int(item.get("id") or 0)
                product_id = int(item.get("product_id") or 0)
                if not product_id or (wanted and int(wanted) != product_id) or item_id in returned_item_ids:
                    continue
                ref = f"{order['order_id']}:{item_id or product_id}"
                added += int(_event(db, mission, int(order["user_id"]), "order_item", ref, delivered_at, due, product_id))
    return added


def track_external(db: Session, *, user_id: int, event_type: str, ref_id: str,
                   product_id: int | None = None, verified_buyer: bool = False,
                   now: datetime | None = None) -> int:
    if event_type == "verified_review" and not verified_buyer:
        return 0
    now = now or datetime.now(timezone.utc)
    rows = db.query(Mission).filter_by(type=event_type, is_active=True).filter(
        (Mission.starts_at.is_(None) | (Mission.starts_at <= now)),
        (Mission.ends_at.is_(None) | (Mission.ends_at >= now))).all()
    added = 0
    for mission in rows:
        if event_type == "verified_review":
            wanted = _params(mission).get("product_id")
            if wanted and int(wanted) != int(product_id or 0):
                continue
        added += int(_event(db, mission, user_id, event_type, str(ref_id), now, now, product_id))
    return added


def finalize_due(db: Session, now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    events = db.query(MissionEvent).filter_by(status="pending").filter(MissionEvent.finalize_at <= now).order_by(MissionEvent.id).all()
    completed = 0
    for event in events:
        mission = db.get(Mission, event.mission_id)
        if not mission or not mission.is_active:
            event.status, event.processed_at = "ignored", now
            continue
        target = _target(mission)
        if target <= 0:
            # An unconfigured target never silently turns into a business value.
            continue
        progress = db.query(MissionProgress).filter_by(mission_id=mission.id, user_id=event.user_id,
            period_key=event.period_key).with_for_update().first()
        if progress is None:
            progress = MissionProgress(mission_id=mission.id, user_id=event.user_id,
                period_key=event.period_key, count=0)
            db.add(progress)
            db.flush()
        event.status, event.processed_at = "qualified", now
        progress.count = int(progress.count or 0) + 1
        if progress.count >= target and progress.completed_at is None:
            progress.completed_at = now
            progress.claimable_until = now + timedelta(days=max(0, int(mission.claim_days or 0)))
            completed += 1
    return completed
