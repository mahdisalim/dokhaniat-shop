"""Best-effort, post-commit notifications for wallet events."""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

import httpx

from app.config import settings
from app.internal_auth import internal_headers

log = logging.getLogger("wallet.notifications")
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="wallet-notif")
recorders: list[Callable[[dict], None]] = []

_STATUS_FA = {
    "requested": "درخواست برداشت ثبت شد و در انتظار بررسی است",
    "approved": "درخواست برداشت تأیید شد",
    "rejected": "درخواست برداشت رد شد",
    "cancelled": "درخواست برداشت لغو شد",
    "batched": "درخواست برداشت در دستهٔ پرداخت قرار گرفت",
    "paid": "مبلغ برداشت به حساب بانکی واریز شد",
    "failed": "پرداخت برداشت انجام نشد",
}


def _record(kind: str, payload: dict) -> bool:
    envelope = {"kind": kind, "payload": payload}
    for callback in list(recorders):
        try:
            callback(envelope)
        except Exception:  # noqa: BLE001 - recorders are test-only observers
            log.exception("wallet notification recorder failed")
    return bool(recorders)


def _post(url: str, payload: dict) -> None:
    if not url:
        return
    try:
        response = httpx.post(url, json=payload, headers=internal_headers(), timeout=3.0)
        if response.status_code not in (200, 201, 202):
            log.warning("wallet notification returned HTTP %s", response.status_code)
    except httpx.HTTPError as exc:
        log.warning("wallet notification unavailable: %s", type(exc).__name__)


def _submit(kind: str, url: str, payload: dict) -> None:
    if _record(kind, payload) or not url:
        return
    try:
        _pool.submit(_post, url, payload)
    except RuntimeError:  # interpreter shutting down
        return


def withdrawal_status(row, *, status: str | None = None, reason_fa: str | None = None) -> None:
    """Route an event to the owner service; the wallet never resolves owner email."""
    status = str(status or row.status)
    holder_type = str(row.holder_type)
    if holder_type not in {"vendor", "creator"}:
        return
    payload = {
        "holder_id": str(row.holder_id),
        "withdrawal_id": int(row.id),
        "amount_toman": int(row.amount_toman),
        "status": status,
        "status_fa": _STATUS_FA.get(status, "وضعیت درخواست برداشت به‌روز شد"),
        "reason_fa": str(reason_fa if reason_fa is not None else getattr(row, "review_note", "") or ""),
        "variant": "paid" if status == "paid" else "rejected" if status == "rejected" else status,
        "idempotency_key": f"wallet-withdrawal:{int(row.id)}:{status}",
    }
    base = (settings.vendor_service_url if holder_type == "vendor" else settings.creator_service_url).strip().rstrip("/")
    _submit(holder_type, f"{base}/internal/wallet/withdrawal-status" if base else "", payload)


def staff_withdrawal_request(row) -> None:
    admin_base = (settings.admin_base_url or "").strip().rstrip("/")
    payload = {
        "event": "staff_withdrawal_request",
        "staff": True,
        "data": {
            "withdrawal_id": int(row.id),
            "amount_toman": int(row.amount_toman),
            "holder_type_fa": "فروشنده" if row.holder_type == "vendor" else "تولیدکننده",
            "holder_id": str(row.holder_id),
            "admin_url": f"{admin_base}/wallet" if admin_base else "",
        },
        "idempotency_key": f"wallet-withdrawal:{int(row.id)}:staff-requested",
    }
    base = (settings.notifications_service_url or "").strip().rstrip("/")
    _submit("staff", f"{base}/internal/send" if base else "", payload)


def customer_credit(user_id: int, amount_toman: int, *, reference_key: str) -> None:
    """Optionally notify a customer about a campaign gift or wallet refund."""
    payload = {
        "event": "wallet_credit",
        "user_id": int(user_id),
        "channels": ["email"],
        "data": {"amount": int(amount_toman), "wallet_url": ""},
        "idempotency_key": str(reference_key)[:160],
    }
    base = (settings.notifications_service_url or "").strip().rstrip("/")
    _submit("customer-credit", f"{base}/internal/send" if base else "", payload)
