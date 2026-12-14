"""Private order feed and idempotent discount-code hooks for the optional club service."""
from __future__ import annotations
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import and_, event, func, or_, text

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.db import get_db
from app.models import DiscountCode, Order, OrderItem, ReturnRequest, VendorOrder
from app.rating_models import VendorScore
from app.quotes import normalize_code

router = APIRouter()


def _lock_club_discount_source(db: Session, source: str, source_ref: str) -> None:
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
                   {"key": f"club-discount:{source}:{source_ref}"})


@event.listens_for(Session, "before_flush")
def _touch_club_feed(session: Session, _flush_context, _instances) -> None:
    order_ids: set[int] = set()
    changed_orders: list[Order] = []
    for obj in list(session.new) + list(session.dirty):
        if isinstance(obj, Order):
            if obj.paid_at is not None and (obj in session.new or session.is_modified(obj, include_collections=False)):
                changed_orders.append(obj)
        elif isinstance(obj, (VendorOrder, ReturnRequest)) and getattr(obj, "order_id", None):
            order_ids.add(int(obj.order_id))
    now = datetime.now(timezone.utc)
    def touch(order: Order) -> None:
        previous = order.club_touched_at
        previous = previous if previous is None or previous.tzinfo else previous.replace(tzinfo=timezone.utc)
        order.club_touched_at = previous + timedelta(microseconds=1) if previous and previous >= now else now

    for order in changed_orders:
        touch(order)
        if order.id:
            order_ids.discard(int(order.id))
    for order_id in order_ids:
        order = session.get(Order, order_id)
        if order is not None and order.paid_at is not None:
            touch(order)


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).isoformat()


def _aware(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _cursor(raw: str | None):
    if not raw:
        return None, 0
    stamp, _, order_id = raw.partition("|")
    try:
        dt = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(422, detail={"code": "invalid_cursor", "message_fa": "نشانگر صفحه نامعتبر است"})
    try:
        parsed_id = int(order_id or 0)
    except ValueError:
        raise HTTPException(422, detail={"code": "invalid_cursor", "message_fa": "نشانگر صفحه نامعتبر است"})
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc), parsed_id


def _feed_order(db: Session, order: Order) -> dict:
    item_rows = db.query(OrderItem).filter(OrderItem.order_id == order.id).order_by(OrderItem.id).all()
    all_items = {int(item.id): item for item in item_rows}
    vendor_orders = db.query(VendorOrder).filter(VendorOrder.order_id == order.id).order_by(VendorOrder.id).all()
    suborders = []
    for vo in vendor_orders:
        suborder_items = [item for item in item_rows if int(item.vendor_order_id or 0) == vo.id]
        suborders.append({
            "id": int(vo.id), "channel": vo.channel or order.channel or "retail", "vendor_id": int(vo.vendor_id),
            "status": vo.status, "cancel_fault": vo.cancel_fault, "self_dealing": bool(vo.self_dealing),
            "commission_toman": int(vo.commission_toman or 0),
            "delivered_at": _iso(vo.delivered_at or vo.responsibility_transferred_at),
            "items": [{"id": int(item.id), "product_id": int(item.product_id),
                       "category_id": int(item.category_id) if item.category_id is not None else None,
                       "unit_price_toman": int(item.unit_price_toman or 0), "qty": int(item.qty or 0),
                       "commission_toman": int(item.commission_toman or 0),
                       "list_unit_price_toman": int(item.list_unit_price_toman) if item.list_unit_price_toman is not None else None,
                       "member_price_applied": bool(item.member_price_applied)} for item in suborder_items],
        })
    returns = []
    for ret in db.query(ReturnRequest).filter(ReturnRequest.order_id == order.id).order_by(ReturnRequest.id):
        returns.append({"id": int(ret.id), "vendor_order_id": int(ret.vendor_order_id), "status": ret.status,
                        "refund_status": ret.refund_status,
                        "resolution": ret.resolution, "refund_toman": int(ret.refund_toman or 0),
                        "items": [{"order_item_id": int(line.order_item_id), "qty": int(line.qty or 0),
                                   "unit_price_toman": int(line.unit_price_toman or (all_items.get(line.order_item_id).unit_price_toman if all_items.get(line.order_item_id) else 0))}
                                  for line in ret.items]})
    prior_paid_orders = db.query(func.count(Order.id)).filter(Order.user_realm == "customer", Order.user_id == order.user_id,
        Order.paid_at.is_not(None), or_(Order.paid_at < order.paid_at,
            and_(Order.paid_at == order.paid_at, Order.id < order.id))).scalar() or 0
    return {"order_id": int(order.id), "channel": order.channel or "retail", "user_id": int(order.user_id),
            "previous_paid_order_count": int(prior_paid_orders),
            "status": order.status, "paid_at": _iso(order.paid_at), "touched_at": _iso(order.club_touched_at),
            "total_toman": int(order.total_toman or 0), "discount_toman": int(order.discount_toman or 0),
            "shipping_toman": int(order.shipping_toman or 0), "vat_toman": int(order.vat_toman or 0),
            "affiliate_code": order.affiliate_code, "quote_id": order.quote_id,
            "club_snapshot": order.club_snapshot_json or "{}",
            "vendor_orders": suborders, "returns": returns}


