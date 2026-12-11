"""Vendor notifications: in-app inbox (always), approved non-OTP SMS only when enabled, and email only
when VENDOR_EMAIL_ENABLED is on, the vendor verified an email, and the vendor opted in for that type."""
from __future__ import annotations

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from sqlalchemy.orm import Session, object_session

from app import core
from app.config import settings
from app.models import VendorNotification, VendorProfile

log = logging.getLogger("vendor.notify")
_staff_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="vendor-staff-notif")
staff_recorders: list[Callable[[dict], None]] = []

# Preference groups shown to the vendor (one toggle per group for email; in-app stays on).
GROUPS = {
    "new_order": {"label_fa": "سفارش جدید", "hint_fa": "وقتی سفارش پرداخت‌شده‌ای برای فروشگاه شما ثبت شود.",
                  "events": ["vendor_new_suborder"]},
    "review": {"label_fa": "نتیجهٔ بررسی مدارک و وضعیت فروشگاه",
               "hint_fa": "ارسال برای بررسی، نیاز به اصلاح، تأیید، رد، تعلیق یا توقف فروش.",
               "events": ["vendor_onboarding_status"]},
    "returns": {"label_fa": "درخواست‌های مرجوعی", "hint_fa": "درخواست جدید مرجوعی، پیگیری مشتری و تصمیم نهایی فروشگاه.",
                "events": ["vendor_return_update"]},
    "fulfilment": {"label_fa": "تحویل به انبار فروشگاه", "hint_fa": "زمان جمع‌آوری، تحویل‌نشدن یا رد کالا در بررسی انبار.",
                   "events": ["vendor_fulfilment_update"]},
    "licence": {"label_fa": "یادآوری انقضای مجوزها", "hint_fa": "۳۰، ۷ و ۱ روز پیش از انقضا و روز انقضا.",
                "events": ["vendor_license_expiring", "vendor_license_expired"]},
    "wallet_debt": {"label_fa": "یادآوری بدهی کیف پول", "hint_fa": "یادآوری دوره‌ای بدهی فروشگاه در کیف پول.",
                    "events": ["vendor_wallet_debt_reminder"]},
}
EVENT_GROUP = {e: g for g, v in GROUPS.items() for e in v["events"]}


def email_sending_enabled() -> bool:
    return bool(settings.vendor_email_enabled)


def prefs(p: VendorProfile) -> dict[str, dict]:
    try:
        raw = json.loads(p.notify_prefs_json or "{}")
    except ValueError:
        raw = {}
    return {g: {"email": bool((raw.get(g) or {}).get("email", False))} for g in GROUPS}


def wants_email(p: VendorProfile, event: str) -> bool:
    g = EVENT_GROUP.get(event)
    return bool(g and prefs(p)[g]["email"])


def _text(event: str, data: dict) -> tuple[str, str]:
    if event == "vendor_new_suborder":
        return (f"سفارش جدید #{data.get('suborder_id', '')}",
                f"{data.get('item_count', '')} قلم، جمع {data.get('subtotal', '')} تومان. {data.get('fulfillment_fa', '')}".strip())
    if event == "vendor_onboarding_status":
        return f"وضعیت فروشگاه: {data.get('status_fa', '')}", str(data.get("reason") or "")
    if event == "vendor_license_expiring":
        return (f"{data.get('license_fa', 'مجوز')} به‌زودی منقضی می‌شود",
                f"{data.get('days_left', '')} روز تا انقضا ({data.get('expires_at', '')}). مجوز تمدیدشده را بارگذاری کنید.")
    if event == "vendor_license_expired":
        return (f"{data.get('license_fa', 'مجوز')} منقضی شد",
                "تا بارگذاری و تأیید مجوز معتبر، فروش متوقف است.")
    if event == "vendor_wallet_debt_reminder":
        return ("یادآوری بدهی کیف پول فروشگاه",
                f"ماندهٔ بدهی {data.get('debt_toman', '0')} تومان است. برای بررسی و تسویه، پنل فروشنده را ببینید.")
    if event == "vendor_return_update":
        return (f"مرجوعی #{data.get('return_id', '')}: {data.get('status_fa', '')}",
                f"سفارش #{data.get('order_id', '')} — دلیل: {data.get('reason_fa', '')}")
    if event == "vendor_fulfilment_update":
        return (f"زیرسفارش #{data.get('suborder_id', '')}: {data.get('status_fa', '')}",
                " ".join(x for x in (str(data.get("scheduled_for") or ""), str(data.get("note") or "")) if x))
    if event == "withdrawal_status":
        return (f"وضعیت برداشت #{data.get('withdrawal_id', '')}: {data.get('status_fa', '')}",
                f"مبلغ: {data.get('amount_toman', '')} تومان. {data.get('reason_fa', '')}".strip())
    return event, ""


def _link(data: dict) -> str:
    url = str(data.get("panel_url") or "")
    base = settings.vendor_panel_url.rstrip("/")
    return url[len(base):] if url.startswith(base) else (url if url.startswith("/") else "")


def dispatch(p: VendorProfile, event: str, data: dict, key: str, db: Session | None = None) -> None:
    """Never raises: a notification problem must not break the vendor flow."""
    data = {"shop_name_vendor": p.shop_name_fa, **data}
    channels = ["in_app"]
    to = []
    if p.phone and settings.notif_sms_non_otp_enabled:
        to.append({"channel": "sms", "address": p.phone})
        channels.append("sms")
    if (email_sending_enabled() and p.notify_email and p.notify_email_verified_at
            and (wants_email(p, event) or event == "withdrawal_status")):
        to.append({"channel": "email", "address": p.notify_email})
        channels.append("email")
    db = db or object_session(p)
    if db is not None:
        try:
            exists = db.query(VendorNotification.id).filter(VendorNotification.profile_id == p.id,
                                                            VendorNotification.dedupe_key == key[:160]).first()
            if not exists:
                title, body = _text(event, data)
                group = EVENT_GROUP.get(event, "wallet" if event == "withdrawal_status" else "")
                db.add(VendorNotification(profile_id=p.id, event=event, group=group, title_fa=title[:255],
                                          body_fa=body, link=_link(data)[:255], dedupe_key=key[:160], channels=",".join(channels)))
                db.commit()
        except Exception:  # noqa: BLE001
            db.rollback()
            log.exception("in-app notification not stored")
    if to:
        core.notify({"event": event, "idempotency_key": key, "to": to, "data": data})


def notify_staff(event: str, data: dict, key: str) -> None:
    """Queue staff-only notifications outside the onboarding request path."""
    channels = ["email"] + (["sms"] if settings.notif_sms_non_otp_enabled else [])
    payload = {"event": event, "data": data, "staff": True, "channels": channels,
               "idempotency_key": key[:160]}
    for callback in list(staff_recorders):
        try:
            callback(payload)
        except Exception:  # noqa: BLE001 - test recorder failures cannot affect onboarding
            log.exception("staff notification recorder failed")
    if staff_recorders or not (settings.notifications_service_url or "").strip():
        return
    try:
        _staff_pool.submit(core.notify, payload)
    except RuntimeError:  # interpreter shutting down
        return
