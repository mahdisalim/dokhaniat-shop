"""Customer and admin support tickets."""
from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from sqlalchemy.orm import Session, joinedload

from app.db import get_db
from app.models import SupportTicket, SupportTicketMessage
from app.security import get_auth_payload, require_admin
from app import ratelimit
from app.notify import notify_new_ticket, notify_ticket_admin_reply, notify_ticket_customer_reply

router = APIRouter(tags=["tickets"])

CATEGORIES = {
    "order": "سفارش",
    "technical": "فنی و نصب",
    "warranty": "گارانتی",
    "finance": "مالی",
    "other": "سایر",
}
STATUSES = ("open", "answered", "closed")
STATUS_FA = {"open": "باز", "answered": "پاسخ داده شد", "closed": "بسته شد"}
MAX_SUBJECT = 200
MAX_BODY = 8000
MAX_ATTACH_BYTES = 8 * 1024 * 1024
ATTACH_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".pdf"}
ATT_SNIFF = {
    b"\x89PNG\r\n\x1a\n": ".png",
    b"\xff\xd8\xff": ".jpg",
    b"%PDF": ".pdf",
}


def _now():
    return datetime.now(timezone.utc)


def _uid(payload: dict) -> int:
    try:
        return int(payload.get("sub"))
    except (TypeError, ValueError):
        raise HTTPException(401, detail={"message_fa": "ورود لازم است", "code": "auth_required"})


def _media_root() -> Path:
    return Path(os.environ.get("ORDERS_MEDIA_ROOT") or os.environ.get("MEDIA_ROOT") or "/data/media")


def _sniff(data: bytes, ext: str) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return ".gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    if data.startswith(b"%PDF"):
        return ".pdf"
    return None


async def _save_attachment(file: UploadFile | None, ticket_id: int) -> tuple[str | None, str | None]:
    if file is None or not (file.filename or "").strip():
        return None, None
    ext = (Path(file.filename or "").suffix or "").lower()
    if ext not in ATTACH_EXT:
        raise HTTPException(422, detail={"message_fa": "فرمت پیوست مجاز نیست (تصویر یا PDF).", "code": "bad_attachment"})
    data = await file.read()
    if not data:
        raise HTTPException(422, detail={"message_fa": "فایل پیوست خالی است", "code": "empty_attachment"})
    if len(data) > MAX_ATTACH_BYTES:
        raise HTTPException(413, detail={"message_fa": "حجم پیوست بیش از ۸ مگابایت است", "code": "attachment_too_large"})
    sniffed = _sniff(data, ext)
    if not sniffed or sniffed != ext and not (ext == ".jpeg" and sniffed == ".jpg"):
        raise HTTPException(422, detail={"message_fa": "محتوای پیوست معتبر نیست", "code": "bad_attachment"})
    root = _media_root() / "tickets" / str(ticket_id)
    root.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex[:12]}{sniffed}"
    dest = root / name
    dest.write_bytes(data)
    # keep original filename for display only (basename)
    display = Path(file.filename).name[:255]
    return f"/media/tickets/{ticket_id}/{name}", display


def _msg_out(m: SupportTicketMessage) -> dict:
    return {
        "id": m.id,
        "author_role": m.author_role,
        "body": m.body,
        "attachment_path": m.attachment_path,
        "attachment_name": m.attachment_name,
        "created_at": m.created_at.isoformat() if m.created_at else None,
    }


def _ticket_out(t: SupportTicket, *, with_messages: bool = False) -> dict:
    msgs = list(t.messages or [])
    last = msgs[-1] if msgs else None
    out = {
        "id": t.id,
        "subject": t.subject,
        "category": t.category,
        "category_fa": CATEGORIES.get(t.category, t.category),
        "status": t.status,
        "created_at": t.created_at.isoformat() if t.created_at else None,
        "updated_at": t.updated_at.isoformat() if t.updated_at else None,
        "message_count": len(msgs),
        "last_preview": (last.body or "")[:140] if last else "",
    }
    if with_messages:
        out["messages"] = [_msg_out(m) for m in msgs]
        out["user_id"] = t.user_id
    return out


