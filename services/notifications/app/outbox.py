"""Outbox: enqueue (idempotent), claim, deliver with retries/backoff, delivery log."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import or_, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import contacts, providers, templates
from app.config import settings
from app.models import DeliveryAttempt, Message, StaffRecipient
from app.providers import DeliveryError, OutMessage
from app.providers.kavenegar import event_template

log = logging.getLogger("marketplace.notifications")

# Seconds to wait before attempt n+1 (index = attempts already made).
BACKOFF = [30, 120, 600, 1800, 7200, 21600]
STALE_LOCK = timedelta(minutes=5)
REDACTED = "••••••"
FINAL = ("sent", "dead", "skipped", "expired")


def now() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


# Domains that never resolve on the public internet; sending there only produces bounces.
NON_PUBLIC_SUFFIXES = (".lan", ".local", ".localhost", ".localdomain", ".internal", ".intranet",
                       ".home", ".corp", ".test", ".invalid", ".example", ".onion")


def is_public_email(addr: str) -> bool:
    a = (addr or "").strip().lower()
    if "@" not in a:
        return False
    domain = a.rsplit("@", 1)[-1].rstrip(".")
    if "." not in domain or domain in ("localhost", "example.com", "example.org", "example.net"):
        return False
    return not any(domain.endswith(sfx) for sfx in NON_PUBLIC_SUFFIXES)


def _norm_email(s: str) -> str:
    s = (s or "").strip().lower()
    ok = "@" in s and "." in s.split("@")[-1] and len(s) <= 254 and is_public_email(s)
    return s if ok else ""


def _norm_phone(s: str) -> str:
    digits = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
    p = (s or "").translate(digits)
    for ch in " -()":
        p = p.replace(ch, "")
    if p.startswith("0098"):
        p = "+98" + p[4:]
    elif p.startswith("98") and len(p) == 12:
        p = "+" + p
    elif p.startswith("09") and len(p) == 11:
        p = "+98" + p[1:]
    ok = p.startswith("+") and p[1:].isdigit() and 10 <= len(p) <= 16
    return p if ok else ""


def normalize_address(channel: str, address: str) -> str:
    return _norm_email(address) if channel == "email" else _norm_phone(address)


def _idem(key: str | None, channel: str, recipient: str) -> str | None:
    if not key:
        return None
    full = f"{key}|{channel}|{recipient}"
    if len(full) <= 200:
        return full
    return "h:" + hashlib.sha256(full.encode()).hexdigest()


def staff_targets(db: Session, event: str, extra_phones: list[str] | None = None,
                  extra_emails: list[str] | None = None) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for r in db.query(StaffRecipient).filter(StaffRecipient.enabled.is_(True)).order_by(StaffRecipient.id).all():
        evs = {e.strip() for e in (r.events or "*").split(",") if e.strip()}
        if "*" in evs or event in evs:
            out.append((r.channel, r.address))
    for p in extra_phones or []:
        out.append(("sms", p))
    for e in extra_emails or []:
        out.append(("email", e))
    seen: set[tuple[str, str]] = set()
    uniq = []
    for ch, addr in out:
        n = normalize_address(ch, addr)
        if n and (ch, n) not in seen:
            seen.add((ch, n))
            uniq.append((ch, n))
    return uniq


def enqueue(
    db: Session,
    *,
    event: str,
    data: dict | None = None,
    to: list[tuple[str, str]] | None = None,
    user_id: int | None = None,
    user_realm: str = "customer",
    channels: list[str] | None = None,
    staff: bool = False,
    extra_staff_phones: list[str] | None = None,
    extra_staff_emails: list[str] | None = None,
    idempotency_key: str | None = None,
    priority: int = 0,
    expires_in_sec: int | None = None,
    sensitive: bool = False,
    audience: str | None = None,
) -> tuple[list[Message], int]:
    """Create outbox rows. Returns (messages, deduplicated_count)."""
    if event not in templates.EVENTS:
        raise ValueError(f"unknown event {event}")
    allowed = [c for c in (channels or list(templates.CHANNELS)) if c in templates.CHANNELS]
    targets: list[tuple[str, str]] = []
    for ch, addr in to or []:
        if ch in allowed:
            n = normalize_address(ch, addr)
            if n:
                targets.append((ch, n))
    if user_id:
        for ch in allowed:
            targets.append((ch, f"user:{int(user_id)}"))
    if staff:
        targets.extend((ch, a) for ch, a in staff_targets(db, event, extra_staff_phones, extra_staff_emails) if ch in allowed)
    aud = audience or templates.EVENTS[event]["audience"]
    payload = json.dumps(data or {}, ensure_ascii=False, default=str)
    expires = now() + timedelta(seconds=int(expires_in_sec)) if expires_in_sec else None
    created: list[Message] = []
    dup = 0
    seen: set[tuple[str, str]] = set()
    for ch, rcpt in targets:
        if (ch, rcpt) in seen:
            continue
        seen.add((ch, rcpt))
        # Preserve the historical customer key so queued/retried customer notifications
        # still deduplicate after the realm column is introduced. Other realms need a
        # namespace because their numeric user ids may overlap.
        idem_recipient = (
            f"{user_realm}|{rcpt}"
            if rcpt.startswith("user:") and user_realm != "customer"
            else rcpt
        )
        key = _idem(idempotency_key, ch, idem_recipient)
        if key and db.query(Message.id).filter(Message.idempotency_key == key).first():
            dup += 1
            continue
        enabled = templates.get_template(db, event, ch)["enabled"]
        provider_off = bool(enabled and sensitive and providers.provider_for(ch).name == "off")
        sms_disabled = ch == "sms" and not event.startswith("otp_") and not settings.notif_sms_non_otp_enabled
        sms_template_missing = (ch == "sms" and not event.startswith("otp_")
                                and settings.notif_sms_non_otp_enabled and event_template(event, data) is None)
        status = "skipped" if not enabled or provider_off or sms_disabled or sms_template_missing else "queued"
        last_error = ("non-otp sms disabled" if sms_disabled else "no sms template" if sms_template_missing
                      else "template disabled" if not enabled else "provider off" if provider_off else "")
        m = Message(
            idempotency_key=key, event=event, channel=ch, audience=aud, recipient=rcpt,
            user_id=int(rcpt[5:]) if rcpt.startswith("user:") else None,
            user_realm=user_realm if rcpt.startswith("user:") else "customer",
            data_json=payload, sensitive=bool(sensitive), priority=int(priority or 0),
            status=status,
            last_error=last_error,
            max_attempts=settings.max_attempts, next_attempt_at=now(), expires_at=expires,
        )
        if status == "skipped" and sensitive:
            _redact(m)
        db.add(m)
        try:
            db.commit()
        except IntegrityError:  # concurrent enqueue with the same key
            db.rollback()
            dup += 1
            continue
        created.append(m)
        if status == "skipped" and ch == "sms" and not event.startswith("otp_"):
            log.info("notification skipped id=%s event=%s channel=sms reason=%s", m.id, event, last_error)
    return created, dup


def claim(db: Session, message_id: int) -> bool:
    """Atomically take one due message (works on Postgres and SQLite)."""
    t = now()
    res = db.execute(
        update(Message)
        .where(Message.id == message_id)
        .where(or_(
            Message.status.in_(("queued", "failed")),
            (Message.status == "sending") & (Message.locked_at < t - STALE_LOCK),
        ))
        .values(status="sending", locked_at=t)
        .execution_options(synchronize_session=False)
    )
    db.commit()
    return res.rowcount == 1


def due_ids(db: Session, limit: int = 20) -> list[int]:
    t = now()
    rows = (
        db.query(Message.id)
        .filter(or_(
            (Message.status.in_(("queued", "failed"))) & (Message.next_attempt_at <= t),
            (Message.status == "sending") & (Message.locked_at < t - STALE_LOCK),
        ))
        .order_by(Message.priority.desc(), Message.next_attempt_at, Message.id)
        .limit(limit)
        .all()
    )
    return [r[0] for r in rows]


def _redact(m: Message) -> None:
    try:
        d = json.loads(m.data_json or "{}")
    except ValueError:
        d = {}
    if "code" in d:
        d["code"] = REDACTED
    m.data_json = json.dumps(d, ensure_ascii=False)


def _finish(m: Message, status: str, error: str = "") -> None:
    m.status = status
    m.last_error = error[:1000]
    m.locked_at = None
    if status in FINAL and m.sensitive:
        _redact(m)


def _resolve(m: Message, data: dict) -> str:
    """Address to deliver to, or "" when the user has no verified address on this channel."""
    if not m.recipient.startswith("user:"):
        return m.recipient
    info = contacts.user_contact(int(m.recipient[5:]), m.user_realm)
    if not info or not info.get("is_active", True):
        return ""
    if not data.get("customer_name") and info.get("full_name"):
        data["customer_name"] = info["full_name"]
    return info["email"] if m.channel == "email" else info["phone"]


def _mask(addr: str) -> str:
    if "@" in addr:
        user, dom = addr.split("@", 1)
        return (user[:2] + "***@" + dom) if user else addr
    return addr[:4] + "***" + addr[-2:] if len(addr) > 6 else "***"


def _otp_failure_alert(m: Message) -> None:
    """A login/signup/reset code could not be delivered (dead or expired): raise one admin bell alert
    through the orders service (deduped there). Best effort; never breaks delivery."""
    if not (m.event or "").startswith("otp_"):
        return
    base = (os.environ.get("ORDERS_SERVICE_URL", "http://orders:8000") or "").strip().rstrip("/")
    if not base:
        return
    what = {"otp_signup": "تأیید ثبت‌نام", "otp_reset": "بازیابی رمز", "otp_login": "ورود",
            "otp_add_identifier": "تأیید شناسه"}.get(m.event, "تأیید")
    via = "ایمیل" if m.channel == "email" else "پیامک"
    err = (m.last_error or "").strip()[:160]
    body = (f"کد {what} برای {_mask(m.resolved_to or m.recipient or '')} از طریق {via} ارسال نشد"
            f"{' (' + err + ')' if err else ''}. تنظیمات ارسال را در بخش «اعلان‌ها» بررسی کنید.")
    try:
        import httpx
        from app.internal_auth import internal_headers
        httpx.post(f"{base}/internal/admin-alert", headers=internal_headers(), timeout=3.0, json={
            "kind": "otp_delivery_failed", "title": f"ارسال کد تأیید از طریق {via} ناموفق بود",
            "body": body, "entity_type": "notification", "entity_id": str(m.id), "dedupe_minutes": 30})
    except Exception as e:  # noqa: BLE001
        log.warning("admin alert for notification %s not delivered: %s", m.id, type(e).__name__)


def deliver(db: Session, message_id: int) -> Message | None:
    """Deliver one already-claimed message and record the attempt."""
    m = db.get(Message, message_id)
    if m is None or m.status != "sending":
        return m
    exp = as_utc(m.expires_at)
    if exp and exp < now():
        _finish(m, "expired", "expired before delivery")
        db.commit()
        _otp_failure_alert(m)
        return m
    try:
        data = json.loads(m.data_json or "{}")
    except ValueError:
        data = {}
    if m.channel == "sms" and not m.event.startswith("otp_") and not settings.notif_sms_non_otp_enabled:
        _finish(m, "skipped", "non-otp sms disabled")
        db.commit()
        log.info("notification skipped id=%s event=%s channel=sms reason=non-otp sms disabled", m.id, m.event)
        return m
    data.setdefault("customer_name", "مشتری گرامی")
    t0 = time.monotonic()
    provider_name = ""
    try:
        to = _resolve(m, data)
        if not to:
            reason = "no email address" if m.channel == "email" else "no verified address for this channel"
            _finish(m, "skipped", reason)
            db.commit()
            log.info("notification skipped id=%s event=%s channel=%s reason=%s", m.id, m.event, m.channel, reason)
            return m
        m.resolved_to = to[:255]
        r = templates.render(db, m.event, m.channel, data)
        if not r["enabled"] and m.audience != "test":
            _finish(m, "skipped", "template disabled")
            db.commit()
            return m
        m.subject = r["subject"][:255]
        prov = providers.provider_for(m.channel)
        provider_name = prov.name
        otp_code = str(data.get("code") or "") if m.event.startswith("otp_") else ""
        res = prov.send(OutMessage(channel=m.channel, to=to, subject=r["subject"], text=r["text"],
                                   html=r["html"], event=m.event, otp_code=otp_code,
                                   sensitive_code=str(data.get("code") or "") if m.sensitive else "",
                                   meta={"ttl_min": data.get("ttl_min"), "data": data} if otp_code else {"data": data}))
        m.attempts += 1
        m.provider = res.provider
        m.provider_ref = res.ref or ""
        db.add(DeliveryAttempt(message_id=m.id, attempt_no=m.attempts, provider=res.provider, ok=True,
                               error="provider off" if res.skipped else "",
                               duration_ms=int((time.monotonic() - t0) * 1000)))
        if res.skipped:
            _finish(m, "skipped", res.skip_reason or "provider off")
        else:
            m.sent_at = now()
            _finish(m, "sent")
        db.commit()
        return m
    except (DeliveryError, contacts.LookupError_, Exception) as e:  # noqa: BLE001 - every failure is logged
        permanent = bool(getattr(e, "permanent", False))
        msg = str(e) if isinstance(e, (DeliveryError, contacts.LookupError_)) else f"{type(e).__name__}: {str(e)[:200]}"
        if not isinstance(e, (DeliveryError, contacts.LookupError_)):
            log.exception("delivery crashed for message %s", m.id)
        m.attempts += 1
        m.provider = provider_name or m.provider
        db.add(DeliveryAttempt(message_id=m.id, attempt_no=m.attempts, provider=provider_name, ok=False,
                               error=msg[:1000], duration_ms=int((time.monotonic() - t0) * 1000)))
        if permanent or m.attempts >= (m.max_attempts or settings.max_attempts):
            _finish(m, "dead", msg)
        else:
            delay = BACKOFF[min(m.attempts - 1, len(BACKOFF) - 1)]
            m.next_attempt_at = now() + timedelta(seconds=delay)
            _finish(m, "failed", msg)
        db.commit()
        log.warning("notification %s attempt %s failed: %s", m.id, m.attempts, msg)
        if m.status == "dead":
            _otp_failure_alert(m)
        return m


def process_one(db: Session, message_id: int) -> Message | None:
    if not claim(db, message_id):
        return None
    return deliver(db, message_id)


def purge_old(db: Session) -> int:
    days = int(os.environ.get("NOTIF_RETENTION_DAYS") or 90)
    cutoff = now() - timedelta(days=days)
    ids = [r[0] for r in db.query(Message.id).filter(Message.status.in_(FINAL), Message.created_at < cutoff).limit(500).all()]
    if not ids:
        return 0
    db.query(DeliveryAttempt).filter(DeliveryAttempt.message_id.in_(ids)).delete(synchronize_session=False)
    db.query(Message).filter(Message.id.in_(ids)).delete(synchronize_session=False)
    db.commit()
    return len(ids)
