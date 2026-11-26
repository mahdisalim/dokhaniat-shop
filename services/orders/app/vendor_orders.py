"""Phase 1: vendor sub-order lifecycle + transactional outbox to the vendor ecosystem.

Lifecycle (docs/architecture.md §11.4):
    new → accepted → preparing → shipped | ready_for_pickup → delivered
    new → rejected; new/accepted/preparing → cancelled
The vendor service never touches this DB: it receives ``suborder.upsert`` snapshots (webhook,
at-least-once, deduped by event_id) and calls ``POST /internal/vendor-orders/{id}/status``.
"""
from __future__ import annotations

import json
import logging
import threading
import uuid
from datetime import datetime, timedelta, timezone

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, joinedload

from app.config import settings
from app.db import get_db
from app.internal_auth import internal_headers
from app.models import EventOutbox, Order, OrderItem, OrderStatusHistory, VendorOrder, VendorOrderHistory

log = logging.getLogger("orders.vendor_orders")

STATUS_FA = {
    "pending": "جدید",
    "new": "جدید",
    "accepted": "پذیرفته شد",
    "preparing": "در حال آماده‌سازی",
    "shipped": "ارسال شد",
    "ready_for_pickup": "آماده تحویل حضوری",
    "delivered": "تحویل شد",
    "rejected": "رد شد",
    "cancelled": "لغو شد",
}
TRANSITIONS = {
    "new": {"accepted", "rejected", "cancelled"},
    "accepted": {"preparing", "shipped", "ready_for_pickup", "cancelled"},
    "preparing": {"shipped", "ready_for_pickup", "cancelled"},
    "shipped": {"delivered"},
    "ready_for_pickup": {"delivered"},
    "delivered": set(),
    "rejected": set(),
    "cancelled": set(),
}
TERMINAL = {"delivered", "rejected", "cancelled"}


def _norm(status: str | None) -> str:
    s = (status or "new").strip()
    return "new" if s == "pending" else s


def snapshot(vo: VendorOrder) -> dict:
    order = vo.order
    items = [
        {
            "product_id": i.product_id, "offer_id": i.offer_id, "sku": i.sku, "name_fa": i.name_fa,
            "qty": int(i.qty or 0), "unit_price_toman": int(i.unit_price_toman or 0),
        }
        for i in (vo.items or [])
    ]
    return {
        "id": vo.id,
        "order_id": vo.order_id,
        "vendor_id": vo.vendor_id,
        "vendor_name_fa": vo.vendor_name_fa or "",
        "status": _norm(vo.status),
        "status_fa": STATUS_FA.get(_norm(vo.status), vo.status),
        "payment_status": "paid" if (order and order.paid_at) else "unpaid",
        "order_status": order.status if order else "",
        "fulfillment_mode": vo.fulfillment_mode,
        "subtotal_toman": int(vo.subtotal_toman or 0),
        "shipping_toman": int(vo.shipping_toman or 0),
        "tracking_code": vo.tracking_code,
        "status_note": vo.status_note or "",
        "ship_to": {
            "address": (order.shipping_address if order else "") or "",
            "method": (order.shipping_method if order else "") or "",
        },
        "items": items,
        "created_at": vo.created_at.isoformat() if vo.created_at else None,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "version": int(vo.version or 0),
    }


def emit(db: Session, vo: VendorOrder) -> None:
    """Queue a ``suborder.upsert`` snapshot in the caller's transaction (platform vendor skipped)."""
    if int(vo.vendor_id) == int(settings.platform_vendor_id):
        return
    db.flush()
    db.refresh(vo)
    vo.version = int(vo.version or 0) + 1
    db.add(EventOutbox(
        event_id=str(uuid.uuid4()), event_type="suborder.upsert", aggregate_id=vo.id,
        payload_json=json.dumps(snapshot(vo), ensure_ascii=False), status="pending", attempts=0,
        last_error="", next_attempt_at=datetime.now(timezone.utc),
    ))


