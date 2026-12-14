"""Marketplace notifications service. Internal only: every route except /health is
under /internal/ and needs X-Internal-Token (INTERNAL_API_TOKEN). The gateway has
no /api/notifications location, so nothing here is reachable from outside."""
from __future__ import annotations

import os as _os

import json
import logging
from datetime import datetime, timedelta, timezone

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Query
from pydantic import BaseModel, Field
from typing import Literal
from sqlalchemy.orm import Session, joinedload

from app import outbox, providers, templates
from app.api_docs import docs_kwargs
from app.config import settings
from app.db import SessionLocal, get_db
from app.internal_auth import install as install_internal_guard
from app.models import Message, StaffRecipient, Template

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

app = FastAPI(title=f"{_os.environ.get('BRAND_NAME', 'Marketplace')} Notifications Service", version="1.0.0", **docs_kwargs())
install_internal_guard(app)


@app.get("/health")
def health():
    return {"status": "ok", "service": "notifications"}


# ---------------------------------------------------------------- send

class Target(BaseModel):
    channel: str
    address: str


class SendIn(BaseModel):
    event: str
    data: dict = Field(default_factory=dict)
    to: list[Target] = Field(default_factory=list)
    user_id: int | None = None
    user_realm: Literal["customer", "creator", "seller", "admin"] = "customer"
    channels: list[str] | None = None
    staff: bool = False
    extra_staff_phones: list[str] = Field(default_factory=list)
    extra_staff_emails: list[str] = Field(default_factory=list)
    idempotency_key: str | None = Field(default=None, max_length=160)
    priority: int = 0
    expires_in_sec: int | None = Field(default=None, ge=30, le=7 * 86400)
    sensitive: bool = False


def _deliver_now(ids: list[int]) -> None:
    db = SessionLocal()
    try:
        for mid in ids:
            outbox.process_one(db, mid)
    finally:
        db.close()


def _msg_brief(m: Message) -> dict:
    return {"id": m.id, "channel": m.channel, "recipient": m.recipient, "user_realm": m.user_realm, "status": m.status}


@app.post("/internal/send")
def send(body: SendIn, background: BackgroundTasks, db: Session = Depends(get_db)):
    if body.event not in templates.EVENTS:
        raise HTTPException(422, f"unknown event {body.event}")
    msgs, dup = outbox.enqueue(
        db, event=body.event, data=body.data, to=[(t.channel, t.address) for t in body.to],
        user_id=body.user_id, user_realm=body.user_realm, channels=body.channels, staff=body.staff,
        extra_staff_phones=body.extra_staff_phones, extra_staff_emails=body.extra_staff_emails,
        idempotency_key=body.idempotency_key, priority=body.priority,
        expires_in_sec=body.expires_in_sec, sensitive=body.sensitive,
    )
    queued = [m.id for m in msgs if m.status == "queued"]
    if body.priority > 0 and queued:
        background.add_task(_deliver_now, queued)
    return {"ok": True, "messages": [_msg_brief(m) for m in msgs], "deduplicated": dup}


# ---------------------------------------------------------------- admin (proxied by orders, admin-only there)

def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def _msg_out(m: Message, *, full: bool = False) -> dict:
    d = {
        "id": m.id, "event": m.event, "event_fa": templates.EVENTS.get(m.event, {}).get("label", m.event),
        "channel": m.channel, "audience": m.audience, "recipient": m.recipient, "user_realm": m.user_realm,
        "resolved_to": m.resolved_to,
        "subject": m.subject, "status": m.status, "attempts": m.attempts, "max_attempts": m.max_attempts,
        "provider": m.provider, "last_error": m.last_error, "created_at": _iso(m.created_at),
        "sent_at": _iso(m.sent_at), "next_attempt_at": _iso(m.next_attempt_at) if m.status in ("queued", "failed") else None,
    }
    if full:
        try:
            data = json.loads(m.data_json or "{}")
        except ValueError:
            data = {}
        if m.sensitive and "code" in data:
            data["code"] = outbox.REDACTED
        d["data"] = data
        d["attempts_log"] = [
            {"attempt_no": a.attempt_no, "provider": a.provider, "ok": a.ok, "error": a.error,
             "duration_ms": a.duration_ms, "created_at": _iso(a.created_at)}
            for a in m.attempts_log
        ]
    return d


