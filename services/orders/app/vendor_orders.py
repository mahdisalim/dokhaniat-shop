"""Phase 1: vendor sub-order lifecycle + transactional outbox to the vendor ecosystem.

Lifecycle (docs/architecture.md §11.4):
    new → accepted → preparing → shipped | ready_for_pickup → delivered
    new → rejected; new/accepted/preparing → cancelled
The vendor service never touches this DB: it receives ``suborder.upsert`` snapshots (webhook,
at-least-once, deduped by event_id) and calls ``POST /internal/vendor-orders/{id}/status``.
"""
from __future__ import annotations

from typing import Literal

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
from app import notif_client

log = logging.getLogger("orders.vendor_orders")

from app import fulfilment as F  # noqa: E402

STATUS_FA = F.STATUS_FA
TERMINAL = F.TERMINAL


def _norm(status: str | None) -> str:
    s = (status or "new").strip()
    return "new" if s == "pending" else s


def snapshot(vo: VendorOrder) -> dict:
    order = vo.order
    items = [
        {
            "product_id": i.product_id, "offer_id": i.offer_id, "sku": i.sku, "name_fa": i.name_fa,
            "qty": int(i.qty or 0), "unit_price_toman": int(i.unit_price_toman or 0),
            "pack_unit": i.pack_unit, "units_per_pack": i.units_per_pack,
            "commission_rate_bp": int(getattr(i, "commission_rate_bp", 0) or 0),
            "commission_toman": int(getattr(i, "commission_toman", 0) or 0),
        }
        for i in (vo.items or [])
    ]
    return {
        "id": vo.id,
        "order_id": vo.order_id,
        "vendor_id": vo.vendor_id,
        "channel": vo.channel,
        "vendor_name_fa": vo.vendor_name_fa or "",
        "status": _norm(vo.status),
        "status_fa": STATUS_FA.get(_norm(vo.status), vo.status),
        "payment_status": "paid" if (order and order.paid_at) else "unpaid",
        "order_status": order.status if order else "",
        "fulfillment_mode": vo.fulfillment_mode,
        "fulfillment_mode_fa": F.MODE_FA.get(vo.fulfillment_mode, vo.fulfillment_mode),
        "subtotal_toman": int(vo.subtotal_toman or 0),
        "shipping_toman": int(vo.shipping_toman or 0),
        "commission_toman": int(vo.commission_toman or 0),
        "service_fee_toman": int(getattr(vo, "service_fee_toman", 0) or 0),
        "tracking_code": vo.tracking_code,
        "status_note": vo.status_note or "",
        **fulfilment_view(vo),
        "ship_to": {
            "address": (order.shipping_address if order else "") or "",
            "method": (order.shipping_method if order else "") or "",
            "name": (getattr(order, "ship_name", None) if order else None) or "",
            "phone": (getattr(order, "ship_phone", None) if order else None) or "",
            "province": (getattr(order, "ship_province", None) if order else None) or "",
            "city": (getattr(order, "ship_city", None) if order else None) or "",
            "line1": (getattr(order, "ship_line1", None) if order else None) or "",
            "postal_code": (getattr(order, "ship_postal_code", None) if order else None) or "",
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


def _iso(dt):
    return _aware(dt).isoformat() if dt else None


def _json(raw: str | None) -> dict:
    try:
        d = json.loads(raw or "{}")
    except ValueError:
        return {}
    return d if isinstance(d, dict) else {}


def fulfilment_view(vo: VendorOrder) -> dict:
    """Phase 2b fields shared by the vendor snapshot, the customer order page and the admin hub."""
    from app.models import CollectionItem, Shipment
    from sqlalchemy.orm import object_session
    db = object_session(vo)
    shipment = None
    if vo.shipment_id and db is not None:
        sh = db.get(Shipment, vo.shipment_id)
        if sh is not None:
            shipment = {"id": sh.id, "status": sh.status, "carrier": sh.carrier, "carrier_fa": F.carrier_label(sh.carrier),
                        "tracking_code": sh.tracking_code, "tracking_url": F.tracking_url(sh.carrier, sh.tracking_code),
                        "shipped_at": _iso(sh.shipped_at), "delivered_at": _iso(sh.delivered_at)}
    collection = None
    if vo.fulfillment_mode == "platform_fulfilment" and db is not None:
        ci = (db.query(CollectionItem).filter(CollectionItem.vendor_order_id == vo.id)
              .order_by(CollectionItem.id.desc()).first())
        if ci is not None:
            from app.models import Collection
            c = db.get(Collection, ci.collection_id)
            if c is not None:
                collection = {"id": c.id, "status": c.status, "scheduled_for": _iso(c.scheduled_for), "courier": c.courier,
                              "result": ci.result, "note": ci.note}
    mode = vo.fulfillment_mode
    timeline = F.TIMELINE.get(mode, F.TIMELINE["vendor_direct"])
    return {
        "delivery": _json(vo.delivery_json),
        "eta_days_min": vo.eta_days_min, "eta_days_max": vo.eta_days_max,
        "shipping_method": ({"id": vo.shipping_method_id, "name_fa": vo.shipping_method_name_fa}
                            if getattr(vo, "shipping_method_id", "") else None),
        "sla": F.sla_of(vo),
        "handover_due_at": _iso(vo.handover_due_at),
        "accepted_at": _iso(vo.accepted_at), "collected_at": _iso(vo.collected_at), "at_hub_at": _iso(vo.at_hub_at),
        "delivered_at": _iso(vo.delivered_at or vo.responsibility_transferred_at),
        "liability_leg": vo.liability_leg or "",
        "carrier": vo.carrier or "", "carrier_fa": F.carrier_label(vo.carrier or ""),
        "tracking_url": F.tracking_url(vo.carrier or "", vo.tracking_code or ""),
        "handover": _json(vo.handover_json),
        "shipment": shipment,
        "collection": collection,
        "timeline": [{"status": t, "label_fa": F.STATUS_FA.get(t, t)} for t in timeline],
        "platform_mode": mode in F.PLATFORM_MODES,
    }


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
                "sequence": ev.id,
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
class HandoverIn(BaseModel):
    """In-person pickup handover: the customer checked the item; visible defects are recorded here."""
    checked: bool = False
    visible_defect_note: str = Field(default="", max_length=1000)


class VendorStatusIn(BaseModel):
    vendor_id: int
    status: str
    tracking_code: str | None = Field(default=None, max_length=64)
    carrier: str | None = Field(default=None, max_length=64)
    note: str = Field(default="", max_length=500)
    actor: str = Field(default="", max_length=128)
    handover: HandoverIn | None = None
    cancel_fault: Literal["vendor", "customer", "platform", "system"] | None = None


def change_status(db: Session, vo: VendorOrder, body: VendorStatusIn, actor_kind: str = "vendor") -> VendorOrder:
    """actor_kind: vendor (vendor panel via internal API) | ops (admin hub) | shipment (parcel)."""
    cur = _norm(vo.status)
    target = (body.status or "").strip()
    tracking = (body.tracking_code or "").strip() or None
    carrier = (body.carrier or "").strip()
    mode = vo.fulfillment_mode
    tracking_changed = False
    history = None
    if target == cur and (tracking or carrier) and cur in {"shipped", "accepted", "preparing"} and mode == "vendor_direct":
        old_tracking = vo.tracking_code or ""
        if tracking and tracking != old_tracking:
            vo.tracking_code = tracking  # tracking code edit only
            tracking_changed = True
        if carrier:
            vo.carrier = carrier
    else:
        why = F.check(mode, cur, target, actor_kind, int(vo.vendor_id))
        if why:
            raise HTTPException(409, detail={"code": "bad_transition", "message_fa": why})
        order = vo.order
        if target == "accepted" and not (order and order.paid_at):
            raise HTTPException(409, detail={"code": "not_paid", "message_fa": "سفارش هنوز پرداخت نشده است"})
        if target == "shipped" and mode == "vendor_direct" and not (tracking or vo.tracking_code):
            raise HTTPException(422, detail={"code": "tracking_required", "message_fa": "کد رهگیری مرسوله را وارد کنید"})
        if target in ("hub_rejected", "handover_failed") and not (body.note or "").strip():
            raise HTTPException(422, detail={"code": "reason_required", "message_fa": "دلیل را بنویسید"})
        if target == "delivered" and mode == "in_person_pickup":
            if body.handover is None or not body.handover.checked:
                raise HTTPException(422, detail={"code": "handover_check_required",
                                                 "message_fa": "پیش از ثبت تحویل، بررسی کالا توسط مشتری را تأیید کنید"})
            vo.handover_json = json.dumps({"checked": True, "visible_defect_note": body.handover.visible_defect_note.strip(),
                                           "at": datetime.now(timezone.utc).isoformat()}, ensure_ascii=False)
        if order is not None and order.paid_at:
            # stock was reserved at payment; the sub-order now moves its own lines
            from app.inventory_client import sync_suborder_inventory
            sync_suborder_inventory(vo, target, cur)
        if tracking:
            vo.tracking_code = tracking
        if carrier:
            vo.carrier = carrier
        from app.seller_rating import record_transition
        record_transition(vo, target, actor_kind, body.cancel_fault)
        F.apply_timestamps(vo, target)
        vo.status = target
        vo.liability_leg = F.liability_after(mode, target, vo.liability_leg or "")
        if body.note:
            vo.status_note = body.note
        history = VendorOrderHistory(vendor_order_id=vo.id, from_status=cur, to_status=target, note=body.note or "",
                                     actor=body.actor or "", liability_leg=vo.liability_leg)
        db.add(history)
        db.add(OrderStatusHistory(
            order_id=vo.order_id, from_status="", to_status=order.status if order else "",
            note=f"زیرسفارش {vo.vendor_name_fa or vo.vendor_id}: {STATUS_FA.get(target, target)}",
            actor_name=body.actor or ("فروشنده" if actor_kind == "vendor" else "فروشگاه"),
        ))
    emit(db, vo)
    if history is not None and target in {"accepted", "shipped", "ready_for_pickup", "delivered", "cancelled", "rejected"}:
        db.flush()
        _notify_customer_status(db, vo, history.id, target)
    elif tracking_changed:
        _notify_customer_status(db, vo, uuid.uuid4().hex, "tracking_updated")
    return vo


def _notify_customer_status(db: Session, vo: VendorOrder, event_token: int | str, variant: str) -> None:
    order = vo.order
    if order is None or not order.user_id:
        return
    code = (vo.tracking_code or "").strip() or "-"
    data = {
        "order_id": order.id,
        "suborder_id": vo.id,
        "vendor_name": vo.vendor_name_fa or "",
        "status_fa": "کد رهگیری به‌روزرسانی شد" if variant == "tracking_updated" else STATUS_FA.get(variant, variant),
        "tracking_code": code,
        "carrier": vo.carrier or "",
        "order_url": notif_client.public_url(f"/account/orders/{order.id}"),
        "variant": variant,
    }
    key = f"suborder:{vo.id}:tracking:{event_token}" if variant == "tracking_updated" else f"suborder:{vo.id}:status:{event_token}"
    user_id = int(order.user_id)
    notif_client.after_commit(db, lambda: notif_client.send(
        "suborder_status", data=data, user_id=user_id, idempotency_key=key,
        channels=["email", "sms"],
    ))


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
                 "liability_leg": getattr(h, "liability_leg", "") or "",
                 "created_at": h.created_at.isoformat() if h.created_at else None} for h in rows]

    return r
