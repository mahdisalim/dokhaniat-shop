"""Notification helpers: admin bell items, plus customer/staff delivery through the notifications service."""
from __future__ import annotations

import json
import logging
import os
from typing import Callable

from sqlalchemy.orm import Session

from app import notif_client
from app.branding import ORDER_CODE_PREFIX
from app.models import AdminNotification, ShopSetting

log = logging.getLogger("marketplace.notify")
_subscribers: list[Callable[[dict], None]] = []


def subscribe(fn: Callable[[dict], None]) -> Callable[[], None]:
    _subscribers.append(fn)
    return lambda: _subscribers.remove(fn) if fn in _subscribers else None


def _fanout(payload: dict) -> None:
    for fn in list(_subscribers):
        try:
            fn(payload)
        except Exception:
            log.exception("notification subscriber failed")


def get_setting(db: Session, key: str, default=""):
    row = db.query(ShopSetting).filter(ShopSetting.key == key).first()
    return row.value if row else default


def set_setting(db: Session, key: str, value: str):
    row = db.query(ShopSetting).filter(ShopSetting.key == key).first()
    if row:
        row.value = value
    else:
        db.add(ShopSetting(key=key, value=value))


def sales_phones(db: Session) -> list[str]:
    raw = get_setting(db, "sales_phones", "[]")
    try:
        data = json.loads(raw) if raw else []
    except json.JSONDecodeError:
        data = []
    if isinstance(data, str):
        data = [data]
    out = []
    for p in data if isinstance(data, list) else []:
        s = str(p).strip()
        if s:
            out.append(s)
    return out


def _fa_num(n) -> str:
    return f"{int(n or 0):,}".replace(",", "٬")


def _staff_alert(row_id: int, title: str, body: str, entity_type: str, entity_id, extra_phones: list[str]) -> None:
    path = {"order": f"/orders/{entity_id}", "quote": f"/quotes/{entity_id}",
            "ticket": f"/tickets/{entity_id}", "consultation": "/consultations"}.get(entity_type, "/")
    notif_client.send(
        "staff_alert",
        data={"title": title, "body": body, "admin_url": notif_client.admin_url(path)},
        idempotency_key=f"bell:{row_id}:staff_alert",
        staff=True, extra_staff_phones=extra_phones,
    )


def create_admin_notification(
    db: Session,
    *,
    kind: str,
    title: str,
    body: str = "",
    entity_type: str = "order",
    entity_id: str | int = "",
    sms_message: str | None = None,
    mail_subject: str | None = None,
    mail_body: str | None = None,
    mail_to: str | None = None,
    staff_event: str | None = None,
    staff_data: dict | None = None,
) -> AdminNotification:
    """Admin bell row + staff delivery through the notifications service.

    staff_event set: that event goes to staff recipients (and the sales phones).
    Otherwise, when sms_message is given, a generic staff_alert is sent (the old
    sales-phone SMS behaviour, now via notifications instead of devlog).
    """
    row = AdminNotification(
        kind=kind,
        title=title,
        body=body or "",
        entity_type=entity_type,
        entity_id=str(entity_id or ""),
    )
    db.add(row)
    db.flush()
    payload = {
        "id": row.id,
        "kind": kind,
        "title": title,
        "body": body or "",
        "entity_type": entity_type,
        "entity_id": str(entity_id or ""),
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }
    phones = sales_phones(db)
    try:
        if staff_event:
            notif_client.send(staff_event, data=staff_data or {}, idempotency_key=f"bell:{row.id}:{staff_event}",
                              staff=True, extra_staff_phones=phones)
        elif sms_message:
            _staff_alert(row.id, title, body or "", entity_type, entity_id, phones)
        if mail_to and mail_subject:
            notif_client.send("staff_alert", data={"title": mail_subject, "body": mail_body or ""},
                              idempotency_key=f"bell:{row.id}:mail", to=[("email", mail_to)])
    except Exception:
        log.exception("notification enqueue failed")
    _fanout(payload)
    return row


def notify_new_order(db: Session, order) -> None:
    title = f"سفارش جدید #{order.id}"
    total = _fa_num(order.total_toman)
    body = f"مبلغ {total} تومان — در انتظار پذیرش"
    create_admin_notification(
        db,
        kind="new_order",
        title=title,
        body=body,
        entity_type="order",
        entity_id=order.id,
        sms_message=f"{title}. {body}",
        staff_event="staff_new_order",
        staff_data={"order_id": order.id, "total": total, "customer_name": _buyer_name(order),
                    "admin_url": notif_client.admin_url(f"/orders/{order.id}")},
    )
    # Customer: "order placed" (fires once the order is paid, like the admin alert).
    notif_client.send(
        "order_placed",
        data={"order_id": order.id, "total": total, "tracking_code": order.tracking_code or f"{ORDER_CODE_PREFIX}-{order.id:06d}",
              "order_url": notif_client.public_url(f"/account/orders/{order.id}")},
        idempotency_key=f"order:{order.id}:placed",
        user_id=order.user_id,
    )


def _buyer_name(order) -> str:
    try:
        b = json.loads(getattr(order, "buyer_json", "") or "{}")
    except (TypeError, ValueError):
        b = {}
    if isinstance(b, dict):
        for k in ("full_name", "name", "company_name"):
            if b.get(k):
                return str(b[k])
    return ""


