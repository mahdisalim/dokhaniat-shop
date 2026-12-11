"""Operational wallet totals and monthly holder statements."""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import date, datetime, time, timezone
from typing import Literal
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.internal_auth import internal_headers
from app.ledger import (
    IdempotencyConflict,
    InsufficientBalance,
    InvalidTransaction,
    PostingSpec,
    SPENDABLE_BUCKETS,
    _claim_idempotency,
    post_txn,
    reconcile_balances,
    write_audit,
)
from app.models import (
    ManualAdjustment,
    LedgerSyncFailure,
    WalletAccount,
    WalletBalance,
    WalletGiftGrant,
    WalletPosting,
    WalletTransaction,
)
from app.security import require_admin


router = APIRouter(tags=["wallet operations"])
log = logging.getLogger("wallet.operations")
_TEHRAN = ZoneInfo("Asia/Tehran")
_HOLDER_TYPES = ("customer", "vendor", "creator")
_PAYMENTS_BUCKETS = ("pending", "payable", "in_payout", "paid")
_WALLET_BUCKETS = {"pending": "pending", "payable": "available", "in_payout": "reserved"}


def _fetch_payments_balances() -> tuple[dict[int, dict[str, int]] | None, str | None]:
    base = (settings.payments_service_url or "").strip().rstrip("/")
    headers = internal_headers()
    if not base or not headers:
        return None, "payments_unavailable"
    try:
        with httpx.Client(timeout=8.0, headers=headers) as client:
            response = client.get(f"{base}/internal/finance/balances")
        response.raise_for_status()
        payload = response.json()
    except (httpx.HTTPError, ValueError, TypeError) as exc:
        log.warning("payments vendor balance comparison unavailable (%s)", type(exc).__name__)
        return None, "payments_unavailable"

    vendors = payload.get("vendors") if isinstance(payload, dict) else None
    if not isinstance(vendors, list):
        return None, "payments_invalid_response"
    result: dict[int, dict[str, int]] = {}
    try:
        for item in vendors:
            if not isinstance(item, dict) or not isinstance(item.get("balances"), dict):
                return None, "payments_invalid_response"
            vendor_id = int(item["vendor_id"])
            values = item["balances"]
            result[vendor_id] = {bucket: int(values.get(bucket) or 0) for bucket in _PAYMENTS_BUCKETS}
    except (KeyError, TypeError, ValueError):
        return None, "payments_invalid_response"
    return result, None


def _vendor_reconciliation(db: Session, checked_at: datetime) -> dict:
    if not settings.feature_wallet_vendor:
        return {"status": "disabled", "checked_at": checked_at.isoformat(), "vendor_count": 0,
                "discrepancy_count": 0, "discrepancies": [], "warning_code": None}
    payments, warning_code = _fetch_payments_balances()
    if payments is None:
        return {"status": "unavailable", "checked_at": checked_at.isoformat(), "vendor_count": 0,
                "discrepancy_count": 0, "discrepancies": [], "warning_code": warning_code}

    wallet_rows = db.execute(
        select(WalletAccount.holder_id, WalletAccount.bucket,
               func.coalesce(func.sum(WalletBalance.balance_toman), 0))
        .join(WalletBalance, WalletBalance.account_id == WalletAccount.id)
        .where(WalletAccount.holder_type == "vendor")
        .group_by(WalletAccount.holder_id, WalletAccount.bucket)
    ).all()
    wallet_by_vendor: dict[int, dict[str, int]] = {}
    for holder_id, bucket, amount in wallet_rows:
        try:
            vendor_id = int(holder_id)
        except (TypeError, ValueError):
            continue
        wallet_by_vendor.setdefault(vendor_id, {})[str(bucket)] = int(amount or 0)

    vendor_ids = sorted(set(wallet_by_vendor) | set(payments))
    clearing_by_vendor: dict[str, int] = {}
    if vendor_ids:
        clearing_rows = db.execute(
            select(WalletAccount.holder_id, func.coalesce(func.sum(WalletBalance.balance_toman), 0))
            .join(WalletBalance, WalletBalance.account_id == WalletAccount.id)
            .where(
                WalletAccount.holder_type == "system",
                WalletAccount.bucket == "clearing",
                WalletAccount.holder_id.in_([f"payout_clearing:vendor:{vendor_id}" for vendor_id in vendor_ids]),
            )
            .group_by(WalletAccount.holder_id)
        ).all()
        clearing_by_vendor = {str(holder_id): int(amount or 0) for holder_id, amount in clearing_rows}

    discrepancies: list[dict] = []
    for vendor_id in vendor_ids:
        wallet = wallet_by_vendor.get(vendor_id, {})
        payments_balance = payments.get(vendor_id, {})
        for payments_bucket in _PAYMENTS_BUCKETS:
            wallet_amount = (
                clearing_by_vendor.get(f"payout_clearing:vendor:{vendor_id}", 0)
                if payments_bucket == "paid"
                else wallet.get(_WALLET_BUCKETS[payments_bucket], 0)
            )
            payments_amount = payments_balance.get(payments_bucket, 0)
            if wallet_amount != payments_amount:
                discrepancies.append({
                    "vendor_id": vendor_id,
                    "payments_bucket": payments_bucket,
                    "wallet_amount_toman": wallet_amount,
                    "payments_amount_toman": payments_amount,
                    "difference_toman": wallet_amount - payments_amount,
                })

    return {
        "status": "attention" if discrepancies else "balanced",
        "checked_at": checked_at.isoformat(),
        "vendor_count": len(vendor_ids),
        "discrepancy_count": len(discrepancies),
        "discrepancies": discrepancies[:50],
        "warning_code": None,
    }