def emit_for_order(db: Session, order_id: int) -> None:
    for vo in db.query(VendorOrder).filter(VendorOrder.order_id == order_id).all():
        emit(db, vo)


# ---- delivery ---------------------------------------------------------------------------------
def _aware(dt):
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def deliver_pending(db: Session, limit: int = 50) -> int:
    """POST pending events to VENDOR_EVENTS_URL. Returns the number delivered."""
    url = (settings.vendor_events_url or "").strip()
    if not url:
        return 0
    now = datetime.now(timezone.utc)
    rows = (
        db.query(EventOutbox).filter(EventOutbox.status == "pending")
        .order_by(EventOutbox.id).limit(limit).all()
    )
    sent = 0
    with httpx.Client(timeout=5.0, headers=internal_headers()) as client:
        for ev in rows:
            if ev.next_attempt_at and _aware(ev.next_attempt_at) > now:
                continue
            body = {
                "event_id": ev.event_id, "type": ev.event_type,
                "occurred_at": _aware(ev.created_at).isoformat() if ev.created_at else now.isoformat(),
                "data": json.loads(ev.payload_json or "{}"),
            }
            try:
                r = client.post(url, json=body)
                ok = r.status_code in (200, 201, 202, 204)
                err = "" if ok else f"http {r.status_code}"
            except httpx.HTTPError as exc:
                ok, err = False, type(exc).__name__
            ev.attempts = int(ev.attempts or 0) + 1
            if ok:
                ev.status, ev.delivered_at, ev.last_error = "delivered", now, ""
                sent += 1
            else:
                ev.last_error = err[:255]
                ev.next_attempt_at = now + timedelta(seconds=min(3600, 10 * 2 ** min(ev.attempts, 8)))
    db.commit()
    return sent


def kick_delivery() -> None:
    """Best-effort immediate delivery after a commit (the worker sweep retries anyway)."""
    if not (settings.vendor_events_url or "").strip() or not settings.vendor_events_inline:
        return

    def run():
        from app.db import SessionLocal
        db = SessionLocal()
        try:
            deliver_pending(db)
        except Exception:
            log.exception("outbox delivery failed")
        finally:
            db.close()

    threading.Thread(target=run, daemon=True).start()


# ---- lifecycle --------------------------------------------------------------------------------
class VendorStatusIn(BaseModel):
    vendor_id: int
    status: str
    tracking_code: str | None = Field(default=None, max_length=64)
    note: str = Field(default="", max_length=500)
    actor: str = Field(default="", max_length=128)


def change_status(db: Session, vo: VendorOrder, body: VendorStatusIn) -> VendorOrder:
    cur = _norm(vo.status)
    target = (body.status or "").strip()
    tracking = (body.tracking_code or "").strip() or None
    if target == cur and tracking and cur in {"shipped", "accepted", "preparing"}:
        vo.tracking_code = tracking  # tracking code edit only
    else:
        if target not in TRANSITIONS.get(cur, set()):
            raise HTTPException(409, detail={"code": "bad_transition", "message_fa": f"تغییر وضعیت از «{STATUS_FA.get(cur, cur)}» به «{STATUS_FA.get(target, target)}» مجاز نیست"})
        order = vo.order
        if target == "accepted" and not (order and order.paid_at):
            raise HTTPException(409, detail={"code": "not_paid", "message_fa": "سفارش هنوز پرداخت نشده است"})
        if target == "ready_for_pickup" and vo.fulfillment_mode != "in_person_pickup":
            raise HTTPException(409, detail={"code": "not_pickup", "message_fa": "این زیرسفارش تحویل حضوری نیست"})
        if target == "shipped" and vo.fulfillment_mode == "in_person_pickup":
            raise HTTPException(409, detail={"code": "pickup_only", "message_fa": "زیرسفارش تحویل حضوری ارسال نمی‌شود"})
        if target == "shipped" and vo.fulfillment_mode == "vendor_shipping" and not (tracking or vo.tracking_code):
            raise HTTPException(422, detail={"code": "tracking_required", "message_fa": "کد رهگیری مرسوله را وارد کنید"})
        if order is not None and order.paid_at:
            # stock was reserved at payment; the sub-order now moves its own lines
            from app.inventory_client import sync_suborder_inventory
            sync_suborder_inventory(vo, target, cur)
        if tracking:
            vo.tracking_code = tracking
        vo.status = target
        if target == "delivered":
            vo.responsibility_transferred_at = datetime.now(timezone.utc)
        if body.note:
            vo.status_note = body.note
        db.add(VendorOrderHistory(vendor_order_id=vo.id, from_status=cur, to_status=target, note=body.note or "", actor=body.actor or ""))
        db.add(OrderStatusHistory(
            order_id=vo.order_id, from_status="", to_status=order.status if order else "",
            note=f"زیرسفارش {vo.vendor_name_fa or vo.vendor_id}: {STATUS_FA.get(target, target)}",
            actor_name=body.actor or "فروشنده",
        ))
    emit(db, vo)
    return vo


