"""Vendor panel: notification email (optional, verified by code), per-type email preferences, in-app inbox."""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import core, notify, selling
from app.config import settings
from app.db import get_db
from app.main import require_profile
from app.models import VendorNotification, VendorProfile
from app.security import get_auth_payload

router = APIRouter()

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")
MSG_EMAIL_OFF = ("ارسال ایمیل فعلاً در دسترس نیست. ایمیل شما ذخیره شد و پس از فعال شدن سامانهٔ ایمیل می‌توانید "
                 "آن را تأیید کنید؛ تا آن زمان اعلان‌ها را فقط داخل پنل می‌بینید.")
MAX_ATTEMPTS = 5


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _utc(v: datetime | None) -> datetime | None:
    if v is None:
        return None
    return v if v.tzinfo else v.replace(tzinfo=timezone.utc)


def _err(status: int, message_fa: str, code: str, **extra):
    raise HTTPException(status, detail={"message_fa": message_fa, "code": code, **extra})


def _code_hash(code: str) -> str:
    if not settings.vendor_data_key:
        _err(503, "پیکربندی سرویس کامل نیست", "vendor_data_key_missing")
    key = hashlib.sha256(("vendor-email-otp-v1:" + settings.vendor_data_key).encode()).digest()
    return hmac.new(key, code.encode(), hashlib.sha256).hexdigest()


def settings_out(p: VendorProfile) -> dict:
    pr = notify.prefs(p)
    return {
        "email": p.notify_email or "",
        "email_verified": bool(p.notify_email and p.notify_email_verified_at),
        "email_sending_available": notify.email_sending_enabled(),
        "email_message_fa": "" if notify.email_sending_enabled() else MSG_EMAIL_OFF,
        "code_pending": bool(p.notify_email_code_hash and _utc(p.notify_email_code_expires_at) and _utc(p.notify_email_code_expires_at) > _now()),
        "sms_non_otp_enabled": bool(settings.notif_sms_non_otp_enabled),
        "sms_phone": p.phone or "",
        "groups": [{"key": g, "label_fa": v["label_fa"], "hint_fa": v["hint_fa"], "in_app": True,
                    "sms": bool(p.phone and settings.notif_sms_non_otp_enabled),
                    "email": pr[g]["email"]} for g, v in notify.GROUPS.items()],
    }


@router.get("/me/notification-settings")
def get_settings(p: VendorProfile = Depends(require_profile)):
    return settings_out(p)


class PrefsIn(BaseModel):
    email: dict[str, bool] = Field(default_factory=dict)  # {"new_order": true, ...}


@router.put("/me/notification-settings/prefs")
def put_prefs(body: PrefsIn, payload: dict = Depends(get_auth_payload), p: VendorProfile = Depends(require_profile),
              db: Session = Depends(get_db)):
    unknown = [k for k in body.email if k not in notify.GROUPS]
    if unknown:
        _err(422, "نوع اعلان نامعتبر است", "unknown_group", groups=unknown)
    pr = notify.prefs(p)
    for k, v in body.email.items():
        pr[k]["email"] = bool(v)
    p.notify_prefs_json = json.dumps(pr)
    selling.audit(db, p.id, "notification_prefs", actor=payload, diff={"email": {k: v["email"] for k, v in pr.items()}})
    db.commit()
    return settings_out(p)


class EmailIn(BaseModel):
    email: str = Field(max_length=254)


def _send_code(db: Session, p: VendorProfile) -> None:
    sent = _utc(p.notify_email_code_sent_at)
    if sent and (_now() - sent).total_seconds() < settings.vendor_email_resend_sec:
        left = int(settings.vendor_email_resend_sec - (_now() - sent).total_seconds())
        _err(429, f"برای ارسال دوباره کد {left} ثانیه صبر کنید.", "email_code_cooldown", retry_after=left)
    code = f"{secrets.randbelow(10**6):06d}"
    p.notify_email_code_hash = _code_hash(code)
    p.notify_email_code_expires_at = _now() + timedelta(minutes=settings.vendor_email_code_ttl_min)
    p.notify_email_code_sent_at = _now()
    p.notify_email_attempts = 0
    db.commit()
    status, result = core.notify({"event": "vendor_email_verify", "idempotency_key": f"vendor_email_verify:{p.id}:{int(_now().timestamp())}",
                                  "to": [{"channel": "email", "address": p.notify_email}], "channels": ["email"], "priority": 1,
                                  "sensitive": True, "expires_in_sec": settings.vendor_email_code_ttl_min * 60,
                                  "data": {"code": code, "shop_name_vendor": p.shop_name_fa, "ttl_min": settings.vendor_email_code_ttl_min}})
    messages = result.get("messages", []) if isinstance(result, dict) else []
    failed = status not in (200, 201, 202) or not messages or any(m.get("status") in ("skipped", "failed", "dead", "expired") for m in messages)
    if failed:
        p.notify_email_code_hash = ""
        p.notify_email_code_expires_at = None
        db.commit()
        _err(503, MSG_EMAIL_OFF, "email_unavailable")