def notify_order_status(order, from_status: str, to_status: str, note: str = "", history_id: int | None = None) -> None:
    """Customer: order status changed (call after commit)."""
    from app.lifecycle import label as status_label
    notif_client.send(
        "order_status",
        data={"order_id": order.id, "status": to_status, "status_fa": status_label(to_status),
              "tracking_code": order.tracking_code or "", "note": note or "",
              "order_url": notif_client.public_url(f"/account/orders/{order.id}")},
        idempotency_key=f"order:{order.id}:status:{history_id or ''}:{from_status}->{to_status}",
        user_id=order.user_id,
    )


def notify_new_consultation(db: Session, consult) -> None:
    from app.guest.consult_types import describe, label_for
    try:
        details = json.loads(consult.details_json or "{}")
    except ValueError:
        details = {}
    lines = [f"{d['label_fa']}: {d['value_fa']}" for d in describe(consult.project_type, details)]
    try:
        pkg = json.loads(consult.package_snapshot_json or "{}")
    except ValueError:
        pkg = {}
    items = pkg.get("items") if isinstance(pkg, dict) else None
    if isinstance(items, list) and items:
        lines.append("بسته انتخابی: " + "، ".join(
            f"{(it.get('name_fa') or it.get('sku') or '').strip()} ×{it.get('qty', 1)}" for it in items[:20] if isinstance(it, dict)))
    ptype = label_for(consult.project_type)
    title = f"درخواست مشاوره جدید #{consult.id}"
    create_admin_notification(
        db,
        kind="new_consultation",
        title=title,
        body=f"{consult.contact_name or ''} — {ptype}".strip(" —"),
        entity_type="consultation",
        entity_id=consult.id,
        staff_event="staff_new_consult",
        staff_data={
            "consult_id": consult.id, "contact_name": consult.contact_name or "—", "phone": consult.phone or "—",
            "email": consult.email or "—", "project_type_fa": ptype, "section": consult.section_slug or "—",
            "visit_date": consult.preferred_visit_jalali or "—", "details": "\n".join(lines) or "—",
            "note": consult.note_fa or "—", "admin_url": notif_client.admin_url("/consultations"),
        },
    )
    notif_client.send(
        "consult_received",
        data={"consult_id": consult.id, "contact_name": consult.contact_name or "مشتری گرامی",
              "project_type_fa": ptype, "consult_url": notif_client.public_url("/account/consultations")},
        idempotency_key=f"consult:{consult.id}:received",
        to=[("email", (consult.email or "").strip()), ("sms", (consult.phone or "").strip())],
    )


def notify_quote_sent(db: Session, quote, consult) -> None:
    """Customer: quote ready, to the consultation's own phone/email (no invented addresses)."""
    phone = (getattr(consult, "phone", None) or "").strip()
    email = (getattr(consult, "email", None) or "").strip()
    notif_client.send(
        "quote_sent",
        data={"quote_number": quote.quote_number, "version": quote.version, "consult_id": quote.consultation_id,
              "quote_url": notif_client.public_url(f"/account/quotes/{quote.id}")},
        idempotency_key=f"quote:{quote.id}:v{quote.version}:sent",
        to=[("email", email), ("sms", phone)],
    )


def notify_quote_customer_action(db: Session, quote, kind: str, title: str, body: str) -> None:
    create_admin_notification(
        db,
        kind=kind,
        title=title,
        body=body,
        entity_type="quote",
        entity_id=quote.id,
        sms_message=f"{title}. {body}",
    )


def notify_new_ticket(db: Session, ticket, first_message: str = "") -> None:
    from app.tickets import CATEGORIES
    title = f"تیکت جدید #{ticket.id}"
    body = (ticket.subject or "بدون موضوع")[:160]
    create_admin_notification(
        db,
        kind="new_ticket",
        title=title,
        body=body,
        entity_type="ticket",
        entity_id=ticket.id,
        sms_message=f"{title}. {body}",
        staff_event="staff_new_ticket",
        staff_data={"ticket_id": ticket.id, "subject": ticket.subject or "", "category_fa": CATEGORIES.get(ticket.category, ticket.category),
                    "excerpt": (first_message or "")[:600], "admin_url": notif_client.admin_url(f"/tickets/{ticket.id}")},
    )
    notif_client.send(
        "ticket_created",
        data={"ticket_id": ticket.id, "subject": ticket.subject or "",
              "ticket_url": notif_client.public_url(f"/account/support/{ticket.id}")},
        idempotency_key=f"ticket:{ticket.id}:created",
        user_id=ticket.user_id,
    )


def notify_ticket_customer_reply(db: Session, ticket) -> None:
    title = f"پاسخ مشتری در تیکت #{ticket.id}"
    body = (ticket.subject or "")[:160]
    create_admin_notification(
        db,
        kind="ticket_reply",
        title=title,
        body=body,
        entity_type="ticket",
        entity_id=ticket.id,
        sms_message=f"{title}. {body}",
    )


def notify_ticket_admin_reply(ticket, message_id: int, reply: str, status_fa: str) -> None:
    """Customer: support answered the ticket (call after commit)."""
    notif_client.send(
        "ticket_replied",
        data={"ticket_id": ticket.id, "subject": ticket.subject or "", "reply_excerpt": (reply or "")[:1200],
              "status_fa": status_fa, "ticket_url": notif_client.public_url(f"/account/support/{ticket.id}")},
        idempotency_key=f"ticket:{ticket.id}:reply:{message_id}",
        user_id=ticket.user_id,
    )