@app.get("/internal/admin/status")
def admin_status(db: Session = Depends(get_db)):
    counts = {}
    for st in ("queued", "sending", "failed", "dead", "sent", "skipped", "expired"):
        counts[st] = db.query(Message).filter(Message.status == st).count()
    return {"providers": providers.status(), "counts": counts}


@app.get("/internal/admin/messages")
def admin_messages(
    status: str | None = None, event: str | None = None, channel: str | None = None,
    q: str | None = None, before_id: int | None = None, limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    qry = db.query(Message)
    if status:
        qry = qry.filter(Message.status == status)
    if event:
        qry = qry.filter(Message.event == event)
    if channel:
        qry = qry.filter(Message.channel == channel)
    if q:
        like = f"%{q.strip()}%"
        qry = qry.filter((Message.recipient.ilike(like)) | (Message.resolved_to.ilike(like)) | (Message.subject.ilike(like)))
    if before_id:
        qry = qry.filter(Message.id < before_id)
    rows = qry.order_by(Message.id.desc()).limit(limit + 1).all()
    more = len(rows) > limit
    rows = rows[:limit]
    return {"items": [_msg_out(m) for m in rows], "next_before_id": rows[-1].id if more and rows else None}


@app.get("/internal/admin/messages/{message_id}")
def admin_message(message_id: int, db: Session = Depends(get_db)):
    m = db.query(Message).options(joinedload(Message.attempts_log)).filter(Message.id == message_id).first()
    if not m:
        raise HTTPException(404, "not found")
    return _msg_out(m, full=True)


@app.post("/internal/admin/messages/{message_id}/retry")
def admin_retry(message_id: int, background: BackgroundTasks, db: Session = Depends(get_db)):
    m = db.get(Message, message_id)
    if not m:
        raise HTTPException(404, "not found")
    if m.sensitive:
        raise HTTPException(409, {"message_fa": "کدهای یک‌بارمصرف دوباره ارسال نمی‌شوند؛ کاربر باید کد جدید بگیرد.", "code": "otp_no_retry"})
    if m.status not in ("failed", "dead"):
        raise HTTPException(409, {"message_fa": "فقط پیام‌های ناموفق دوباره ارسال می‌شوند.", "code": "not_failed"})
    m.status = "queued"
    m.attempts = 0
    m.next_attempt_at = outbox.now()
    m.last_error = ""
    db.commit()
    background.add_task(_deliver_now, [m.id])
    return _msg_out(m)


class ExpireStaleIn(BaseModel):
    older_than_hours: int = Field(default=24, ge=1, le=24 * 365)
    statuses: list[str] = Field(default_factory=lambda: ["dead", "skipped", "failed"])
    dry_run: bool = True


@app.post("/internal/admin/messages/expire-stale")
def admin_expire_stale(body: ExpireStaleIn, db: Session = Depends(get_db)):
    allowed = {"dead", "skipped", "failed"}
    statuses = list(dict.fromkeys(s for s in body.statuses if s in allowed))
    if not statuses:
        raise HTTPException(422, {"message_fa": "حداقل یک وضعیت معتبر انتخاب کنید", "code": "bad_statuses"})
    cutoff = datetime.now(timezone.utc) - timedelta(hours=body.older_than_hours)
    query = (db.query(Message).filter(Message.status.in_(statuses), Message.created_at < cutoff)
             .order_by(Message.id).limit(5000))
    rows = query.all()
    count = len(rows)
    if body.dry_run:
        return {"dry_run": True, "count": count, "older_than_hours": body.older_than_hours, "statuses": statuses}
    for row in rows:
        row.status = "expired"
        row.last_error = "پاک‌سازی پس از فعال‌سازی ارسال"
        row.locked_at = None
    db.commit()
    return {"dry_run": False, "count": len(rows), "older_than_hours": body.older_than_hours, "statuses": statuses}


class TestIn(BaseModel):
    channel: str
    address: str
    event: str = "test"
    message: str = ""


def _sample_data(event: str, message: str) -> dict:
    sample = {
        "code": "123456", "ttl_min": 5, "order_id": 1001, "total": "۱٬۲۵۰٬۰۰۰", "tracking_code": f"{settings.order_code_prefix}-001001",
        "status_fa": "ارسال‌شده", "note": "", "order_url": "", "customer_name": "مشتری آزمایشی",
        "consult_id": 501, "contact_name": "مشتری آزمایشی", "project_type_fa": "استعلام کالا", "consult_url": "",
        "quote_number": f"{settings.quote_code_prefix}-0501-1", "version": 1, "quote_url": "", "ticket_id": 77, "subject": "پیام آزمایشی",
        "reply_excerpt": "این یک پاسخ آزمایشی است.", "ticket_url": "", "phone": "09120000000",
        "email": "test@example.com", "section": "—", "visit_date": "—", "details": "متراژ: ۱۲۰ متر\nتعداد اتاق: ۳",
        "category_fa": "فنی", "excerpt": "متن آزمایشی", "admin_url": "", "title": "اعلان آزمایشی",
        "body": "این یک اعلان آزمایشی است.", "message": message or "",
    }
    return sample


@app.post("/internal/admin/test")
def admin_test(body: TestIn, background: BackgroundTasks, db: Session = Depends(get_db)):
    if body.channel not in templates.CHANNELS:
        raise HTTPException(422, {"message_fa": "کانال نامعتبر است", "code": "bad_channel"})
    if body.event not in templates.EVENTS:
        raise HTTPException(422, {"message_fa": "رویداد نامعتبر است", "code": "bad_event"})
    addr = outbox.normalize_address(body.channel, body.address)
    if not addr:
        raise HTTPException(422, {"message_fa": "نشانی گیرنده معتبر نیست", "code": "bad_address"})
    m = Message(
        event=body.event, channel=body.channel, audience="test", recipient=addr,
        data_json=json.dumps(_sample_data(body.event, body.message), ensure_ascii=False),
        status="queued", priority=1, max_attempts=1, next_attempt_at=outbox.now(),
    )
    db.add(m)
    db.commit()
    # A test ignores the template on/off switch (see outbox.deliver), so a disabled template can be previewed.
    if not outbox.claim(db, m.id):
        raise HTTPException(409, "busy")
    outbox.deliver(db, m.id)
    db.refresh(m)
    return _msg_out(m, full=True)


class PreviewIn(BaseModel):
    channel: str
    subject: str = ""
    body_text: str = ""
    body_html: str = ""


@app.post("/internal/admin/templates/{event}/preview")
def admin_preview(event: str, body: PreviewIn):
    if event not in templates.EVENTS or body.channel not in templates.CHANNELS:
        raise HTTPException(404, "not found")
    data = {"shop_name": templates.settings.shop_name_fa, "site_url": templates.settings.public_base_url,
            **_sample_data(event, "")}
    html = templates.wrap_html(templates._sub(body.body_html, data, escape=True), data) if body.channel == "email" and body.body_html.strip() else ""
    return {"subject": templates._sub(body.subject, data, escape=False), "text": templates._sub(body.body_text, data, escape=False), "html": html}


@app.get("/internal/admin/templates")
def admin_templates(db: Session = Depends(get_db)):
    out = []
    for ev, meta in templates.EVENTS.items():
        for ch in templates.CHANNELS:
            t = templates.get_template(db, ev, ch)
            t.update({"label": meta["label"], "audience": meta["audience"], "vars": meta["vars"]})
            out.append(t)
    return {"items": out}


class TemplateIn(BaseModel):
    enabled: bool = True
    subject: str = Field(default="", max_length=250)
    body_text: str = Field(default="", max_length=8000)
    body_html: str = Field(default="", max_length=30000)
    updated_by: str = ""


@app.put("/internal/admin/templates/{event}/{channel}")
def admin_template_put(event: str, channel: str, body: TemplateIn, db: Session = Depends(get_db)):
    if event not in templates.EVENTS or channel not in templates.CHANNELS:
        raise HTTPException(404, "not found")
    if not body.body_text.strip():
        raise HTTPException(422, {"message_fa": "متن ساده پیام نمی‌تواند خالی باشد", "code": "empty_text"})
    if channel == "email" and not body.subject.strip():
        raise HTTPException(422, {"message_fa": "موضوع ایمیل را وارد کنید", "code": "empty_subject"})
    row = db.query(Template).filter(Template.event == event, Template.channel == channel).first()
    if not row:
        row = Template(event=event, channel=channel)
        db.add(row)
    row.enabled = body.enabled
    row.subject = body.subject
    row.body_text = body.body_text
    row.body_html = body.body_html if channel == "email" else ""
    row.updated_by = body.updated_by[:255]
    db.commit()
    return templates.get_template(db, event, channel)


@app.delete("/internal/admin/templates/{event}/{channel}")
def admin_template_reset(event: str, channel: str, db: Session = Depends(get_db)):
    if event not in templates.EVENTS or channel not in templates.CHANNELS:
        raise HTTPException(404, "not found")
    db.query(Template).filter(Template.event == event, Template.channel == channel).delete()
    db.commit()
    return templates.get_template(db, event, channel)


class RecipientIn(BaseModel):
    channel: str
    address: str
    label: str = Field(default="", max_length=128)
    events: list[str] = Field(default_factory=lambda: ["*"])
    enabled: bool = True


def _rcpt_out(r: StaffRecipient) -> dict:
    return {"id": r.id, "channel": r.channel, "address": r.address, "label": r.label,
            "events": [e for e in (r.events or "*").split(",") if e], "enabled": r.enabled,
            "created_at": _iso(r.created_at)}


def _clean_events(evs: list[str]) -> str:
    staff_events = {k for k, v in templates.EVENTS.items() if v["audience"] == "staff"}
    vals = [e for e in evs if e == "*" or e in staff_events]
    return "*" if not vals or "*" in vals else ",".join(dict.fromkeys(vals))


@app.get("/internal/admin/recipients")
def admin_recipients(db: Session = Depends(get_db)):
    staff_events = [{"event": k, "label": v["label"]} for k, v in templates.EVENTS.items() if v["audience"] == "staff"]
    rows = db.query(StaffRecipient).order_by(StaffRecipient.channel, StaffRecipient.id).all()
    return {"items": [_rcpt_out(r) for r in rows], "staff_events": staff_events}


@app.post("/internal/admin/recipients")
def admin_recipient_add(body: RecipientIn, db: Session = Depends(get_db)):
    if body.channel not in templates.CHANNELS:
        raise HTTPException(422, {"message_fa": "کانال نامعتبر است", "code": "bad_channel"})
    addr = outbox.normalize_address(body.channel, body.address)
    if not addr:
        raise HTTPException(422, {"message_fa": "ایمیل یا شماره معتبر نیست", "code": "bad_address"})
    if db.query(StaffRecipient).filter(StaffRecipient.channel == body.channel, StaffRecipient.address == addr).first():
        raise HTTPException(409, {"message_fa": "این گیرنده قبلاً ثبت شده است", "code": "duplicate"})
    r = StaffRecipient(channel=body.channel, address=addr, label=body.label.strip(),
                       events=_clean_events(body.events), enabled=body.enabled)
    db.add(r)
    db.commit()
    return _rcpt_out(r)


class RecipientPatch(BaseModel):
    label: str | None = None
    events: list[str] | None = None
    enabled: bool | None = None


@app.patch("/internal/admin/recipients/{rid}")
def admin_recipient_patch(rid: int, body: RecipientPatch, db: Session = Depends(get_db)):
    r = db.get(StaffRecipient, rid)
    if not r:
        raise HTTPException(404, "not found")
    if body.label is not None:
        r.label = body.label.strip()[:128]
    if body.events is not None:
        r.events = _clean_events(body.events)
    if body.enabled is not None:
        r.enabled = body.enabled
    db.commit()
    return _rcpt_out(r)


@app.delete("/internal/admin/recipients/{rid}")
def admin_recipient_delete(rid: int, db: Session = Depends(get_db)):
    r = db.get(StaffRecipient, rid)
    if not r:
        raise HTTPException(404, "not found")
    db.delete(r)
    db.commit()
    return {"ok": True}


@app.get("/internal/admin/events")
def admin_events():
    return {"items": [{"event": k, **v} for k, v in templates.EVENTS.items()]}
