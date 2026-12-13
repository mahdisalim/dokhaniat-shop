"""Orders admin extensions: status history, invoice HTML, FBT, audit."""
from __future__ import annotations
from app.branding import BRAND_FA
import json
from collections import Counter
from typing import Literal
from datetime import datetime, timedelta, timezone
from html import escape

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, joinedload

from app.commerce import buyer_of
from app.db import get_db
from app.models import AuditLog, Order, OrderItem, OrderStatusHistory, AdminNotification, AdminNotificationRead
from app.security import require_admin
from app.lifecycle import assert_transition, normalize, actions as lifecycle_actions, is_paid, STATUS_FA, STEPPER
from app.notify import get_setting, set_setting, sales_phones, notify_order_status, subscribe as subscribe_notifications
from app.inventory_client import sync_inventory_after_transition

router = APIRouter(tags=["orders-admin-ext"])

ALLOWED = {"pending_payment", "paid", "processing", "shipped", "delivered", "cancelled", "refunded", "completed"}


def _now():
    return datetime.now(timezone.utc)


def _audit(db: Session, admin: dict, action: str, entity_type: str, entity_id, before=None, after=None, ip: str = ""):
    db.add(AuditLog(
        actor_user_id=int(admin["sub"]) if admin.get("sub") else None,
        actor_email=str(admin.get("email") or admin.get("role") or ""),
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        before_json=json.dumps(before or {}, ensure_ascii=False, default=str),
        after_json=json.dumps(after or {}, ensure_ascii=False, default=str),
        ip=ip or "",
    ))


class OrderPatchExt(BaseModel):
    status: str | None = None
    tracking_code: str | None = None
    note: str = ""


