"""Phase 2b delivery modes, per-mode sub-order state machines, liability legs and SLA
(docs/architecture.md §13.3). Pure rules; persistence lives in app.vendor_orders / app.hub.

Who may set a state:
  vendor    its own sub-order: accept/reject/cancel (before hand-off), prepare, ship + deliver
            (vendor_direct), ready + handover (in_person_pickup), awaiting_collection (fulfilment)
  ops       platform staff (admin hub): packed, collected, handover_failed, at_hub, hub_rejected,
            and every vendor-side step of the platform's own sub-orders
  shipment  shipped / delivered of platform-mode sub-orders (driven by the consolidated parcel)
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from app.config import settings

MODES = ("vendor_direct", "in_person_pickup", "platform_warehouse", "platform_fulfilment")
PLATFORM_MODES = ("platform_warehouse", "platform_fulfilment")
VENDOR_MODES = ("vendor_direct", "in_person_pickup")
MODE_FA = {
    "vendor_direct": "ارسال توسط فروشنده",
    "in_person_pickup": "تحویل حضوری",
    "platform_warehouse": "ارسال از انبار فروشگاه",
    "platform_fulfilment": "ارسال یکجا توسط فروشگاه",
}
STATUS_FA = {
    "pending": "جدید", "new": "جدید", "accepted": "پذیرفته شد", "preparing": "در حال آماده‌سازی",
    "shipped": "ارسال شد", "ready_for_pickup": "آماده تحویل حضوری", "delivered": "تحویل شد",
    "rejected": "رد شد", "cancelled": "لغو شد",
    "packed": "بسته‌بندی شد", "awaiting_collection": "در انتظار تحویل به انبار",
    "collected": "تحویل به مأمور انبار", "at_hub": "در انبار فروشگاه", "hub_rejected": "رد در بررسی انبار",
    "handover_failed": "تحویل به انبار انجام نشد",
}
_START = {"new": {"accepted", "rejected", "cancelled"}}
FLOW: dict[str, dict[str, set[str]]] = {
    "vendor_direct": {**_START, "accepted": {"preparing", "shipped", "cancelled"}, "preparing": {"shipped", "cancelled"},
                      "shipped": {"delivered"}},
    "in_person_pickup": {**_START, "accepted": {"preparing", "ready_for_pickup", "cancelled"},
                         "preparing": {"ready_for_pickup", "cancelled"}, "ready_for_pickup": {"delivered", "cancelled"}},
    "platform_warehouse": {**_START, "accepted": {"preparing", "packed", "cancelled"}, "preparing": {"packed", "cancelled"},
                           "packed": {"shipped", "cancelled"}, "shipped": {"delivered"}},
    "platform_fulfilment": {**_START, "accepted": {"preparing", "awaiting_collection", "cancelled"},
                            "preparing": {"awaiting_collection", "cancelled"},
                            "awaiting_collection": {"collected", "handover_failed", "cancelled"},
                            "handover_failed": {"awaiting_collection", "cancelled"},
                            "collected": {"at_hub", "hub_rejected"}, "at_hub": {"shipped"}, "shipped": {"delivered"}},
}
TERMINAL = {"delivered", "rejected", "cancelled", "hub_rejected"}
OPS_ONLY = {"packed", "collected", "handover_failed", "at_hub", "hub_rejected"}
VENDOR_CANCEL_FROM = {"new", "accepted", "preparing"}
# Customer timeline per mode (happy path) for the order page / vendor panel.
TIMELINE = {
    "vendor_direct": ["new", "accepted", "preparing", "shipped", "delivered"],
    "in_person_pickup": ["new", "accepted", "preparing", "ready_for_pickup", "delivered"],
    "platform_warehouse": ["new", "accepted", "packed", "shipped", "delivered"],
    "platform_fulfilment": ["new", "accepted", "awaiting_collection", "at_hub", "shipped", "delivered"],
}


def norm_mode(m: str | None, vendor_id: int | None = None) -> str:
    m = (m or "").strip()
    if m == "vendor_shipping":
        return "vendor_direct"
    if m == "platform_shipping":
        return "platform_warehouse" if int(vendor_id or settings.platform_vendor_id) == int(settings.platform_vendor_id) else "platform_fulfilment"
    return m


def norm_status(s: str | None) -> str:
    s = (s or "new").strip()
    return "new" if s == "pending" else s


def is_platform_vendor(vendor_id: int) -> bool:
    return int(vendor_id) == int(settings.platform_vendor_id)


def check(mode: str, cur: str, target: str, actor: str, vendor_id: int) -> str | None:
    """None if allowed, else a Persian reason."""
    cur, target = norm_status(cur), norm_status(target)
    flow = FLOW.get(mode) or FLOW["vendor_direct"]
    if target not in flow.get(cur, set()):
        return f"تغییر وضعیت از «{STATUS_FA.get(cur, cur)}» به «{STATUS_FA.get(target, target)}» مجاز نیست"
    platform_leg = mode in PLATFORM_MODES and target in ("shipped", "delivered")
    if actor == "shipment":
        return None if platform_leg else "این وضعیت با مرسوله تعیین نمی‌شود"
    if platform_leg:
        return "ارسال و تحویل این زیرسفارش با مرسولهٔ یکجای فروشگاه ثبت می‌شود"
    if actor == "vendor":
        if is_platform_vendor(vendor_id):
            return "زیرسفارش‌های انبار فروشگاه را کارکنان فروشگاه مدیریت می‌کنند"
        if target in OPS_ONLY:
            return "این مرحله را کارکنان انبار فروشگاه ثبت می‌کنند"
        if target == "cancelled" and cur not in VENDOR_CANCEL_FROM:
            return "پس از تحویل به انبار، لغو فقط با پشتیبانی فروشگاه ممکن است"
        return None
    if actor == "ops":
        return None
    return "نقش نامعتبر"


def liability_after(mode: str, status: str, current: str = "") -> str:
    """Who holds the goods (and is liable for loss / damage / delay) after this state."""
    status = norm_status(status)
    if status == "delivered":
        return "customer"
    if mode == "platform_warehouse":
        return "platform"
    if mode == "platform_fulfilment":
        if status in ("collected", "at_hub", "shipped"):
            return "platform"
        return "vendor"
    return "vendor"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt):
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def apply_timestamps(vo, target: str, now: datetime | None = None) -> None:
    """Set SLA due dates and leg timestamps for a transition (mutates the sub-order)."""
    now = now or _now()
    mode = vo.fulfillment_mode
    if target == "accepted":
        vo.accepted_at = now
        if mode == "platform_fulfilment":
            vo.handover_due_at = now + timedelta(hours=settings.sla_handover_hours)
            vo.sla_kind, vo.sla_due_at = "handover", vo.handover_due_at
        elif mode == "platform_warehouse":
            vo.sla_kind, vo.sla_due_at = "pack", now + timedelta(hours=settings.hub_processing_hours)
        else:
            vo.sla_kind, vo.sla_due_at = "ship", now + timedelta(hours=settings.sla_ship_hours)
    elif target == "handover_failed":
        vo.sla_kind, vo.sla_due_at = "", None
    elif target == "awaiting_collection" and norm_status(vo.status) == "handover_failed":
        vo.handover_due_at = now + timedelta(hours=settings.sla_handover_hours)
        vo.sla_kind, vo.sla_due_at = "handover", vo.handover_due_at
    elif target == "collected":
        vo.collected_at = now
        vo.sla_kind, vo.sla_due_at = "", None
    elif target == "at_hub":
        vo.at_hub_at = now
        vo.sla_kind, vo.sla_due_at = "hub", now + timedelta(hours=settings.hub_processing_hours)
    elif target in ("packed",):
        vo.at_hub_at = vo.at_hub_at or now
        vo.sla_kind, vo.sla_due_at = "hub", now + timedelta(hours=settings.hub_processing_hours)
    elif target in ("shipped", "ready_for_pickup", "rejected", "cancelled", "hub_rejected"):
        vo.sla_kind, vo.sla_due_at = "", None
    elif target == "delivered":
        vo.delivered_at = now
        vo.responsibility_transferred_at = now
        vo.sla_kind, vo.sla_due_at = "", None


SLA_FA = {"accept": "مهلت پذیرش", "ship": "مهلت ارسال", "handover": "مهلت تحویل به انبار",
          "hub": "مهلت پردازش انبار", "pack": "مهلت بسته‌بندی"}


def sla_of(vo, now: datetime | None = None) -> dict | None:
    now = now or _now()
    st = norm_status(vo.status)
    kind, due = vo.sla_kind or "", _aware(vo.sla_due_at)
    if st == "new":
        paid = _aware(vo.order.paid_at) if vo.order is not None else None
        if not paid:
            return None
        kind, due = "accept", paid + timedelta(hours=settings.sla_accept_hours)
    if not due or st in TERMINAL:
        return None
    return {"kind": kind, "label_fa": SLA_FA.get(kind, kind), "due_at": due.isoformat(), "breached": due < now}


def carriers() -> list[dict]:
    try:
        rows = json.loads(settings.carriers_json or "[]")
    except ValueError:
        return []
    return [r for r in rows if isinstance(r, dict) and r.get("code")] if isinstance(rows, list) else []


def tracking_url(carrier: str, code: str) -> str:
    if not code:
        return ""
    for c in carriers():
        if c.get("code") == carrier and str(c.get("tracking_url") or "").startswith("https://"):
            return str(c["tracking_url"]).replace("{code}", code)
    return ""


def carrier_label(carrier: str) -> str:
    for c in carriers():
        if c.get("code") == carrier:
            return str(c.get("label_fa") or carrier)
    return carrier or ""
