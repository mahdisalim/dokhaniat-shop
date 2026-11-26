"""Order fulfillment lifecycle. Payment is tracked separately via paid_at."""
from __future__ import annotations

from fastapi import HTTPException

# Fulfillment statuses (current). Legacy keys are mapped by normalize().
STATUS_FA = {
    "pending": "ثبت‌شده",
    "accepted": "پذیرفته‌شده",
    "rejected": "ردشده",
    "preparing": "در حال تهیه",
    "packing": "بسته‌بندی",
    "shipped": "ارسال‌شده",
    "delivered": "تحویل‌شده",
    "cancelled": "لغوشده",
}

# Customer-facing stepper (happy path). rejected/cancelled are terminal off-ramps.
STEPPER = ["pending", "accepted", "preparing", "packing", "shipped", "delivered"]

TRANSITIONS: dict[str, set[str]] = {
    "pending": {"accepted", "rejected", "cancelled"},
    "accepted": {"preparing", "cancelled"},
    "preparing": {"packing", "cancelled"},
    "packing": {"shipped", "cancelled"},
    "shipped": {"delivered"},
    "rejected": set(),
    "delivered": set(),
    "cancelled": set(),
}

REASON_REQUIRED = {"rejected", "cancelled"}
TRACKING_REQUIRED = {"shipped"}
CANCEL_ALLOWED_FROM = {"pending", "accepted", "preparing", "packing"}

LEGACY_MAP = {
    "pending_payment": "pending",
    "paid": "pending",
    "processing": "preparing",
    "completed": "delivered",
    "refunded": "cancelled",
    "failed": "cancelled",
}

ACTION_LABELS = {
    "accepted": "پذیرش",
    "rejected": "رد",
    "preparing": "شروع تهیه",
    "packing": "شروع بسته‌بندی",
    "shipped": "ارسال",
    "delivered": "تحویل شد",
    "cancelled": "لغو",
}


def normalize(status: str | None) -> str:
    s = (status or "").strip() or "pending"
    return LEGACY_MAP.get(s, s)


def label(status: str | None) -> str:
    n = normalize(status)
    return STATUS_FA.get(n, status or "—")


def next_statuses(current: str | None) -> list[str]:
    return sorted(TRANSITIONS.get(normalize(current), set()), key=lambda s: (
        STEPPER.index(s) if s in STEPPER else 99,
        s,
    ))


def actions(current: str | None) -> list[dict]:
    out = []
    for to in next_statuses(current):
        out.append({
            "to": to,
            "label": ACTION_LABELS.get(to, label(to)),
            "needs_reason": to in REASON_REQUIRED,
            "needs_tracking": to in TRACKING_REQUIRED,
        })
    return out


def can_cancel(current: str | None) -> bool:
    return normalize(current) in CANCEL_ALLOWED_FROM


def assert_transition(current: str | None, target: str, reason: str | None = None, tracking: str | None = None) -> str:
    cur = normalize(current)
    dest = normalize(target)
    if dest == cur:
        return dest
    allowed = TRANSITIONS.get(cur, set())
    if dest not in allowed:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "invalid_transition",
                "message": f"انتقال از «{label(cur)}» به «{label(dest)}» مجاز نیست",
                "from": cur,
                "to": dest,
                "allowed": sorted(allowed),
            },
        )
    if dest in REASON_REQUIRED and not (reason or "").strip():
        raise HTTPException(status_code=400, detail="ثبت دلیل برای این تغییر وضعیت الزامی است")
    if dest in TRACKING_REQUIRED and not (tracking or "").strip():
        raise HTTPException(status_code=400, detail="برای ارسال سفارش، کد پیگیری را وارد کنید")
    return dest


def is_paid(order) -> bool:
    return bool(getattr(order, "paid_at", None))