@router.get("/internal/club/order-feed")
def club_order_feed(after: str | None = None, limit: int = Query(100, ge=1, le=500), db: Session = Depends(get_db)):
    query = db.query(Order).filter(Order.paid_at.is_not(None), Order.club_touched_at.is_not(None))
    stamp, order_id = _cursor(after)
    if stamp is not None:
        if db.bind is not None and db.bind.dialect.name == "sqlite":
            stamp = stamp.astimezone(timezone.utc).replace(tzinfo=None)
        query = query.filter(or_(Order.club_touched_at > stamp,
                                 and_(Order.club_touched_at == stamp, Order.id > order_id)))
    rows = query.order_by(Order.club_touched_at, Order.id).limit(limit).all()
    out = [_feed_order(db, order) for order in rows]
    next_cursor = f"{out[-1]['touched_at']}|{out[-1]['order_id']}" if out else after
    return {"orders": out, "next": next_cursor, "more": len(rows) == limit}


@router.get("/internal/club/verified-buyer")
def club_verified_buyer(user_id: int = Query(..., ge=1), product_id: int = Query(..., ge=1),
                        db: Session = Depends(get_db)):
    """Return true only for a paid order with that product in a delivered vendor sub-order."""
    match = (db.query(OrderItem.id).join(Order, Order.id == OrderItem.order_id)
        .join(VendorOrder, VendorOrder.id == OrderItem.vendor_order_id)
        .filter(Order.user_realm == "customer", Order.user_id == user_id, Order.paid_at.is_not(None), OrderItem.product_id == product_id,
            VendorOrder.status.in_(("delivered", "completed"))).first())
    return {"verified_buyer": match is not None}


@router.get("/internal/club/users/{user_id}/eligibility")
def club_user_eligibility(user_id: int, db: Session = Depends(get_db)):
    """Whether a user has never had an order; used only when claiming a club referral."""
    has_prior_order = db.query(Order.id).filter(
        Order.user_realm == "customer", Order.user_id == user_id,
        or_(Order.paid_at.is_not(None), Order.status.in_(("paid", "delivered", "completed"))),
    ).first() is not None
    return {"eligible": not has_prior_order, "has_prior_order": has_prior_order}


@router.get("/internal/club/users/{user_id}/orders/{order_id}/ownership")
def club_order_ownership(user_id: int, order_id: int, db: Session = Depends(get_db)):
    """Return only a boolean so the Club service can enforce customer order privacy."""
    owned = db.query(Order.id).filter(Order.id == order_id, Order.user_realm == "customer", Order.user_id == user_id).first() is not None
    return {"owned": owned}


@router.get("/internal/club/vendor-metrics")
def club_vendor_metrics(db: Session = Depends(get_db)):
    """Rolling seller metrics for the club's monthly, configurable tier evaluator."""
    now = datetime.now(timezone.utc)
    scores = {int(row.vendor_id): row for row in db.query(VendorScore).all()}
    max_window = max((max(0, int(row.window_days or 0)) for row in scores.values()), default=0)
    cutoff = now - timedelta(days=max_window)
    delivered_rows = (db.query(VendorOrder).filter(VendorOrder.status.in_(("delivered", "completed")),
        VendorOrder.delivered_at.is_not(None), VendorOrder.delivered_at >= cutoff).all() if max_window else [])
    delivered: dict[int, list[VendorOrder]] = {}
    for row in delivered_rows:
        delivered.setdefault(int(row.vendor_id), []).append(row)
    refund_rows = (db.query(ReturnRequest.vendor_id, ReturnRequest.refund_toman, ReturnRequest.updated_at)
        .filter(ReturnRequest.status == "refunded", ReturnRequest.updated_at >= cutoff).all() if max_window else [])
    refunds: dict[int, list[tuple[int, datetime | None]]] = {}
    for vendor_id, amount, updated_at in refund_rows:
        refunds.setdefault(int(vendor_id), []).append((max(0, int(amount or 0)), updated_at))
    vendor_ids = set(scores) | set(delivered) | set(refunds)
    out = []
    for vendor_id in sorted(vendor_ids):
        score = scores.get(vendor_id)
        window_days = max(0, int(score.window_days or 0)) if score else 0
        vendor_cutoff = now - timedelta(days=window_days)
        orders = [row for row in delivered.get(vendor_id, [])
                  if row.delivered_at and _aware(row.delivered_at) >= vendor_cutoff] if window_days else []
        gross = sum(max(0, int(row.subtotal_toman or 0)) for row in orders)
        refund = sum(amount for amount, stamp in refunds.get(vendor_id, [])
                     if stamp is not None and _aware(stamp) >= vendor_cutoff) if window_days else 0
        n_due = max(0, int(score.n_due or 0)) if score else 0
        n_paid = max(0, int(score.n_paid or 0)) if score else 0
        n_delivered = max(0, int(score.n_delivered or 0)) if score else len(orders)
        n_cancel = max(0, int(score.n_cancel_vendor or 0)) if score else 0
        n_late = max(0, n_due - max(0, int(score.n_on_time or 0))) if score else 0
        n_return = max(0, int(score.n_return_vendor or 0)) if score else 0
        active_since = _aware(score.active_since) if score and score.active_since else None
        if active_since is None:
            active_since = min((_aware(row.delivered_at) for row in orders if row.delivered_at), default=None)
        out.append({
            "vendor_id": vendor_id,
            "window_days": window_days,
            "delivered": n_delivered,
            "sales_net_toman": max(0, gross - refund),
            "score": float(score.score) if score and score.score is not None else None,
            "cancel_rate_bp": n_cancel * 10000 // n_paid if n_paid else None,
            "late_rate_bp": n_late * 10000 // n_due if n_due else None,
            "return_rate_bp": n_return * 10000 // n_delivered if n_delivered else None,
            "age_days": max(0, (now - active_since).days) if active_since else 0,
        })
    return {"evaluated_at": now.isoformat(), "vendors": out}