@router.get("/tickets/categories")
def ticket_categories():
    return [{"id": k, "name_fa": v} for k, v in CATEGORIES.items()]


@router.get("/tickets")
def list_my_tickets(db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload)):
    uid = _uid(payload)
    rows = (
        db.query(SupportTicket)
        .options(joinedload(SupportTicket.messages))
        .filter(SupportTicket.user_id == uid)
        .order_by(SupportTicket.updated_at.desc())
        .all()
    )
    return {"items": [_ticket_out(t) for t in rows]}


@router.get("/tickets/{ticket_id}")
def get_my_ticket(ticket_id: int, db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload)):
    uid = _uid(payload)
    t = (
        db.query(SupportTicket)
        .options(joinedload(SupportTicket.messages))
        .filter(SupportTicket.id == ticket_id, SupportTicket.user_id == uid)
        .first()
    )
    if not t:
        raise HTTPException(404, detail={"message_fa": "تیکت پیدا نشد", "code": "not_found"})
    return _ticket_out(t, with_messages=True)


@router.post("/tickets")
async def create_ticket(
    request: Request,
    subject: str = Form(...),
    category: str = Form("other"),
    message: str = Form(...),
    attachment: UploadFile | None = File(default=None),
    db: Session = Depends(get_db),
    payload: dict = Depends(get_auth_payload),
):
    uid = _uid(payload)
    ratelimit.hit("ticket", "ip", ratelimit.current_ip())
    ratelimit.hit("ticket", "user", str(uid))
    subject = (subject or "").strip()
    body = (message or "").strip()
    cat = (category or "other").strip()
    if cat not in CATEGORIES:
        cat = "other"
    if not subject or len(subject) > MAX_SUBJECT:
        raise HTTPException(422, detail={"message_fa": "موضوع تیکت را وارد کنید (حداکثر ۲۰۰ حرف).", "code": "bad_subject"})
    if not body or len(body) > MAX_BODY:
        raise HTTPException(422, detail={"message_fa": "متن پیام را وارد کنید.", "code": "bad_message"})
    ticket = SupportTicket(user_id=uid, subject=subject, category=cat, status="open", updated_at=_now())
    db.add(ticket)
    db.flush()
    path, aname = await _save_attachment(attachment, ticket.id)
    db.add(SupportTicketMessage(
        ticket_id=ticket.id, author_user_id=uid, author_role="customer",
        body=body, attachment_path=path, attachment_name=aname,
    ))
    notify_new_ticket(db, ticket, first_message=body)
    db.commit()
    t = db.query(SupportTicket).options(joinedload(SupportTicket.messages)).filter(SupportTicket.id == ticket.id).first()
    return _ticket_out(t, with_messages=True)


@router.post("/tickets/{ticket_id}/replies")
async def reply_my_ticket(
    ticket_id: int,
    message: str = Form(...),
    attachment: UploadFile | None = File(default=None),
    db: Session = Depends(get_db),
    payload: dict = Depends(get_auth_payload),
):
    uid = _uid(payload)
    t = (
        db.query(SupportTicket)
        .options(joinedload(SupportTicket.messages))
        .filter(SupportTicket.id == ticket_id, SupportTicket.user_id == uid)
        .first()
    )
    if not t:
        raise HTTPException(404, detail={"message_fa": "تیکت پیدا نشد", "code": "not_found"})
    if t.status == "closed":
        raise HTTPException(400, detail={"message_fa": "این تیکت بسته شده است.", "code": "ticket_closed"})
    body = (message or "").strip()
    if not body or len(body) > MAX_BODY:
        raise HTTPException(422, detail={"message_fa": "متن پیام را وارد کنید.", "code": "bad_message"})
    path, aname = await _save_attachment(attachment, t.id)
    db.add(SupportTicketMessage(
        ticket_id=t.id, author_user_id=uid, author_role="customer",
        body=body, attachment_path=path, attachment_name=aname,
    ))
    t.status = "open"
    t.updated_at = _now()
    notify_ticket_customer_reply(db, t)
    db.commit()
    t = db.query(SupportTicket).options(joinedload(SupportTicket.messages)).filter(SupportTicket.id == ticket_id).first()
    return _ticket_out(t, with_messages=True)