class ManualAdjustmentCreateIn(BaseModel):
    holder_type: Literal["customer", "vendor", "creator"]
    holder_id: str = Field(min_length=1, max_length=128)
    bucket: str = Field(min_length=1, max_length=32)
    amount_toman: int = Field(gt=-(2**63), le=2**63 - 1)
    reason_fa: str = Field(min_length=5, max_length=1000)

    @field_validator("amount_toman")
    @classmethod
    def amount_must_not_be_zero(cls, value: int) -> int:
        if value == 0:
            raise ValueError("amount_toman must not be zero")
        return value


class ManualAdjustmentDecisionIn(BaseModel):
    status: Literal["approved", "rejected"]
    reason_fa: str = Field(default="", max_length=1000)


def _adjustment_out(row: ManualAdjustment) -> dict:
    return {
        "id": int(row.id),
        "holder_type": row.holder_type,
        "holder_id": row.holder_id,
        "bucket": row.bucket,
        "amount_toman": int(row.amount_toman),
        "reason_fa": row.reason_fa,
        "status": row.status,
        "proposed_by": row.proposed_by,
        "approved_by": row.approved_by,
        "txn_id": row.txn_id,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def _admin_actor(admin: dict) -> str:
    return str(admin.get("sub") or admin.get("email") or "admin")[:128]


def _wallet_enabled(holder_type: str | None = None) -> None:
    enabled = settings.feature_wallet
    if holder_type == "vendor":
        enabled = enabled and settings.feature_wallet_vendor
    elif holder_type == "creator":
        enabled = enabled and settings.feature_wallet_creator
    if not enabled:
        raise HTTPException(503, detail={"code": "wallet_unavailable", "message_fa": "اطلاعات مالی فعلاً در دسترس نیست."})


def _admin_overview(db: Session) -> dict:
    rows = db.execute(
        select(WalletAccount.holder_type, WalletAccount.bucket, func.coalesce(func.sum(WalletBalance.balance_toman), 0))
        .join(WalletBalance, WalletBalance.account_id == WalletAccount.id)
        .where(WalletAccount.holder_type.in_(_HOLDER_TYPES))
        .group_by(WalletAccount.holder_type, WalletAccount.bucket)
        .order_by(WalletAccount.holder_type, WalletAccount.bucket)
    ).all()
    balances: dict[str, dict[str, int]] = {holder_type: {} for holder_type in _HOLDER_TYPES}
    for holder_type, bucket, amount in rows:
        balances[str(holder_type)][str(bucket)] = int(amount or 0)

    debt_rows = db.execute(
        select(WalletAccount.holder_type, func.coalesce(func.sum(case(
            (WalletBalance.balance_toman < 0, -WalletBalance.balance_toman), else_=0
        )), 0))
        .join(WalletBalance, WalletBalance.account_id == WalletAccount.id)
        .where(WalletAccount.holder_type.in_(("vendor", "creator")), WalletAccount.bucket == "available")
        .group_by(WalletAccount.holder_type)
    ).all()
    debt_by_holder = {"vendor": 0, "creator": 0}
    for holder_type, amount in debt_rows:
        debt_by_holder[str(holder_type)] = int(amount or 0)

    pending_gifts = db.execute(
        select(func.count(WalletGiftGrant.id), func.coalesce(func.sum(WalletGiftGrant.amount_toman), 0))
        .where(WalletGiftGrant.status == "proposed")
    ).one()
    discrepancies = reconcile_balances(db)
    checked_at = datetime.now(timezone.utc)
    failure_count = int(db.scalar(select(func.count()).select_from(LedgerSyncFailure).where(
        LedgerSyncFailure.resolved_at.is_(None)
    )) or 0)
    failures = db.execute(select(LedgerSyncFailure).where(
        LedgerSyncFailure.resolved_at.is_(None)
    ).order_by(LedgerSyncFailure.last_attempt_at.desc(), LedgerSyncFailure.ref_key.asc()).limit(50)).scalars().all()
    return {
        "balances_by_holder_type": balances,
        "debt_by_holder_type_toman": debt_by_holder,
        "total_debt_toman": sum(debt_by_holder.values()),
        "pending_gifts": {"count": int(pending_gifts[0] or 0), "amount_toman": int(pending_gifts[1] or 0)},
        "reconciliation": {
            "status": "attention" if discrepancies else "balanced",
            "checked_at": checked_at.isoformat(),
            "discrepancy_count": len(discrepancies),
            "discrepancies": discrepancies[:50],
        },
        "vendor_reconciliation": _vendor_reconciliation(db, checked_at),
        "ledger_sync_failures": {
            "count": failure_count,
            "items": [{
                "ref_key": row.ref_key,
                "source": row.source,
                "attempts": int(row.attempts or 0),
                "last_error": row.last_error,
                "last_attempt_at": row.last_attempt_at.isoformat() if row.last_attempt_at else None,
            } for row in failures],
        },
    }


@router.get("/admin/overview")
def admin_wallet_overview(db: Session = Depends(get_db), _admin: dict = Depends(require_admin)):
    _wallet_enabled()
    return _admin_overview(db)


def _jalali_to_gregorian(jy: int, jm: int, jd: int) -> date:
    """Convert a validated Jalali date using the same 33-year cycle used in admin UI."""
    if not 1 <= jm <= 12 or not 1 <= jd <= (31 if jm <= 6 else 30):
        raise HTTPException(422, detail={"code": "invalid_jalali_month", "message_fa": "ماه شمسی معتبر نیست."})
    adjusted_year = jy + 1595
    days = (
        -355668 + 365 * adjusted_year + adjusted_year // 33 * 8
        + ((adjusted_year % 33) + 3) // 4 + jd
        + ((jm - 1) * 31 if jm < 7 else (jm - 7) * 30 + 186)
    )
    gy = 400 * (days // 146097)
    days %= 146097
    if days > 36524:
        days -= 1
        gy += 100 * (days // 36524)
        days %= 36524
        if days >= 365:
            days += 1
    gy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        gy += (days - 1) // 365
        days = (days - 1) % 365
    gd = days + 1
    leap = (gy % 4 == 0 and gy % 100 != 0) or gy % 400 == 0
    month_lengths = (31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
    gm = 1
    for length in month_lengths:
        if gd <= length:
            break
        gd -= length
        gm += 1
    converted = date(gy, gm, gd)
    # Round-trip guards leap-day and 30/31-day edge cases, including Esfand.
    if _gregorian_to_jalali(converted) != (jy, jm, jd):
        raise HTTPException(422, detail={"code": "invalid_jalali_date", "message_fa": "این روز در تقویم شمسی وجود ندارد."})
    return converted


def _gregorian_to_jalali(value: date) -> tuple[int, int, int]:
    month_days = (0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334)
    gy2 = value.year + 1 if value.month > 2 else value.year
    days = (
        355666 + 365 * value.year + (gy2 + 3) // 4 - (gy2 + 99) // 100
        + (gy2 + 399) // 400 + value.day + month_days[value.month - 1]
    )
    jy = -1595 + 33 * (days // 12053)
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    jm = 1 + days // 31 if days < 186 else 7 + (days - 186) // 30
    jd = 1 + (days % 31 if days < 186 else (days - 186) % 30)
    return jy, jm, jd


def jalali_month_utc_range(year: int, month: int) -> tuple[datetime, datetime]:
    if not 1300 <= year <= 1600 or not 1 <= month <= 12:
        raise HTTPException(422, detail={"code": "invalid_jalali_month", "message_fa": "سال یا ماه شمسی معتبر نیست."})
    start_day = _jalali_to_gregorian(year, month, 1)
    next_year, next_month = (year + 1, 1) if month == 12 else (year, month + 1)
    next_day = _jalali_to_gregorian(next_year, next_month, 1)
    start = datetime.combine(start_day, time.min, tzinfo=_TEHRAN).astimezone(timezone.utc)
    end = datetime.combine(next_day, time.min, tzinfo=_TEHRAN).astimezone(timezone.utc)
    return start, end


def _statement(db: Session, holder_type: str, holder_id: str, year: int, month: int) -> dict:
    start, end = jalali_month_utc_range(year, month)
    account_rows = db.execute(
        select(WalletAccount.id, WalletAccount.bucket)
        .where(WalletAccount.holder_type == holder_type, WalletAccount.holder_id == str(holder_id))
        .order_by(WalletAccount.id.asc())
    ).all()
    account_ids = [int(row[0]) for row in account_rows]
    opening = {str(bucket): 0 for _, bucket in account_rows}
    movement = {str(bucket): 0 for _, bucket in account_rows}
    entries: list[dict] = []
    if account_ids:
        opening_rows = db.execute(
            select(WalletAccount.bucket, func.coalesce(func.sum(WalletPosting.amount_toman), 0))
            .join(WalletPosting, WalletPosting.account_id == WalletAccount.id)
            .join(WalletTransaction, WalletTransaction.id == WalletPosting.txn_id)
            .where(WalletAccount.id.in_(account_ids), WalletTransaction.created_at < start)
            .group_by(WalletAccount.bucket)
        ).all()
        opening.update({str(bucket): int(amount or 0) for bucket, amount in opening_rows})

        rows = db.execute(
            select(WalletPosting, WalletAccount.bucket, WalletTransaction)
            .join(WalletAccount, WalletAccount.id == WalletPosting.account_id)
            .join(WalletTransaction, WalletTransaction.id == WalletPosting.txn_id)
            .where(WalletAccount.id.in_(account_ids), WalletTransaction.created_at >= start,
                   WalletTransaction.created_at < end)
            .order_by(WalletTransaction.created_at.asc(), WalletTransaction.id.asc(), WalletPosting.id.asc())
        ).all()
        for posting, bucket, txn in rows:
            amount = int(posting.amount_toman)
            bucket = str(bucket)
            movement[bucket] = movement.get(bucket, 0) + amount
            created_at = txn.created_at
            if created_at.tzinfo is None:
                created_at = created_at.replace(tzinfo=timezone.utc)
            entries.append({
                "transaction_id": int(txn.id),
                "created_at": created_at.astimezone(timezone.utc).isoformat(),
                "kind": txn.kind,
                "reference_type": txn.ref_type,
                "reference_id": txn.ref_id,
                "bucket": bucket,
                "amount_toman": amount,
                "note_fa": txn.note_fa or "",
            })
    closing = {bucket: opening.get(bucket, 0) + movement.get(bucket, 0) for bucket in opening}
    return {
        "holder_type": holder_type,
        "holder_id": str(holder_id),
        "jalali_year": year,
        "jalali_month": month,
        "timezone": "Asia/Tehran",
        "period_start_utc": start.isoformat(),
        "period_end_exclusive_utc": end.isoformat(),
        "opening_by_bucket_toman": opening,
        "movement_by_bucket_toman": movement,
        "closing_by_bucket_toman": closing,
        "entries": entries,
    }


@router.get("/internal/holders/{holder_type}/{holder_id}/statement")
def internal_holder_statement(
    holder_type: str,
    holder_id: str,
    year: int = Query(..., ge=1300, le=1600),
    month: int = Query(..., ge=1, le=12),
    db: Session = Depends(get_db),
):
    if holder_type not in {"vendor", "creator"} or not holder_id or len(holder_id) > 128:
        raise HTTPException(422, detail={"code": "invalid_statement_holder", "message_fa": "حساب صورت‌حساب معتبر نیست."})
    _wallet_enabled(holder_type)
    return _statement(db, holder_type, holder_id, year, month)


@router.get("/admin/manual-adjustments")
def admin_manual_adjustments(
    status: str = Query("proposed"),
    db: Session = Depends(get_db),
    _admin: dict = Depends(require_admin),
):
    _wallet_enabled()
    if status not in {"proposed", "approved", "rejected", "all"}:
        raise HTTPException(422, detail={"code": "invalid_adjustment_status", "message_fa": "وضعیت اصلاح موجودی معتبر نیست."})
    query = select(ManualAdjustment)
    if status != "all":
        query = query.where(ManualAdjustment.status == status)
    rows = db.execute(query.order_by(ManualAdjustment.id.desc()).limit(200)).scalars().all()
    return {"adjustments": [_adjustment_out(row) for row in rows]}


@router.post("/admin/manual-adjustments")
def admin_propose_manual_adjustment(
    body: ManualAdjustmentCreateIn,
    idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=8, max_length=160),
    db: Session = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    _wallet_enabled()
    holder_id = body.holder_id.strip()
    reason = body.reason_fa.strip()
    allowed_buckets = SPENDABLE_BUCKETS[body.holder_type] - {"gift"}
    if not holder_id or not reason:
        raise HTTPException(422, detail={"code": "invalid_adjustment", "message_fa": "شناسهٔ کیف و دلیل اصلاح الزامی است."})
    if body.bucket not in allowed_buckets:
        raise HTTPException(422, detail={"code": "invalid_adjustment_bucket", "message_fa": "اصلاح دستی فقط برای سطل‌های موجودی عادی مجاز است."})
    actor = _admin_actor(admin)
    request_payload = {
        "holder_type": body.holder_type,
        "holder_id": holder_id,
        "bucket": body.bucket,
        "amount_toman": body.amount_toman,
        "reason_fa": reason,
    }
    request_hash = hashlib.sha256(json.dumps(
        request_payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    ).encode("utf-8")).hexdigest()
    try:
        key_row, is_new = _claim_idempotency(db, f"manual-adjustment:create:{idempotency_key}", request_hash)
    except (IdempotencyConflict, InvalidTransaction) as exc:
        raise HTTPException(exc.status_code, detail={"code": exc.code, "message_fa": exc.message}) from exc
    if not is_new:
        adjustment_id = (key_row.response_json or {}).get("manual_adjustment_id")
        row = db.get(ManualAdjustment, adjustment_id) if adjustment_id else None
        if row is None:
            raise HTTPException(409, detail={"code": "manual_adjustment_replay_unavailable", "message_fa": "درخواست تکراری پیدا نشد؛ با کلید تازه دوباره بررسی کنید."})
        return _adjustment_out(row)

    account = db.execute(select(WalletAccount).where(
        WalletAccount.holder_type == body.holder_type,
        WalletAccount.holder_id == holder_id,
        WalletAccount.bucket == body.bucket,
    ).with_for_update()).scalar_one_or_none()
    if account is None:
        raise HTTPException(404, detail={"code": "wallet_account_not_found", "message_fa": "حساب کیف پول پیدا نشد."})
    if account.status != "active":
        raise HTTPException(409, detail={"code": "wallet_account_frozen", "message_fa": "اصلاح حساب مسدودشده مجاز نیست."})

    row = ManualAdjustment(
        holder_type=body.holder_type,
        holder_id=holder_id,
        bucket=body.bucket,
        amount_toman=body.amount_toman,
        reason_fa=reason,
        status="proposed",
        proposed_by=actor,
    )
    db.add(row)
    db.flush()
    key_row.response_json = {"manual_adjustment_id": row.id}
    write_audit(
        db, actor_type="admin", actor_id=actor, action="manual_adjustment.proposed",
        entity="manual_adjustment", entity_id=row.id,
        after={"holder_type": row.holder_type, "holder_id": holder_id, "bucket": row.bucket,
               "amount_toman": row.amount_toman, "reason_fa": reason, "status": row.status},
    )
    db.commit()
    return _adjustment_out(row)


@router.put("/admin/manual-adjustments/{adjustment_id}/decision")
def admin_decide_manual_adjustment(
    adjustment_id: int,
    body: ManualAdjustmentDecisionIn,
    db: Session = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    _wallet_enabled()
    row = db.execute(select(ManualAdjustment).where(
        ManualAdjustment.id == adjustment_id,
    ).with_for_update()).scalar_one_or_none()
    if row is None:
        raise HTTPException(404, detail={"code": "manual_adjustment_not_found", "message_fa": "درخواست اصلاح پیدا نشد."})
    if row.status != "proposed":
        raise HTTPException(409, detail={"code": "manual_adjustment_already_decided", "message_fa": "این اصلاح قبلاً تعیین تکلیف شده است."})

    actor = _admin_actor(admin)
    if row.proposed_by == actor:
        raise HTTPException(409, detail={"code": "maker_checker_separation_required", "message_fa": "اصلاح را مدیر دیگری باید بررسی کند."})
    reason = body.reason_fa.strip()
    if body.status == "rejected" and len(reason) < 3:
        raise HTTPException(422, detail={"code": "adjustment_rejection_reason_required", "message_fa": "برای رد اصلاح، دلیل کوتاهی بنویسید."})

    before = {"status": row.status, "txn_id": row.txn_id}
    if body.status == "approved":
        account = db.execute(select(WalletAccount).where(
            WalletAccount.holder_type == row.holder_type,
            WalletAccount.holder_id == row.holder_id,
            WalletAccount.bucket == row.bucket,
        ).with_for_update()).scalar_one_or_none()
        if account is None:
            raise HTTPException(404, detail={"code": "wallet_account_not_found", "message_fa": "حساب کیف پول پیدا نشد."})
        if account.status != "active":
            raise HTTPException(409, detail={"code": "wallet_account_frozen", "message_fa": "اصلاح حساب مسدودشده مجاز نیست."})
        try:
            transaction = post_txn(
                db,
                "manual_adjustment",
                [
                    PostingSpec(row.holder_type, row.holder_id, row.bucket, int(row.amount_toman)),
                    PostingSpec("system", f"manual-adjustment-{row.id}", "adjustments", -int(row.amount_toman)),
                ],
                f"wallet:manual-adjustment:{row.id}",
                ref_type="manual_adjustment",
                ref_id=row.id,
                actor=f"system:manual-adjustment:{actor}",
                note_fa=row.reason_fa,
            )
        except (IdempotencyConflict, InsufficientBalance, InvalidTransaction) as exc:
            raise HTTPException(exc.status_code, detail={"code": exc.code, "message_fa": exc.message}) from exc
        row.status = "approved"
        row.approved_by = actor
        row.txn_id = transaction.id
        action = "manual_adjustment.approved"
    else:
        row.status = "rejected"
        action = "manual_adjustment.rejected"
    write_audit(
        db, actor_type="admin", actor_id=actor, action=action,
        entity="manual_adjustment", entity_id=row.id, before=before,
        after={"status": row.status, "txn_id": row.txn_id, "decision_reason_fa": reason},
    )
    db.commit()
    return _adjustment_out(row)