class ClubDiscountCodeIn(BaseModel):
    code: str = Field(..., min_length=4, max_length=32)
    kind: str = "percent"
    value: int = Field(..., ge=0)
    min_order_toman: int | None = Field(None, ge=0)
    max_cap_toman: int | None = Field(None, ge=0)
    valid_until: datetime | None = None
    restrict_user_id: int | None = Field(None, ge=1)
    source: str = Field(..., pattern="^(club_reward|club_referral|club_sub)$")
    source_ref: str = Field(..., min_length=1, max_length=100)
    club_channel_scope: str = Field("all", pattern="^(all|retail|wholesale)$")
    note: str = Field("", max_length=1000)


@router.post("/internal/club/discount-codes")
def create_club_discount_code(body: ClubDiscountCodeIn, db: Session = Depends(get_db)):
    if body.kind not in ("percent", "fixed"):
        raise HTTPException(422, detail={"code": "discount_kind", "message_fa": "نوع تخفیف نامعتبر است"})
    _lock_club_discount_source(db, body.source, body.source_ref)
    old = db.query(DiscountCode).filter(DiscountCode.source == body.source,
                                       DiscountCode.source_ref == body.source_ref).first()
    if old:
        return {"id": old.id, "code": old.code, "active": bool(old.active), "created": False}
    code = normalize_code(body.code)
    if db.query(DiscountCode.id).filter(DiscountCode.code == code).first():
        raise HTTPException(409, detail={"code": "discount_code_exists", "message_fa": "این کد قبلاً ثبت شده است"})
    row = DiscountCode(code=code, kind=body.kind, value=body.value, min_order_toman=body.min_order_toman,
                       max_cap_toman=body.max_cap_toman, valid_until=body.valid_until, restrict_user_id=body.restrict_user_id,
                       source=body.source, source_ref=body.source_ref, club_channel_scope=body.club_channel_scope,
                       note=body.note, active=True)
    try:
        with db.begin_nested():
            db.add(row)
            db.flush()
    except IntegrityError:
        old = db.query(DiscountCode).filter(DiscountCode.source == body.source,
                                           DiscountCode.source_ref == body.source_ref).first()
        if old:
            return {"id": old.id, "code": old.code, "active": bool(old.active), "created": False}
        raise HTTPException(409, detail={"code": "discount_code_exists", "message_fa": "این کد قبلاً ثبت شده است"})
    db.commit()
    db.refresh(row)
    return {"id": row.id, "code": row.code, "active": bool(row.active), "created": True}


class ClubDiscountCodeCloseSource(BaseModel):
    source: str = Field(..., pattern="^(club_reward|club_referral|club_sub)$")
    source_ref: str = Field(..., min_length=1, max_length=100)


@router.post("/internal/club/discount-codes/close-by-source")
def close_club_discount_code_by_source(body: ClubDiscountCodeCloseSource, db: Session = Depends(get_db)):
    _lock_club_discount_source(db, body.source, body.source_ref)
    row = db.query(DiscountCode).filter(
        DiscountCode.source == body.source,
        DiscountCode.source_ref == body.source_ref,
    ).first()
    if row is None:
        return {"found": False, "active": False, "safe_to_refund": True}
    row.active = False
    db.commit()
    return {"found": True, "active": False, "safe_to_refund": True}


def _set_code_active(code_id: int, active: bool, db: Session) -> dict:
    row = db.query(DiscountCode).filter(DiscountCode.id == code_id, DiscountCode.source.in_(
        ("club_reward", "club_referral", "club_sub"))).first()
    if row is None:
        raise HTTPException(404, detail={"code": "club_code_not_found", "message_fa": "کد باشگاه پیدا نشد"})
    row.active = active
    db.commit()
    return {"id": row.id, "code": row.code, "active": bool(row.active)}


@router.post("/internal/club/discount-codes/{code_id}/close")
def close_club_discount_code(code_id: int, db: Session = Depends(get_db)):
    return _set_code_active(code_id, False, db)


@router.post("/internal/club/discount-codes/{code_id}/reopen")
def reopen_club_discount_code(code_id: int, db: Session = Depends(get_db)):
    return _set_code_active(code_id, True, db)