# ----- admin -----

@router.get("/admin/tickets")
def admin_list_tickets(
    status: str | None = None,
    q: str | None = None,
    db: Session = Depends(get_db),
    _: dict = Depends(require_admin),
):
    query = db.query(SupportTicket).options(joinedload(SupportTicket.messages))
    if status in STATUSES:
        query = query.filter(SupportTicket.status == status)
    if q and q.strip():
        like = f"%{q.strip()}%"
        query = query.filter(SupportTicket.subject.ilike(like))
    rows = query.order_by(SupportTicket.updated_at.desc()).limit(200).all()
    return {"items": [_ticket_out(t) for t in rows], "counts": {
        "open": db.query(SupportTicket).filter(SupportTicket.status == "open").count(),
        "answered": db.query(SupportTicket).filter(SupportTicket.status == "answered").count(),
        "closed": db.query(SupportTicket).filter(SupportTicket.status == "closed").count(),
    }}


@router.get("/admin/tickets/{ticket_id}")
def admin_get_ticket(ticket_id: int, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    t = db.query(SupportTicket).options(joinedload(SupportTicket.messages)).filter(SupportTicket.id == ticket_id).first()
    if not t:
        raise HTTPException(404, detail={"message_fa": "تیکت پیدا نشد", "code": "not_found"})
    return _ticket_out(t, with_messages=True)


@router.post("/admin/tickets/{ticket_id}/replies")
async def admin_reply_ticket(
    ticket_id: int,
    message: str = Form(...),
    status: str | None = Form(default=None),
    attachment: UploadFile | None = File(default=None),
    db: Session = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    t = db.query(SupportTicket).options(joinedload(SupportTicket.messages)).filter(SupportTicket.id == ticket_id).first()
    if not t:
        raise HTTPException(404, detail={"message_fa": "تیکت پیدا نشد", "code": "not_found"})
    body = (message or "").strip()
    if not body or len(body) > MAX_BODY:
        raise HTTPException(422, detail={"message_fa": "متن پاسخ را وارد کنید.", "code": "bad_message"})
    path, aname = await _save_attachment(attachment, t.id)
    reply_row = SupportTicketMessage(
        ticket_id=t.id,
        author_user_id=int(admin.get("sub") or 0),
        author_role="admin",
        body=body,
        attachment_path=path,
        attachment_name=aname,
    )
    db.add(reply_row)
    new_status = (status or "answered").strip()
    if new_status not in STATUSES:
        new_status = "answered"
    t.status = new_status
    t.updated_at = _now()
    db.commit()
    notify_ticket_admin_reply(t, reply_row.id, body, STATUS_FA.get(new_status, new_status))
    t = db.query(SupportTicket).options(joinedload(SupportTicket.messages)).filter(SupportTicket.id == ticket_id).first()
    return _ticket_out(t, with_messages=True)


@router.patch("/admin/tickets/{ticket_id}")
def admin_set_status(ticket_id: int, payload: dict, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    t = db.query(SupportTicket).filter(SupportTicket.id == ticket_id).first()
    if not t:
        raise HTTPException(404, detail={"message_fa": "تیکت پیدا نشد", "code": "not_found"})
    status = str((payload or {}).get("status") or "").strip()
    if status not in STATUSES:
        raise HTTPException(422, detail={"message_fa": "وضعیت نامعتبر است", "code": "bad_status"})
    t.status = status
    t.updated_at = _now()
    db.commit()
    t = db.query(SupportTicket).options(joinedload(SupportTicket.messages)).filter(SupportTicket.id == ticket_id).first()
    return _ticket_out(t, with_messages=True)