@router.put("/me/notification-email")
def set_email(body: EmailIn, payload: dict = Depends(get_auth_payload), p: VendorProfile = Depends(require_profile),
              db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    if not EMAIL_RE.match(email):
        _err(422, "ایمیل معتبر نیست", "invalid_email")
    if email != (p.notify_email or "") or not p.notify_email_verified_at:
        if email != (p.notify_email or ""):
            p.notify_email, p.notify_email_verified_at, p.notify_email_code_hash = email, None, ""
            p.notify_email_code_sent_at = None
            selling.audit(db, p.id, "notification_email_set", actor=payload, diff={"email_domain": email.split("@")[-1]})
        db.commit()
        if notify.email_sending_enabled():
            _send_code(db, p)
    return {**settings_out(p), "code_sent": notify.email_sending_enabled() and not p.notify_email_verified_at}


@router.post("/me/notification-email/resend")
def resend_code(p: VendorProfile = Depends(require_profile), db: Session = Depends(get_db)):
    if not p.notify_email:
        _err(422, "ابتدا ایمیل را وارد کنید", "no_email")
    if p.notify_email_verified_at:
        _err(409, "این ایمیل قبلاً تأیید شده است", "already_verified")
    if not notify.email_sending_enabled():
        _err(503, MSG_EMAIL_OFF, "email_unavailable")
    _send_code(db, p)
    return {**settings_out(p), "code_sent": True}


class CodeIn(BaseModel):
    code: str = Field(min_length=4, max_length=12)


@router.post("/me/notification-email/verify")
def verify_email(body: CodeIn, payload: dict = Depends(get_auth_payload), p: VendorProfile = Depends(require_profile),
                 db: Session = Depends(get_db)):
    if not notify.email_sending_enabled():
        _err(503, MSG_EMAIL_OFF, "email_unavailable")
    exp = _utc(p.notify_email_code_expires_at)
    if not p.notify_email or not p.notify_email_code_hash or not exp or exp < _now():
        _err(400, "کد نامعتبر یا منقضی است؛ کد تازه بگیرید", "code_expired")
    if p.notify_email_attempts >= MAX_ATTEMPTS:
        _err(400, "تعداد تلاش بیش از حد؛ کد تازه بگیرید", "too_many_attempts")
    p.notify_email_attempts += 1
    code = "".join(ch for ch in body.code.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")) if ch.isdigit())
    if not hmac.compare_digest(p.notify_email_code_hash, _code_hash(code)):
        db.commit()
        _err(400, "کد نادرست است", "bad_code")
    p.notify_email_verified_at, p.notify_email_code_hash, p.notify_email_code_expires_at = _now(), "", None
    selling.audit(db, p.id, "notification_email_verified", actor=payload)
    db.commit()
    return settings_out(p)


@router.delete("/me/notification-email")
def delete_email(payload: dict = Depends(get_auth_payload), p: VendorProfile = Depends(require_profile),
                 db: Session = Depends(get_db)):
    p.notify_email, p.notify_email_verified_at, p.notify_email_code_hash = "", None, ""
    p.notify_email_code_expires_at = p.notify_email_code_sent_at = None
    selling.audit(db, p.id, "notification_email_removed", actor=payload)
    db.commit()
    return settings_out(p)


def notification_out(n: VendorNotification) -> dict:
    return {"id": n.id, "event": n.event, "group": n.group, "title_fa": n.title_fa, "body_fa": n.body_fa, "link": n.link,
            "channels": [c for c in (n.channels or "").split(",") if c],
            "created_at": n.created_at.isoformat() if n.created_at else None, "read": n.read_at is not None}


@router.get("/me/notifications")
def list_notifications(limit: int = Query(30, ge=1, le=100), before_id: int | None = None,
                       p: VendorProfile = Depends(require_profile), db: Session = Depends(get_db)):
    q = db.query(VendorNotification).filter(VendorNotification.profile_id == p.id)
    unread = q.filter(VendorNotification.read_at.is_(None)).count()
    if before_id:
        q = q.filter(VendorNotification.id < before_id)
    rows = q.order_by(VendorNotification.id.desc()).limit(limit).all()
    return {"unread": unread, "items": [notification_out(n) for n in rows]}


class ReadIn(BaseModel):
    ids: list[int] = Field(default_factory=list)
    all: bool = False


@router.post("/me/notifications/read")
def mark_read(body: ReadIn, p: VendorProfile = Depends(require_profile), db: Session = Depends(get_db)):
    q = db.query(VendorNotification).filter(VendorNotification.profile_id == p.id, VendorNotification.read_at.is_(None))
    if not body.all:
        q = q.filter(VendorNotification.id.in_(body.ids or [-1]))
    n = q.update({VendorNotification.read_at: _now()}, synchronize_session=False)
    db.commit()
    unread = db.query(VendorNotification).filter(VendorNotification.profile_id == p.id, VendorNotification.read_at.is_(None)).count()
    return {"marked": n, "unread": unread}
