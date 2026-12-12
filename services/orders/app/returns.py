"""Phase 2b returns (docs/architecture.md §13.3; owner policy t1185u — ⚖ needs legal review before it
is published; every value is config, not code).

* Reasons: RETURN_REASONS_JSON (default below). No change-of-mind return for opened tobacco; a sealed
  change-of-mind return exists only if RETURN_ALLOW_SEALED_CHANGE_OF_MIND is on.
* Window: RETURN_WINDOW_DAYS (7) from delivery of the sub-order.
* In-person pickup: visible defects must have been recorded at handover; hidden ones (e.g. counterfeit)
  follow the normal window.
* At-fault party pays return shipping and the refund: default per reason ("seller" or "leg" = whoever
  held the goods on the delivering leg, see app.fulfilment.liability_after), final call by the decider.
* Decider: the vendor for vendor_direct / in_person_pickup; the platform for platform modes. A customer
  may escalate a vendor rejection once; the platform decides finally.
* Refunds: recorded (amount + manual reference). Gateway refunds / vendor charge-backs are Phase 3.

Statuses: requested → approved | rejected → (escalated → approved | rejected) ;
approved → return_in_transit → received → refund_pending → refunded | replaced.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from app import fulfilment as F
from app.config import settings
from app.db import get_db
from app.models import EventOutbox, Order, OrderItem, OrderStatusHistory, ReturnHistory, ReturnItem, ReturnRequest, VendorOrder
from app.security import get_auth_payload
from app import notif_client

DEFAULT_REASONS = {
    "damaged": {"label_fa": "آسیب‌دیده", "visible": True, "fault": "leg"},
    "wrong_item": {"label_fa": "کالای اشتباه", "visible": True, "fault": "seller"},
    "missing_or_incomplete": {"label_fa": "ناقص یا کسری", "visible": True, "fault": "leg"},
    "expired": {"label_fa": "تاریخ مصرف گذشته", "visible": False, "fault": "seller"},
    "counterfeit": {"label_fa": "تقلبی یا غیراصل", "visible": False, "fault": "seller"},
}
CHANGE_OF_MIND = {"label_fa": "انصراف از خرید (فقط بستهٔ باز‌نشده)", "visible": False, "fault": "customer", "sealed_only": True}
STATUS_FA = {
    "requested": "در انتظار بررسی", "approved": "تأیید شد", "rejected": "رد شد", "escalated": "در بررسی پشتیبانی",
    "return_in_transit": "در راه بازگشت", "received": "دریافت شد", "refund_pending": "در انتظار بازپرداخت",
    "refunded": "بازپرداخت شد", "replaced": "تعویض شد",
}
FAULT_FA = {"customer": "مشتری", "vendor": "فروشنده", "platform": "فروشگاه"}
OPEN = {"requested", "approved", "escalated", "return_in_transit", "received", "refund_pending"}


def reasons() -> dict[str, dict]:
    raw = (settings.return_reasons_json or "").strip()
    out = dict(DEFAULT_REASONS)
    if raw:
        try:
            cfg = json.loads(raw)
            if isinstance(cfg, dict) and cfg:
                out = {k: v for k, v in cfg.items() if isinstance(v, dict) and v.get("label_fa")}
        except ValueError:
            pass
    if settings.return_allow_sealed_change_of_mind:
        out["change_of_mind"] = CHANGE_OF_MIND
    else:
        out.pop("change_of_mind", None)
    return out


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt):
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _iso(dt):
    return _aware(dt).isoformat() if dt else None


def delivered_at(db: Session, vo: VendorOrder) -> datetime | None:
    dt = _aware(vo.delivered_at or vo.responsibility_transferred_at)
    if dt:
        return dt
    order = vo.order
    if order is not None and order.status == "delivered":
        h = (db.query(OrderStatusHistory).filter(OrderStatusHistory.order_id == order.id, OrderStatusHistory.to_status == "delivered")
             .order_by(OrderStatusHistory.id.desc()).first())
        return _aware(h.created_at) if h else None
    return None


def decider_of(vo: VendorOrder) -> str:
    if vo.fulfillment_mode in F.PLATFORM_MODES or F.is_platform_vendor(vo.vendor_id):
        return "platform"
    return "vendor"


def default_fault(vo: VendorOrder, reason: str) -> str:
    rule = (reasons().get(reason) or {}).get("fault", "seller")
    if rule == "customer":
        return "customer"
    seller = "platform" if F.is_platform_vendor(vo.vendor_id) else "vendor"
    if rule == "leg":
        return "platform" if vo.fulfillment_mode in F.PLATFORM_MODES else seller
    return seller


def _requested_qty(db: Session, order_item_id: int) -> int:
    rows = (db.query(ReturnItem).join(ReturnRequest, ReturnItem.return_id == ReturnRequest.id)
            .filter(ReturnItem.order_item_id == order_item_id, ReturnRequest.status != "rejected").all())
    return sum(int(r.qty or 0) for r in rows)


def eligibility(db: Session, order: Order) -> dict:
    """Per sub-order: window, allowed reasons and returnable quantities (checked again server-side on submit)."""
    rs = reasons()
    out = []
    for vo in order.vendor_orders or []:
        d = delivered_at(db, vo)
        until = d + timedelta(days=settings.return_window_days) if d else None
        why = ""
        if F.norm_status(vo.status) != "delivered" and not (order.status == "delivered" and F.is_platform_vendor(vo.vendor_id)):
            why = "مرجوعی پس از تحویل کالا ممکن است"
        elif until is None or until < _now():
            why = f"مهلت {settings.return_window_days} روزهٔ مرجوعی تمام شده است"
        pickup = vo.fulfillment_mode == "in_person_pickup"
        handover = {}
        try:
            handover = json.loads(vo.handover_json or "{}")
        except ValueError:
            pass
        visible_ok = bool((handover.get("visible_defect_note") or "").strip()) if pickup else True
        allowed = [{"code": k, "label_fa": v["label_fa"], "sealed_only": bool(v.get("sealed_only"))}
                   for k, v in rs.items() if (visible_ok or not v.get("visible"))]
        items = []
        for it in vo.items or []:
            left = int(it.qty or 0) - _requested_qty(db, it.id)
            items.append({"order_item_id": it.id, "name_fa": it.name_fa, "qty": int(it.qty or 0), "returnable_qty": max(0, left)})
        out.append({
            "vendor_order_id": vo.id, "vendor_name_fa": vo.vendor_name_fa or "", "fulfillment_mode": vo.fulfillment_mode,
            "eligible": not why and any(i["returnable_qty"] > 0 for i in items), "reason_fa": why,
            "window_until": _iso(until), "reasons": allowed, "items": items,
            "pickup_visible_rule": pickup and not visible_ok,
            "decider": decider_of(vo),
        })
    return {"window_days": settings.return_window_days, "suborders": out,
            "policy_fa": ("مرجوعی فقط برای کالای آسیب‌دیده، اشتباه، ناقص، تاریخ‌گذشته یا غیراصل؛ انصراف از خرید برای بستهٔ "
                          "بازشده پذیرفته نمی‌شود. هزینهٔ ارسال برگشت با طرف مقصر است. در تحویل حضوری ایرادهای ظاهری "
                          "باید هنگام تحویل ثبت شوند.")}


def out(r: ReturnRequest, *, history: list | None = None) -> dict:
    rs = reasons()
    d = {
        "id": r.id, "order_id": r.order_id, "vendor_order_id": r.vendor_order_id, "vendor_id": r.vendor_id,
        "status": r.status, "status_fa": STATUS_FA.get(r.status, r.status), "reason_code": r.reason_code,
        "reason_fa": (rs.get(r.reason_code) or DEFAULT_REASONS.get(r.reason_code) or CHANGE_OF_MIND)["label_fa"],
        "reason_text": r.reason_text, "opened": bool(r.opened), "decider": r.decider, "resolution": r.resolution,
        "return_tracking": r.return_tracking, "at_fault": r.at_fault, "at_fault_fa": FAULT_FA.get(r.at_fault, ""),
        "cost_bearer": r.cost_bearer, "cost_bearer_fa": FAULT_FA.get(r.cost_bearer, ""),
        "refund_toman": int(r.refund_toman or 0), "refund_status": r.refund_status, "refund_reference": r.refund_reference,
        "decision_note": r.decision_note, "escalated": r.escalated_at is not None,
        "created_at": _iso(r.created_at), "updated_at": _iso(r.updated_at), "version": int(r.version or 0),
        "items": [{"order_item_id": i.order_item_id, "name_fa": i.name_fa, "qty": int(i.qty or 0),
                   "unit_price_toman": int(i.unit_price_toman or 0)} for i in r.items],
    }
    if history is not None:
        d["history"] = history
    return d


def _history(db: Session, r: ReturnRequest) -> list[dict]:
    rows = db.query(ReturnHistory).filter(ReturnHistory.return_id == r.id).order_by(ReturnHistory.id).all()
    return [{"from_status": h.from_status, "to_status": h.to_status, "to_fa": STATUS_FA.get(h.to_status, h.to_status),
             "actor": h.actor, "note": h.note, "created_at": _iso(h.created_at)} for h in rows]


def _emit(db: Session, r: ReturnRequest) -> None:
    db.flush()
    r.version = int(r.version or 0) + 1
    if F.is_platform_vendor(r.vendor_id):
        return
    db.add(EventOutbox(event_id=str(uuid.uuid4()), event_type="return.upsert", aggregate_id=r.id,
                       payload_json=json.dumps(out(r), ensure_ascii=False), status="pending", attempts=0,
                       last_error="", next_attempt_at=_now()))


def _move(db: Session, r: ReturnRequest, to: str, actor: str, note: str = "") -> None:
    db.add(ReturnHistory(return_id=r.id, from_status=r.status, to_status=to, actor=actor[:128], note=note[:1000]))
    r.status = to
    r.updated_at = _now()


# ---------------------------------------------------------------- shared decision logic
class DecisionIn(BaseModel):
    action: str = Field(..., pattern=r"^(approve|reject|received|complete|refunded)$")
    resolution: str | None = Field(None, pattern=r"^(refund|replace)$")
    at_fault: str | None = Field(None, pattern=r"^(customer|vendor|platform)$")
    note: str = Field("", max_length=1000)
    refund_reference: str = Field("", max_length=128)
    actor: str = Field("", max_length=128)


def decide(db: Session, r: ReturnRequest, body: DecisionIn, who: str) -> ReturnRequest:
    """who: vendor | platform. Vendors decide only their own vendor-mode returns and never escalations."""
    actor = body.actor or ("فروشنده" if who == "vendor" else "پشتیبانی فروشگاه")
    if who == "vendor" and (r.decider != "vendor" or r.status == "escalated"):
        raise HTTPException(403, detail={"code": "not_decider", "message_fa": "تصمیم این مرجوعی با فروشگاه است"})
    a = body.action
    if a in ("approve", "reject"):
        if r.status not in ("requested", "escalated"):
            raise HTTPException(409, detail={"code": "bad_state", "message_fa": "این درخواست قبلاً بررسی شده است"})
        if r.status == "escalated" and who != "platform":
            raise HTTPException(403, detail={"code": "not_decider", "message_fa": "تصمیم نهایی با فروشگاه است"})
        if a == "reject":
            if not body.note.strip():
                raise HTTPException(422, detail={"code": "reason_required", "message_fa": "دلیل رد را بنویسید"})
            r.decision_note = body.note.strip()
            _move(db, r, "rejected", actor, body.note)
        else:
            vo = db.get(VendorOrder, r.vendor_order_id)
            r.resolution = body.resolution or "refund"
            r.at_fault = body.at_fault or default_fault(vo, r.reason_code)
            if r.at_fault == "platform" and who == "vendor":
                r.at_fault = default_fault(vo, r.reason_code)
            r.cost_bearer = r.at_fault
            r.refund_toman = sum(int(i.unit_price_toman or 0) * int(i.qty or 0) for i in r.items) if r.resolution == "refund" else 0
            r.decision_note = body.note.strip()
            _move(db, r, "approved", actor, body.note)
        r.decided_by = actor
    elif a == "received":
        if r.status not in ("approved", "return_in_transit"):
            raise HTTPException(409, detail={"code": "bad_state", "message_fa": "مرجوعی هنوز تأیید نشده است"})
        _move(db, r, "received", actor, body.note)
    elif a == "complete":
        if r.status != "received":
            raise HTTPException(409, detail={"code": "bad_state", "message_fa": "ابتدا دریافت کالای مرجوعی را ثبت کنید"})
        if r.resolution == "replace":
            _move(db, r, "replaced", actor, body.note)
        else:
            r.refund_status = "pending"
            _move(db, r, "refund_pending", actor, body.note)
    elif a == "refunded":
        if who != "platform":
            raise HTTPException(403, detail={"code": "platform_only", "message_fa": "ثبت بازپرداخت با فروشگاه است"})
        if r.status != "refund_pending":
            raise HTTPException(409, detail={"code": "bad_state", "message_fa": "این مرجوعی در انتظار بازپرداخت نیست"})
        if not body.refund_reference.strip():
            raise HTTPException(422, detail={"code": "reference_required", "message_fa": "شمارهٔ پیگیری بازپرداخت را وارد کنید"})
        r.refund_status, r.refund_reference = "refunded", body.refund_reference.strip()
        _move(db, r, "refunded", actor, body.note)
    _emit(db, r)
    db.flush()
    history = (db.query(ReturnHistory).filter(ReturnHistory.return_id == r.id)
               .order_by(ReturnHistory.id.desc()).first())
    if history is not None and body.action in {"approve", "reject", "received", "refunded"}:
        reason = (r.decision_note or body.note or "").strip()
        status_fa = STATUS_FA.get(r.status, r.status)
        if r.status == "rejected" and reason:
            status_fa = f"{status_fa}؛ دلیل: {reason}"
        data = {
            "return_id": r.id,
            "order_id": r.order_id,
            "status_fa": status_fa,
            "reason": reason,
            "variant": "refunded" if r.status == "refunded" else "",
        }
        user_id = int(r.customer_id)
        key = f"return:{r.id}:status:{history.id}"
        notif_client.after_commit(db, lambda: notif_client.send(
            "return_status", data=data, user_id=user_id, idempotency_key=key,
            channels=["email", "sms"],
        ))
    return r


def _load(db: Session, rid: int) -> ReturnRequest:
    r = db.query(ReturnRequest).options(joinedload(ReturnRequest.items)).filter(ReturnRequest.id == rid).first()
    if not r:
        raise HTTPException(404, "درخواست مرجوعی پیدا نشد")
    return r


def _kick():
    from app.vendor_orders import kick_delivery
    kick_delivery()


# ---------------------------------------------------------------- customer
class ReturnLineIn(BaseModel):
    order_item_id: int
    qty: int = Field(1, ge=1, le=1000)


class ReturnIn(BaseModel):
    vendor_order_id: int
    reason_code: str = Field(..., max_length=32)
    reason_text: str = Field("", max_length=2000)
    opened: bool = True
    items: list[ReturnLineIn] = Field(..., min_length=1, max_length=50)


class TrackingIn(BaseModel):
    return_tracking: str = Field(..., min_length=3, max_length=64)


class EscalateIn(BaseModel):
    note: str = Field(..., min_length=5, max_length=1000)


router = APIRouter()


def _my_order(db: Session, order_id: int, payload: dict) -> Order:
    order = (db.query(Order).options(joinedload(Order.vendor_orders).joinedload(VendorOrder.items))
             .filter(Order.id == order_id).first())
    if not order or order.user_id != int(payload["sub"]):
        raise HTTPException(404, "سفارش پیدا نشد")
    return order


def _my_return(db: Session, rid: int, payload: dict) -> ReturnRequest:
    r = _load(db, rid)
    if r.customer_id != int(payload["sub"]):
        raise HTTPException(404, "درخواست مرجوعی پیدا نشد")
    return r


@router.get("/orders/{order_id}/return-eligibility")
def get_eligibility(order_id: int, db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload)):
    return eligibility(db, _my_order(db, order_id, payload))


@router.get("/orders/{order_id}/returns")
def my_returns(order_id: int, db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload)):
    order = _my_order(db, order_id, payload)
    rows = db.query(ReturnRequest).filter(ReturnRequest.order_id == order.id).order_by(ReturnRequest.id.desc()).all()
    return [out(r, history=_history(db, r)) for r in rows]


@router.post("/orders/{order_id}/returns")
def create_return(order_id: int, body: ReturnIn, db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload)):
    order = _my_order(db, order_id, payload)
    el = {s["vendor_order_id"]: s for s in eligibility(db, order)["suborders"]}
    s = el.get(body.vendor_order_id)
    if s is None:
        raise HTTPException(404, "زیرسفارش پیدا نشد")
    if s["reason_fa"]:
        raise HTTPException(409, detail={"code": "not_eligible", "message_fa": s["reason_fa"]})
    rs = reasons()
    rule = rs.get(body.reason_code)
    if rule is None:
        if body.reason_code in DEFAULT_REASONS or body.reason_code == "change_of_mind":
            msg = ("انصراف از خرید برای این کالا پذیرفته نمی‌شود" if body.reason_code == "change_of_mind"
                   else "این دلیل مرجوعی پذیرفته نیست")
        else:
            msg = "دلیل مرجوعی نامعتبر است"
        raise HTTPException(422, detail={"code": "reason_not_allowed", "message_fa": msg})
    if rule.get("sealed_only") and body.opened:
        raise HTTPException(422, detail={"code": "opened_not_returnable",
                                         "message_fa": "انصراف از خرید فقط برای بستهٔ بازنشده ممکن است"})
    if s["pickup_visible_rule"] and rule.get("visible"):
        raise HTTPException(422, detail={"code": "visible_defect_at_handover",
                                         "message_fa": "در تحویل حضوری، ایرادهای ظاهری باید هنگام تحویل ثبت شوند"})
    left = {i["order_item_id"]: i for i in s["items"]}
    vo = db.get(VendorOrder, body.vendor_order_id)
    r = ReturnRequest(order_id=order.id, vendor_order_id=vo.id, vendor_id=vo.vendor_id, shipment_id=vo.shipment_id,
                      customer_id=int(payload["sub"]), status="requested", reason_code=body.reason_code,
                      reason_text=body.reason_text.strip(), opened=bool(body.opened), decider=decider_of(vo))
    db.add(r)
    db.flush()
    seen = set()
    for ln in body.items:
        it = left.get(ln.order_item_id)
        if it is None or ln.order_item_id in seen:
            raise HTTPException(422, detail={"code": "bad_item", "message_fa": "کالای انتخاب‌شده در این زیرسفارش نیست"})
        if ln.qty > it["returnable_qty"]:
            raise HTTPException(422, detail={"code": "qty_exceeds", "message_fa": f"حداکثر {it['returnable_qty']} عدد از «{it['name_fa']}» قابل مرجوعی است"})
        seen.add(ln.order_item_id)
        oi = db.get(OrderItem, ln.order_item_id)
        db.add(ReturnItem(return_id=r.id, order_item_id=oi.id, name_fa=oi.name_fa, qty=ln.qty, unit_price_toman=int(oi.unit_price_toman or 0)))
    db.add(ReturnHistory(return_id=r.id, from_status="", to_status="requested", actor="مشتری", note=body.reason_text[:1000]))
    db.flush()
    db.refresh(r)
    _emit(db, r)
    db.commit()
    _kick()
    return out(_load(db, r.id), history=_history(db, r))


@router.post("/returns/{rid}/tracking")
def add_tracking(rid: int, body: TrackingIn, db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload)):
    r = _my_return(db, rid, payload)
    if r.status not in ("approved", "return_in_transit"):
        raise HTTPException(409, detail={"code": "bad_state", "message_fa": "کد رهگیری پس از تأیید مرجوعی ثبت می‌شود"})
    r.return_tracking = body.return_tracking.strip()
    if r.status == "approved":
        _move(db, r, "return_in_transit", "مشتری", f"کد رهگیری: {r.return_tracking}")
    _emit(db, r)
    db.commit()
    _kick()
    return out(_load(db, rid), history=_history(db, r))


@router.post("/returns/{rid}/escalate")
def escalate(rid: int, body: EscalateIn, db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload)):
    r = _my_return(db, rid, payload)
    if r.status != "rejected" or r.decider != "vendor" or r.escalated_at is not None:
        raise HTTPException(409, detail={"code": "bad_state", "message_fa": "فقط ردِ فروشنده یک بار قابل پیگیری با پشتیبانی است"})
    r.escalated_at = _now()
    _move(db, r, "escalated", "مشتری", body.note)
    _emit(db, r)
    db.commit()
    _kick()
    return out(_load(db, rid), history=_history(db, r))


# ---------------------------------------------------------------- vendor (internal, via vendor service)
internal_router = APIRouter()


@internal_router.get("/internal/returns")
def internal_list(vendor_id: int = Query(...), status: str | None = None, db: Session = Depends(get_db)):
    q = db.query(ReturnRequest).options(joinedload(ReturnRequest.items)).filter(ReturnRequest.vendor_id == vendor_id)
    if status:
        q = q.filter(ReturnRequest.status == status)
    return [out(r) for r in q.order_by(ReturnRequest.id.desc()).limit(300).all()]


class VendorDecisionIn(DecisionIn):
    vendor_id: int


@internal_router.post("/internal/returns/{rid}/decision")
def internal_decision(rid: int, body: VendorDecisionIn, db: Session = Depends(get_db)):
    r = _load(db, rid)
    if r.vendor_id != body.vendor_id:
        raise HTTPException(404, "درخواست مرجوعی پیدا نشد")
    decide(db, r, body, "vendor")
    db.commit()
    _kick()
    return out(_load(db, rid), history=_history(db, r))


# ---------------------------------------------------------------- admin
def admin_router(require_admin) -> APIRouter:
    r = APIRouter()

    @r.get("/admin/returns/referred-count")
    def referred_count(db: Session = Depends(get_db), _=Depends(require_admin)):
        count = db.query(ReturnRequest).filter(or_(
            ReturnRequest.status == "escalated",
            (ReturnRequest.status == "requested") & (ReturnRequest.decider == "platform"),
        )).count()
        return {"count": count}

    @r.get("/admin/returns")
    def admin_list(status: str | None = None, decider: str | None = None, db: Session = Depends(get_db), _=Depends(require_admin)):
        q = db.query(ReturnRequest).options(joinedload(ReturnRequest.items))
        if status == "open":
            q = q.filter(ReturnRequest.status.in_(OPEN))
        elif status:
            q = q.filter(ReturnRequest.status == status)
        if decider:
            q = q.filter(ReturnRequest.decider == decider)
        rows = q.order_by(ReturnRequest.id.desc()).limit(300).all()
        vnames = {vo.id: vo.vendor_name_fa for vo in db.query(VendorOrder).filter(VendorOrder.id.in_([x.vendor_order_id for x in rows] or [0]))}
        res = []
        for x in rows:
            d = out(x)
            d["vendor_name_fa"] = vnames.get(x.vendor_order_id, "")
            d["platform_can_decide"] = x.decider == "platform" or x.status == "escalated"
            res.append(d)
        return {"items": res, "reasons": [{"code": k, "label_fa": v["label_fa"]} for k, v in reasons().items()],
                "window_days": settings.return_window_days}

    @r.get("/admin/returns/{rid}")
    def admin_get(rid: int, db: Session = Depends(get_db), _=Depends(require_admin)):
        x = _load(db, rid)
        d = out(x, history=_history(db, x))
        vo = db.get(VendorOrder, x.vendor_order_id)
        d["vendor_name_fa"] = vo.vendor_name_fa if vo else ""
        d["fulfillment_mode"] = vo.fulfillment_mode if vo else ""
        d["liability_leg"] = vo.liability_leg if vo else ""
        return d

    @r.post("/admin/returns/{rid}/decision")
    def admin_decision(rid: int, body: DecisionIn, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
        x = _load(db, rid)
        if body.action in ("approve", "reject") and not (x.decider == "platform" or x.status == "escalated"):
            raise HTTPException(409, detail={"code": "vendor_decides", "message_fa": "تصمیم اولیه با فروشنده است؛ پس از پیگیری مشتری قابل بررسی است"})
        if not body.actor:
            body.actor = str(admin.get("name") or "پشتیبانی فروشگاه")[:128]
        decide(db, x, body, "platform")
        db.commit()
        _kick()
        return out(_load(db, rid), history=_history(db, x))

    return r