@router.patch("/admin/orders/{order_id}/status")
def patch_order_status(
    order_id: int,
    body: OrderPatchExt,
    request: Request,
    db: Session = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    order = db.query(Order).options(joinedload(Order.items)).filter(Order.id == order_id).first()
    if not order:
        raise HTTPException(404)
    before = {"status": order.status, "tracking_code": order.tracking_code}
    tracking = body.tracking_code if body.tracking_code is not None else order.tracking_code
    hist = None
    if body.status and normalize(body.status) != normalize(order.status):
        dest = assert_transition(order.status, body.status, reason=body.note, tracking=tracking)
        hist = OrderStatusHistory(
            order_id=order.id,
            from_status=normalize(order.status),
            to_status=dest,
            note=body.note or "",
            actor_user_id=int(admin["sub"]) if admin.get("sub") else None,
            actor_name="ادمین",
        )
        db.add(hist)
        try:
            sync_inventory_after_transition(order, dest, before["status"])
        except HTTPException:
            db.rollback()
            raise
        order.status = dest
    if body.tracking_code is not None:
        order.tracking_code = body.tracking_code
    _audit(db, admin, "status_change", "order", order_id, before,
           {"status": order.status, "tracking_code": order.tracking_code},
           ip=request.client.host if request.client else "")
    db.commit()
    db.refresh(order)
    if hist is not None:
        notify_order_status(order, normalize(before["status"]), order.status, body.note or "", hist.id)
    return order


@router.get("/admin/orders/{order_id}/history")
def order_history(order_id: int, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    rows = (
        db.query(OrderStatusHistory)
        .filter(OrderStatusHistory.order_id == order_id)
        .order_by(OrderStatusHistory.id.asc())
        .all()
    )
    return [
        {
            "id": r.id, "from_status": r.from_status, "to_status": r.to_status,
            "note": r.note, "actor_user_id": r.actor_user_id,
            "actor_name": getattr(r, "actor_name", "") or "",
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


@router.get("/admin/orders/{order_id}/invoice")
def invoice_json(order_id: int, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    order = db.query(Order).options(joinedload(Order.items)).filter(Order.id == order_id).first()
    if not order:
        raise HTTPException(404)
    return {
        "id": order.id,
        "tracking_code": order.tracking_code,
        "status": order.status,
        "user_id": order.user_id,
        "total_toman": order.total_toman,
        "shipping_address": order.shipping_address,
        "shipping_to": {
            "name": order.ship_name, "phone": order.ship_phone, "province": order.ship_province,
            "city": order.ship_city, "line1": order.ship_line1, "postal_code": order.ship_postal_code,
        } if order.address_id else None,
        "shipping_method": order.shipping_method,
        "warranty_note": order.warranty_note,
        "created_at": order.created_at.isoformat() if order.created_at else None,
        "paid_at": order.paid_at.isoformat() if order.paid_at else None,
        **_money_breakdown(order),
        "buyer": buyer_of(order),
        "items": [
            {
                "product_id": i.product_id, "sku": i.sku, "name_fa": i.name_fa,
                "unit_price_toman": i.unit_price_toman, "qty": i.qty,
                "line_toman": i.unit_price_toman * i.qty,
            }
            for i in order.items
        ],
    }


@router.get("/admin/orders/{order_id}/invoice.html", response_class=HTMLResponse)
def invoice_html(order_id: int, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    order = db.query(Order).options(joinedload(Order.items)).filter(Order.id == order_id).first()
    if not order:
        raise HTTPException(404)
    return HTMLResponse(render_invoice_html(order))


def _money_breakdown(order) -> dict:
    items_total = sum(int(i.unit_price_toman) * int(i.qty) for i in order.items)
    sub = order.subtotal_toman if getattr(order, "subtotal_toman", None) is not None else items_total
    return {
        "subtotal_toman": int(sub),
        "discount_toman": int(order.discount_toman or 0),
        "shipping_toman": int(getattr(order, "shipping_toman", 0) or 0),
        "shipping_label_fa": getattr(order, "shipping_label_fa", "") or "",
        "vat_percent": float(getattr(order, "vat_percent", 0) or 0),
        "vat_toman": int(getattr(order, "vat_toman", 0) or 0),
    }


def _seller_info(order) -> dict:
    from sqlalchemy.orm import object_session
    from app import commerce
    db = object_session(order)
    if db is None:
        return {}
    try:
        cfg = commerce.load(db)
        return cfg.official_invoice.seller.model_dump() if cfg.official_invoice.enabled else {}
    except Exception:
        return {}


def _party_html(title: str, info: dict) -> str:
    rows = [
        ("نام", info.get("company_name")), ("شناسه ملی", info.get("national_id")),
        ("کد اقتصادی", info.get("economic_code")), ("شماره ثبت", info.get("registration_no")),
        ("کد پستی", info.get("postal_code")), ("نشانی", info.get("address")),
    ]
    cells = "".join(f"<div><span class='muted'>{k}:</span> {escape(str(v))}</div>" for k, v in rows if v)
    return f"<div class='party'><strong>{title}</strong>{cells}</div>" if cells else ""


def render_invoice_html(order) -> str:
    m = _money_breakdown(order)
    buyer = buyer_of(order) or {}
    seller = _seller_info(order)
    official = bool(buyer) and bool(seller)
    rows = "".join(
        f"<tr><td dir='ltr'>{escape(i.sku)}</td><td>{escape(i.name_fa)}</td>"
        f"<td>{int(i.qty)}</td><td>{int(i.unit_price_toman):,}</td><td>{int(i.unit_price_toman) * int(i.qty):,}</td></tr>"
        for i in order.items
    )
    summary = [f"<tr><td>جمع اقلام</td><td>{m['subtotal_toman']:,} تومان</td></tr>"]
    if m["discount_toman"]:
        summary.append(f"<tr><td>تخفیف</td><td>−{m['discount_toman']:,} تومان</td></tr>")
    if m["shipping_toman"] or m["shipping_label_fa"]:
        lbl = f" ({escape(m['shipping_label_fa'])})" if m["shipping_label_fa"] else ""
        summary.append(f"<tr><td>هزینه ارسال{lbl}</td><td>{m['shipping_toman']:,} تومان</td></tr>")
    if m["vat_toman"]:
        pct = f"{m['vat_percent']:g}"
        summary.append(f"<tr><td>مالیات بر ارزش افزوده ({pct}٪)</td><td>{m['vat_toman']:,} تومان</td></tr>")
    summary.append(f"<tr class='grand'><td>مبلغ قابل پرداخت</td><td>{int(order.total_toman):,} تومان</td></tr>")
    parties = ""
    if official:
        parties = "<div class='parties'>" + _party_html("فروشنده", seller) + _party_html("خریدار", buyer) + "</div>"
    title = "صورتحساب فروش کالا و خدمات" if official else f"فاکتور {BRAND_FA} #{order.id}"
    ship_to_html = ""
    if getattr(order, "address_id", None):
        province_city = "، ".join(x for x in (order.ship_province, order.ship_city) if x) or "—"
        ship_to_html = (
            f"<p>تحویل‌گیرنده: {escape(order.ship_name or '—')}</p>"
            f"<p>موبایل: {escape(order.ship_phone or '—')}</p>"
            f"<p>استان و شهر: {escape(province_city)}</p>"
            f"<p>نشانی: {escape(order.ship_line1 or '—')}</p>"
            f"<p>کد پستی: {escape(order.ship_postal_code or '—')}</p>"
        )
    return f"""<!doctype html><html lang="fa" dir="rtl"><head><meta charset="utf-8"/>
<title>فاکتور {order.id}</title>
<style>
@import url('/fonts/Vazirmatn-Regular.woff2');
body{{font-family:Vazirmatn,Tahoma,sans-serif;padding:24px;color:#111}}
h1{{margin:0 0 8px;font-size:22px}} table{{width:100%;border-collapse:collapse;margin-top:16px}}
th,td{{border:1px solid #ddd;padding:8px;text-align:right}} th{{background:#f5f5f5}}
.muted{{color:#666}} .parties{{display:flex;gap:12px;flex-wrap:wrap;margin-top:12px}}
.party{{flex:1 1 260px;border:1px solid #ddd;border-radius:8px;padding:10px;display:grid;gap:4px}}
.sum{{max-width:420px;margin-inline-start:auto}} .grand td{{font-weight:700;background:#eef4ff}}
@media print{{.no-print{{display:none}}}}
</style></head><body>
<button class="no-print" onclick="window.print()">چاپ</button>
<h1>{title}</h1>
<p class="muted">شماره سفارش: {order.id} · کد پیگیری: {escape(str(order.tracking_code or '—'))} · وضعیت: {escape(str(order.status))}</p>
{parties}
<p>آدرس ارسال: {escape(order.shipping_address or '—')}</p>
{ship_to_html}
<table><thead><tr><th>SKU</th><th>نام</th><th>تعداد</th><th>فی (تومان)</th><th>جمع (تومان)</th></tr></thead>
<tbody>{rows}</tbody></table>
<table class="sum"><tbody>{''.join(summary)}</tbody></table>
<p class="muted">{escape(order.warranty_note or '')}</p>
</body></html>"""


@router.get("/admin/audit")
def orders_audit(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    _: dict = Depends(require_admin),
):
    q = db.query(AuditLog)
    total = q.count()
    rows = q.order_by(AuditLog.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return {
        "total": total,
        "items": [
            {
                "id": r.id, "actor_user_id": r.actor_user_id, "actor_email": r.actor_email,
                "action": r.action, "entity_type": r.entity_type, "entity_id": r.entity_id,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ],
    }


@router.get("/admin/reports/best-sellers")
def best_sellers(days: int = 90, limit: int = 20, channel: Literal["retail", "wholesale"] | None = None, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    since = _now() - timedelta(days=days)
    query = db.query(Order).options(joinedload(Order.items)).filter(Order.paid_at.isnot(None), Order.created_at >= since)
    orders = (query.filter(Order.channel == channel) if channel else query).all()
    counter: Counter = Counter()
    names: dict[int, str] = {}
    revenue: Counter = Counter()
    for o in orders:
        for it in o.items:
            counter[it.product_id] += it.qty
            names[it.product_id] = it.name_fa
            revenue[it.product_id] += it.unit_price_toman * it.qty
    top = counter.most_common(limit)
    return {
        "days": days,
        "items": [
            {"product_id": pid, "name_fa": names.get(pid, ""), "qty_sold": qty, "revenue_toman": int(revenue[pid])}
            for pid, qty in top
        ],
    }


@router.get("/internal/fbt/{product_id}")
def internal_fbt(product_id: int, days: int = 90, limit: int = 4, db: Session = Depends(get_db)):
    from sqlalchemy import func
    since = _now() - timedelta(days=days)
    order_ids = [
        r[0]
        for r in db.query(OrderItem.order_id)
        .join(Order, Order.id == OrderItem.order_id)
        .filter(OrderItem.product_id == product_id, Order.paid_at.isnot(None), Order.created_at >= since)
        .distinct()
        .all()
    ]
    if not order_ids:
        return {"product_ids": [], "source": "empty"}
    other = (
        db.query(OrderItem.product_id, func.count(OrderItem.id).label("c"))
        .filter(OrderItem.order_id.in_(order_ids), OrderItem.product_id != product_id)
        .group_by(OrderItem.product_id)
        .order_by(func.count(OrderItem.id).desc())
        .limit(limit)
        .all()
    )
    ids = [r[0] for r in other]
    return {"product_ids": ids, "source": "orders" if ids else "empty"}


@router.get("/public/fbt/{product_id}")
def public_fbt(product_id: int, db: Session = Depends(get_db)):
    return internal_fbt(product_id, db=db)



class ActorPatch(BaseModel):
    status: str | None = None
    tracking_code: str | None = None
    note: str = ""
    actor_name: str | None = None


@router.get("/admin/orders/{order_id}/lifecycle")
def order_lifecycle(order_id: int, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    order = db.query(Order).filter(Order.id == order_id).first()
    if not order:
        raise HTTPException(404)
    return {
        "status": normalize(order.status),
        "status_label": STATUS_FA.get(normalize(order.status), order.status),
        "stepper": STEPPER,
        "actions": lifecycle_actions(order.status),
        "paid": is_paid(order),
        "labels": STATUS_FA,
    }


@router.get("/admin/notifications")
def list_notifications(
    unread: bool = False,
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    admin_id = int(admin["sub"])
    rows = (
        db.query(AdminNotification)
        .order_by(AdminNotification.id.desc())
        .limit(limit)
        .all()
    )
    read_ids = {
        r.notification_id
        for r in db.query(AdminNotificationRead).filter(AdminNotificationRead.admin_user_id == admin_id).all()
    }
    out = []
    for n in rows:
        is_read = n.id in read_ids
        if unread and is_read:
            continue
        out.append({
            "id": n.id, "kind": n.kind, "title": n.title, "body": n.body,
            "entity_type": n.entity_type, "entity_id": n.entity_id,
            "created_at": n.created_at.isoformat() if n.created_at else None,
            "read": is_read,
        })
    unread_count = max(0, db.query(AdminNotification).count() - len(read_ids))
    pending_acceptance = db.query(Order).filter(Order.status == "pending").count()
    return {
        "items": out,
        "unread_count": unread_count,
        "unread_ledger_alerts": db.query(AdminNotification).filter(
            AdminNotification.kind == "ledger_unbalanced", AdminNotification.id.notin_(read_ids),
        ).count(),
        "pending_acceptance": pending_acceptance,
    }


@router.post("/admin/notifications/{nid}/read")
def mark_notification_read(nid: int, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    admin_id = int(admin["sub"])
    n = db.query(AdminNotification).filter(AdminNotification.id == nid).first()
    if not n:
        raise HTTPException(404)
    existing = (
        db.query(AdminNotificationRead)
        .filter(AdminNotificationRead.notification_id == nid, AdminNotificationRead.admin_user_id == admin_id)
        .first()
    )
    if not existing:
        db.add(AdminNotificationRead(notification_id=nid, admin_user_id=admin_id))
        db.commit()
    return {"ok": True}


@router.post("/admin/notifications/read-all")
def mark_all_read(db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    admin_id = int(admin["sub"])
    read_ids = {
        r.notification_id
        for r in db.query(AdminNotificationRead).filter(AdminNotificationRead.admin_user_id == admin_id).all()
    }
    for n in db.query(AdminNotification).all():
        if n.id not in read_ids:
            db.add(AdminNotificationRead(notification_id=n.id, admin_user_id=admin_id))
    db.commit()
    return {"ok": True}


@router.get("/admin/notifications/stream")
async def notifications_stream(request: Request, admin: dict = Depends(require_admin)):
    import asyncio
    from starlette.responses import StreamingResponse
    queue: asyncio.Queue = asyncio.Queue()

    def on_note(payload: dict):
        try:
            queue.put_nowait(payload)
        except Exception:
            pass

    unsub = subscribe_notifications(on_note)

    async def gen():
        try:
            yield "event: ready\ndata: {}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=15)
                    yield f"event: notification\ndata: {json.dumps(item, ensure_ascii=False)}\n\n"
                except asyncio.TimeoutError:
                    yield "event: ping\ndata: {}\n\n"
        finally:
            unsub()

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


class SettingsIn(BaseModel):
    sales_phones: list[str] = Field(default_factory=list)


@router.get("/admin/shop-settings")
def get_shop_settings(db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    return {"sales_phones": sales_phones(db)}


@router.put("/admin/shop-settings")
def put_shop_settings(body: SettingsIn, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    phones = [p.strip() for p in body.sales_phones if str(p).strip()]
    set_setting(db, "sales_phones", json.dumps(phones, ensure_ascii=False))
    db.commit()
    return {"sales_phones": phones}
