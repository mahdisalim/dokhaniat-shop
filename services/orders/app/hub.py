"""Phase 2b platform operations ("hub"): collections from vendors (platform_fulfilment), hub
receiving (at_hub / hub_rejected), platform-warehouse packing and one consolidated shipment per order.
Super admin only (core admin host). Vendors never set these states (app.fulfilment.check)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, joinedload

from app import fulfilment as F
from app.config import settings
from app.db import get_db
from app.models import Collection, CollectionItem, Order, Shipment, VendorOrder
from app.vendor_orders import VendorStatusIn, change_status, kick_delivery, snapshot


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt):
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _iso(dt):
    return _aware(dt).isoformat() if dt else None


def _actor(admin: dict) -> str:
    return str(admin.get("name") or admin.get("email") or "کارشناس انبار")[:128]


def _vo(db: Session, vo_id: int) -> VendorOrder:
    vo = (db.query(VendorOrder).options(joinedload(VendorOrder.order), joinedload(VendorOrder.items))
          .filter(VendorOrder.id == vo_id).first())
    if not vo:
        raise HTTPException(404, "زیرسفارش پیدا نشد")
    return vo


def _brief(vo: VendorOrder) -> dict:
    s = snapshot(vo)
    keep = ("id", "order_id", "vendor_id", "vendor_name_fa", "status", "status_fa", "fulfillment_mode", "fulfillment_mode_fa",
            "payment_status", "items", "sla", "handover_due_at", "collection", "shipment", "liability_leg", "status_note",
            "at_hub_at", "subtotal_toman")
    return {k: s.get(k) for k in keep}


def _platform_open(db: Session):
    return (db.query(VendorOrder).options(joinedload(VendorOrder.order), joinedload(VendorOrder.items))
            .filter(VendorOrder.fulfillment_mode.in_(F.PLATFORM_MODES)))


def _ready_wait(vos: list[VendorOrder]) -> tuple[bool, bool, float]:
    """(all_ready, partial_allowed, hours_waited) for the platform-mode sub-orders of one order."""
    live = [v for v in vos if F.norm_status(v.status) not in F.TERMINAL and not v.shipment_id]
    ready = [v for v in live if v.status in ("at_hub", "packed")]
    if not ready:
        return False, False, 0.0
    first = min((_aware(v.at_hub_at) or _now()) for v in ready)
    waited = (_now() - first).total_seconds() / 3600
    return len(ready) == len(live), waited >= settings.consolidation_max_wait_hours, round(waited, 1)


def board(db: Session) -> dict:
    rows = _platform_open(db).filter(VendorOrder.shipment_id.is_(None)).order_by(VendorOrder.id).limit(1000).all()
    rows = [v for v in rows if F.norm_status(v.status) not in F.TERMINAL and v.order is not None and v.order.paid_at]
    awaiting: dict[int, dict] = {}
    receiving, warehouse = [], []
    by_order: dict[int, list[VendorOrder]] = {}
    open_items = {ci.vendor_order_id for ci in db.query(CollectionItem).join(Collection)
                  .filter(Collection.status == "planned", CollectionItem.result == "")}
    breached = 0
    for v in rows:
        b = _brief(v)
        if b["sla"] and b["sla"]["breached"]:
            breached += 1
        by_order.setdefault(v.order_id, []).append(v)
        if v.fulfillment_mode == "platform_fulfilment" and v.status in ("accepted", "preparing", "awaiting_collection", "handover_failed"):
            g = awaiting.setdefault(v.vendor_id, {"vendor_id": v.vendor_id, "vendor_name_fa": v.vendor_name_fa or "", "suborders": []})
            b["in_collection"] = v.id in open_items
            g["suborders"].append(b)
        elif v.status == "collected":
            receiving.append(b)
        elif v.fulfillment_mode == "platform_warehouse" and v.status in ("new", "pending", "accepted", "preparing"):
            warehouse.append(b)
    consolidation = []
    for oid, vos in by_order.items():
        all_ready, partial_ok, waited = _ready_wait(vos)
        consolidation.append({
            "order_id": oid, "address": vos[0].order.shipping_address if vos[0].order else "",
            "suborders": [_brief(v) for v in vos], "ready": all_ready, "partial_allowed": partial_ok,
            "hours_waited": waited, "max_wait_hours": settings.consolidation_max_wait_hours,
        })
    consolidation.sort(key=lambda x: (not x["ready"], not x["partial_allowed"], x["order_id"]))
    cols = db.query(Collection).order_by(Collection.id.desc()).limit(30).all()
    ships = db.query(Shipment).order_by(Shipment.id.desc()).limit(50).all()
    return {
        "awaiting_collection": list(awaiting.values()),
        "collections": [collection_out(c) for c in cols],
        "receiving": receiving,
        "warehouse": warehouse,
        "consolidation": consolidation,
        "shipments": [shipment_out(db, s) for s in ships],
        "carriers": [{"code": c["code"], "label_fa": c.get("label_fa") or c["code"]} for c in F.carriers()],
        "counts": {"awaiting": sum(len(g["suborders"]) for g in awaiting.values()), "receiving": len(receiving),
                   "warehouse": len(warehouse), "ready_to_ship": sum(1 for c in consolidation if c["ready"]),
                   "sla_breached": breached},
    }


def collection_out(c: Collection) -> dict:
    return {"id": c.id, "vendor_id": c.vendor_id, "vendor_name_fa": c.vendor_name_fa, "status": c.status,
            "scheduled_for": _iso(c.scheduled_for), "courier": c.courier, "note": c.note,
            "picked_up_at": _iso(c.picked_up_at), "created_at": _iso(c.created_at),
            "items": [{"vendor_order_id": i.vendor_order_id, "result": i.result, "note": i.note} for i in c.items]}


SHIP_FA = {"packed": "آمادهٔ ارسال", "shipped": "ارسال شد", "delivered": "تحویل شد", "failed": "ناموفق"}


def shipment_out(db: Session, s: Shipment) -> dict:
    vos = db.query(VendorOrder).filter(VendorOrder.shipment_id == s.id).order_by(VendorOrder.id).all()
    return {"id": s.id, "order_id": s.order_id, "status": s.status, "status_fa": SHIP_FA.get(s.status, s.status),
            "carrier": s.carrier, "carrier_fa": F.carrier_label(s.carrier), "tracking_code": s.tracking_code,
            "tracking_url": F.tracking_url(s.carrier, s.tracking_code), "shipping_toman": int(s.shipping_toman or 0),
            "partial": bool(s.partial), "note": s.note, "created_at": _iso(s.created_at),
            "shipped_at": _iso(s.shipped_at), "delivered_at": _iso(s.delivered_at),
            "suborders": [{"id": v.id, "vendor_name_fa": v.vendor_name_fa, "status": v.status,
                           "status_fa": F.STATUS_FA.get(v.status, v.status)} for v in vos]}


# ---------------------------------------------------------------- API
class CollectionIn(BaseModel):
    vendor_id: int
    vendor_order_ids: list[int] | None = None
    scheduled_for: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    courier: str = Field("", max_length=128)
    note: str = Field("", max_length=500)


class FailedItem(BaseModel):
    vendor_order_id: int
    note: str = Field(..., min_length=2, max_length=500)


class PickedUpIn(BaseModel):
    failed: list[FailedItem] = Field(default_factory=list)


class ReceiveIn(BaseModel):
    result: str = Field(..., pattern=r"^(at_hub|hub_rejected)$")
    note: str = Field("", max_length=500)


class OpsStatusIn(BaseModel):
    status: str
    note: str = Field("", max_length=500)


class ShipmentIn(BaseModel):
    order_id: int
    partial: bool = False
    note: str = Field("", max_length=500)


class ShipIn(BaseModel):
    carrier: str = Field("", max_length=64)
    tracking_code: str = Field(..., min_length=3, max_length=64)


class FailIn(BaseModel):
    note: str = Field(..., min_length=2, max_length=500)


def router(require_admin) -> APIRouter:
    r = APIRouter(prefix="/admin/hub")

    @r.get("/board")
    def get_board(db: Session = Depends(get_db), _=Depends(require_admin)):
        return board(db)

    @r.post("/suborders/{vo_id}/status")
    def ops_status(vo_id: int, body: OpsStatusIn, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
        """Platform staff steps: accept / pack platform-warehouse sub-orders, mark handover failed, etc."""
        vo = _vo(db, vo_id)
        if vo.fulfillment_mode not in F.PLATFORM_MODES:
            raise HTTPException(409, detail={"code": "not_platform_mode", "message_fa": "این زیرسفارش با فروشنده ارسال می‌شود"})
        if body.status in ("shipped", "delivered"):
            raise HTTPException(409, detail={"code": "use_shipment", "message_fa": "ارسال و تحویل را از بخش مرسوله‌ها ثبت کنید"})
        change_status(db, vo, VendorStatusIn(vendor_id=vo.vendor_id, status=body.status, note=body.note, actor=_actor(admin)), actor_kind="ops")
        db.commit()
        kick_delivery()
        return _brief(_vo(db, vo_id))

    @r.post("/collections")
    def plan_collection(body: CollectionIn, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
        q = (db.query(VendorOrder).options(joinedload(VendorOrder.order))
             .filter(VendorOrder.vendor_id == body.vendor_id, VendorOrder.fulfillment_mode == "platform_fulfilment",
                     VendorOrder.status == "awaiting_collection"))
        if body.vendor_order_ids:
            q = q.filter(VendorOrder.id.in_(body.vendor_order_ids))
        vos = q.all()
        busy = {ci.vendor_order_id for ci in db.query(CollectionItem).join(Collection)
                .filter(Collection.status == "planned", CollectionItem.result == "")}
        vos = [v for v in vos if v.id not in busy]
        if not vos:
            raise HTTPException(409, detail={"code": "nothing_to_collect",
                                             "message_fa": "زیرسفارشی در انتظار تحویل به انبار برای این فروشنده نیست"})
        when = datetime.strptime(body.scheduled_for, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        c = Collection(vendor_id=body.vendor_id, vendor_name_fa=vos[0].vendor_name_fa or "", scheduled_for=when,
                       status="planned", courier=body.courier.strip(), note=body.note.strip())
        db.add(c)
        db.flush()
        for v in vos:
            db.add(CollectionItem(collection_id=c.id, vendor_order_id=v.id))
        db.flush()
        from app.vendor_orders import emit
        for v in vos:
            emit(db, v)  # vendor sees the pickup date on the sub-order
        db.commit()
        kick_delivery()
        db.refresh(c)
        return collection_out(c)

    @r.post("/collections/{cid}/picked-up")
    def picked_up(cid: int, body: PickedUpIn, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
        c = db.get(Collection, cid)
        if not c or c.status != "planned":
            raise HTTPException(409, detail={"code": "bad_collection", "message_fa": "این برنامهٔ جمع‌آوری باز نیست"})
        failed = {f.vendor_order_id: f.note for f in body.failed}
        actor = _actor(admin)
        for it in c.items:
            vo = _vo(db, it.vendor_order_id)
            if vo.status != "awaiting_collection":
                it.result, it.note = vo.status, "وضعیت زیرسفارش تغییر کرده بود"
                continue
            if it.vendor_order_id in failed:
                change_status(db, vo, VendorStatusIn(vendor_id=vo.vendor_id, status="handover_failed", note=failed[it.vendor_order_id], actor=actor), actor_kind="ops")
                it.result, it.note = "handover_failed", failed[it.vendor_order_id]
            else:
                change_status(db, vo, VendorStatusIn(vendor_id=vo.vendor_id, status="collected", note="تحویل به مأمور جمع‌آوری", actor=actor), actor_kind="ops")
                it.result = "collected"
        c.status = "picked_up" if not failed else "partial"
        c.picked_up_at = _now()
        db.commit()
        kick_delivery()
        db.refresh(c)
        return collection_out(c)

    @r.post("/collections/{cid}/cancel")
    def cancel_collection(cid: int, db: Session = Depends(get_db), _=Depends(require_admin)):
        c = db.get(Collection, cid)
        if not c or c.status != "planned":
            raise HTTPException(409, detail={"code": "bad_collection", "message_fa": "این برنامهٔ جمع‌آوری باز نیست"})
        c.status = "cancelled"
        db.commit()
        return collection_out(c)

    @r.post("/receive/{vo_id}")
    def receive(vo_id: int, body: ReceiveIn, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
        vo = _vo(db, vo_id)
        change_status(db, vo, VendorStatusIn(vendor_id=vo.vendor_id, status=body.result, note=body.note, actor=_actor(admin)), actor_kind="ops")
        ci = (db.query(CollectionItem).filter(CollectionItem.vendor_order_id == vo.id).order_by(CollectionItem.id.desc()).first())
        if ci is not None:
            ci.result, ci.note = body.result, body.note
            c = db.get(Collection, ci.collection_id)
            if c is not None and all(i.result in ("at_hub", "hub_rejected", "handover_failed") for i in c.items):
                c.status = "received" if all(i.result == "at_hub" for i in c.items) else "partial"
        db.commit()
        kick_delivery()
        return _brief(_vo(db, vo_id))

    @r.post("/shipments")
    def create_shipment(body: ShipmentIn, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
        order = db.get(Order, body.order_id)
        if not order or not order.paid_at:
            raise HTTPException(404, "سفارش پرداخت‌شده پیدا نشد")
        vos = _platform_open(db).filter(VendorOrder.order_id == order.id).all()
        all_ready, partial_ok, _ = _ready_wait(vos)
        ready = [v for v in vos if v.status in ("at_hub", "packed") and not v.shipment_id]
        if not ready:
            raise HTTPException(409, detail={"code": "nothing_ready", "message_fa": "هنوز هیچ بخشی از این سفارش در انبار آماده نیست"})
        if not all_ready:
            if not body.partial:
                raise HTTPException(409, detail={"code": "not_all_ready", "message_fa": "همهٔ بخش‌های سفارش هنوز در انبار نیستند"})
            if not partial_ok:
                raise HTTPException(409, detail={"code": "consolidation_wait",
                                                 "message_fa": f"ارسال ناقص فقط پس از {settings.consolidation_max_wait_hours} ساعت انتظار مجاز است"})
        first = db.query(Shipment).filter(Shipment.order_id == order.id).count() == 0
        s = Shipment(order_id=order.id, status="packed", address=order.shipping_address or "",
                     shipping_toman=int(order.platform_shipping_toman or 0) if first else 0,
                     partial=not all_ready, note=body.note.strip())
        db.add(s)
        db.flush()
        from app.vendor_orders import emit
        for v in ready:
            v.shipment_id = s.id
            emit(db, v)
        db.commit()
        kick_delivery()
        return shipment_out(db, s)

    def _shipment(db: Session, sid: int) -> Shipment:
        s = db.get(Shipment, sid)
        if not s:
            raise HTTPException(404, "مرسوله پیدا نشد")
        return s

    @r.post("/shipments/{sid}/ship")
    def ship(sid: int, body: ShipIn, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
        s = _shipment(db, sid)
        if s.status not in ("packed", "failed"):
            raise HTTPException(409, detail={"code": "bad_shipment", "message_fa": "این مرسوله قبلاً ارسال شده است"})
        s.carrier, s.tracking_code, s.status, s.shipped_at = body.carrier.strip(), body.tracking_code.strip(), "shipped", _now()
        for v in db.query(VendorOrder).filter(VendorOrder.shipment_id == s.id).all():
            if v.status != "shipped":
                change_status(db, _vo(db, v.id), VendorStatusIn(vendor_id=v.vendor_id, status="shipped", tracking_code=s.tracking_code,
                                                                carrier=s.carrier or None, actor=_actor(admin)), actor_kind="shipment")
        db.commit()
        kick_delivery()
        return shipment_out(db, s)

    @r.post("/shipments/{sid}/deliver")
    def deliver(sid: int, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
        s = _shipment(db, sid)
        if s.status != "shipped":
            raise HTTPException(409, detail={"code": "bad_shipment", "message_fa": "مرسوله هنوز ارسال نشده است"})
        s.status, s.delivered_at = "delivered", _now()
        for v in db.query(VendorOrder).filter(VendorOrder.shipment_id == s.id).all():
            change_status(db, _vo(db, v.id), VendorStatusIn(vendor_id=v.vendor_id, status="delivered", actor=_actor(admin)), actor_kind="shipment")
        db.commit()
        kick_delivery()
        return shipment_out(db, s)

    @r.post("/shipments/{sid}/fail")
    def fail(sid: int, body: FailIn, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
        s = _shipment(db, sid)
        if s.status != "shipped":
            raise HTTPException(409, detail={"code": "bad_shipment", "message_fa": "فقط مرسولهٔ ارسال‌شده ناموفق می‌شود"})
        s.status = "failed"
        s.note = ((s.note + "\n") if s.note else "") + body.note.strip()
        db.commit()
        return shipment_out(db, s)

    return r