def _load(db: Session, vo_id: int) -> VendorOrder:
    vo = (
        db.query(VendorOrder).options(joinedload(VendorOrder.order), joinedload(VendorOrder.items))
        .filter(VendorOrder.id == vo_id).first()
    )
    if not vo:
        raise HTTPException(404, "زیرسفارش پیدا نشد")
    return vo


def _list(db: Session, vendor_id: int | None, status: str | None, limit: int) -> list[dict]:
    q = db.query(VendorOrder).options(joinedload(VendorOrder.order), joinedload(VendorOrder.items))
    if vendor_id:
        q = q.filter(VendorOrder.vendor_id == vendor_id)
    if status:
        q = q.filter(VendorOrder.status == status)
    return [snapshot(vo) for vo in q.order_by(VendorOrder.id.desc()).limit(limit).all()]


internal_router = APIRouter()


@internal_router.get("/internal/vendor-orders")
def internal_list(vendor_id: int = Query(...), status: str | None = None, limit: int = Query(200, le=500), db: Session = Depends(get_db)):
    return _list(db, vendor_id, status, limit)


@internal_router.get("/internal/vendor-orders/{vo_id}")
def internal_get(vo_id: int, vendor_id: int = Query(...), db: Session = Depends(get_db)):
    vo = _load(db, vo_id)
    if vo.vendor_id != vendor_id:
        raise HTTPException(404, "زیرسفارش پیدا نشد")
    return snapshot(vo)


@internal_router.post("/internal/vendor-orders/{vo_id}/status")
def internal_status(vo_id: int, body: VendorStatusIn, db: Session = Depends(get_db)):
    vo = _load(db, vo_id)
    if vo.vendor_id != body.vendor_id:
        raise HTTPException(404, "زیرسفارش پیدا نشد")
    change_status(db, vo, body)
    db.commit()
    kick_delivery()
    return snapshot(_load(db, vo_id))


@internal_router.post("/internal/events/redeliver")
def internal_redeliver(db: Session = Depends(get_db)):
    return {"delivered": deliver_pending(db, limit=200)}


def admin_router(require_admin) -> APIRouter:
    r = APIRouter()

    @r.get("/admin/vendor-orders")
    def admin_list(vendor_id: int | None = None, status: str | None = None, limit: int = Query(200, le=500),
                   db: Session = Depends(get_db), _=Depends(require_admin)):
        return _list(db, vendor_id, status, limit)

    @r.get("/admin/vendor-orders/{vo_id}/history")
    def admin_history(vo_id: int, db: Session = Depends(get_db), _=Depends(require_admin)):
        rows = db.query(VendorOrderHistory).filter(VendorOrderHistory.vendor_order_id == vo_id).order_by(VendorOrderHistory.id).all()
        return [{"from_status": h.from_status, "to_status": h.to_status, "note": h.note, "actor": h.actor,
                 "created_at": h.created_at.isoformat() if h.created_at else None} for h in rows]

    return r
