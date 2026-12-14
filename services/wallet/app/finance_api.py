"""Vendor and creator balances, withdrawal review, and manual payout batches."""
from __future__ import annotations

import csv
import hashlib
import io
import logging
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.internal_auth import internal_headers
from app import notify_client
from app.ledger import (
    IdempotencyConflict,
    InsufficientBalance,
    InvalidTransaction,
    PostingSpec,
    capture_hold,
    create_hold,
    ensure_account,
    post_txn,
    release_hold,
    write_audit,
)
from app.gifts import (
    GiftError,
    active_campaigns_for_holder,
    campaign_out,
    create_campaign,
    decide_manual_grant,
    evaluate_topup_gifts,
    grant_out,
    request_manual_grant,
)
from app.models import (
    PayoutBatch,
    PayoutBatchItem,
    WalletAccount,
    WalletBalance,
    WalletPosting,
    WalletTransaction,
    WithdrawalRequest,
    WalletHold,
    WalletGiftCampaign,
    WalletGiftGrant,
    WalletGiftLot,
    utcnow,
)
from app.security import get_auth_payload, require_admin, require_customer

log = logging.getLogger("wallet.finance")
router = APIRouter(tags=["wallet finance"])
_TEHRAN = ZoneInfo("Asia/Tehran")


class WithdrawalCreateIn(BaseModel):
    amount_toman: int = Field(gt=0)
    requested_by: str = Field(min_length=1, max_length=128)
    idempotency_key: str = Field(min_length=8, max_length=200)


class VendorDepositIn(BaseModel):
    payment_id: int = Field(gt=0)
    amount_toman: int = Field(gt=0)


class CustomerTopupIn(BaseModel):
    amount_toman: int = Field(gt=0)


class CustomerTopupCreditIn(BaseModel):
    payment_id: int = Field(gt=0)
    amount_toman: int = Field(gt=0)


class WithdrawalDecisionIn(BaseModel):
    status: str = Field(pattern="^(approved|rejected|cancelled)$")
    reason_fa: str = Field(default="", max_length=1000)


class PayoutBatchIn(BaseModel):
    withdrawal_ids: list[int] | None = Field(default=None, max_length=500)


class PayoutBatchApprovalIn(BaseModel):
    reason_fa: str = Field(default="", max_length=1000)


class PayoutItemResultIn(BaseModel):
    status: str = Field(pattern="^(paid|failed)$")
    bank_reference: str = Field(default="", max_length=128)
    reason_fa: str = Field(default="", max_length=1000)


class GiftCampaignIn(BaseModel):
    name_fa: str = Field(min_length=2, max_length=160)
    holder_types: list[str] = Field(min_length=1, max_length=3)
    trigger: str = Field(pattern="^(topup_bonus|manual_grant)$")
    bonus_bp: int | None = Field(default=None, gt=0)
    fixed_amount: int | None = Field(default=None, gt=0)
    min_topup_toman: int | None = Field(default=None, gt=0)
    max_bonus_per_txn: int | None = Field(default=None, gt=0)
    max_bonus_per_holder: int | None = Field(default=None, gt=0)
    total_budget_toman: int | None = Field(default=None, gt=0)
    starts_on: str = Field(min_length=10, max_length=10)
    ends_on: str = Field(min_length=10, max_length=10)
    gift_valid_days: int | None = Field(default=None, gt=0)
    active: bool = False


class GiftCampaignActiveIn(BaseModel):
    active: bool


class ManualGiftGrantIn(BaseModel):
    holder_type: str = Field(pattern="^(customer|vendor|creator)$")
    holder_id: str = Field(min_length=1, max_length=128)
    request_key: str = Field(min_length=8, max_length=120)


class GiftGrantDecisionIn(BaseModel):
    status: str = Field(pattern="^(approved|rejected)$")
    reason_fa: str = Field(default="", max_length=1000)


def _fa_error(status: int, code: str, message: str):
    raise HTTPException(status, detail={"code": code, "message_fa": message})


def _feature(holder_type: str) -> None:
    enabled = settings.feature_wallet and (
        settings.feature_wallet_vendor if holder_type == "vendor" else settings.feature_wallet_creator
    )
    if not enabled:
        _fa_error(503, "wallet_unavailable", "اطلاعات مالی فعلاً در دسترس نیست.")


def _payouts_enabled() -> None:
    if not settings.feature_wallet or not (settings.feature_wallet_vendor or settings.feature_wallet_creator):
        _fa_error(503, "wallet_unavailable", "امکانات برداشت کیف پول فعلاً در دسترس نیست.")


def _gifts_enabled() -> None:
    if not settings.feature_wallet or not settings.feature_wallet_gifts:
        _fa_error(503, "wallet_gifts_unavailable", "هدیهٔ کیف پول فعلاً در دسترس نیست.")


def _enabled_payout_holders() -> tuple[str, ...]:
    holders = []
    if settings.feature_wallet and settings.feature_wallet_vendor:
        holders.append("vendor")
    if settings.feature_wallet and settings.feature_wallet_creator:
        holders.append("creator")
    return tuple(holders)


def _stored_idempotency(holder_type: str, holder_id: str, key: str) -> str:
    if not key or len(key) > 200:
        _fa_error(422, "idempotency_key_required", "کلید تکرارنشدن درخواست الزامی است.")
    digest = hashlib.sha256(f"{holder_type}:{holder_id}:{key}".encode()).hexdigest()
    return f"withdrawal:{digest}"


def _account_for_payout(holder_type: str, holder_id: str) -> dict:
    if not settings.internal_api_token:
        _fa_error(503, "payout_account_unavailable", "اطلاعات حساب تسویه فعلاً در دسترس نیست.")
    if holder_type == "vendor":
        base = settings.vendor_service_url.rstrip("/")
        path, param = "/internal/payout-accounts", "catalog_vendor_ids"
    else:
        base = settings.creator_service_url.rstrip("/")
        path, param = "/internal/payout-accounts", "creator_ids"
    try:
        with httpx.Client(timeout=10, headers=internal_headers()) as client:
            response = client.get(base + path, params={param: holder_id})
        if response.status_code != 200:
            return {}
        accounts = response.json().get("accounts") or {}
        return accounts.get(str(holder_id)) or {}
    except (httpx.HTTPError, ValueError, AttributeError) as exc:
        log.warning("payout-account lookup failed for %s", holder_type)
        return {}


def _mask_iban(iban: str) -> str:
    digits = "".join(ch for ch in str(iban or "") if ch.isdigit())
    if len(digits) < 4:
        return ""
    return f"IR•••• •••• •••• •••• •••• {digits[-4:]}"


def _withdrawal_out(row: WithdrawalRequest) -> dict:
    return {
        "id": row.id,
        "holder_type": row.holder_type,
        "holder_id": row.holder_id,
        "amount_toman": int(row.amount_toman),
        "status": row.status,
        "iban_masked": row.iban_snapshot_masked,
        "review_note": row.review_note,
        "requested_by": row.requested_by,
        "reviewed_by": row.reviewed_by,
        "reviewed_at": row.reviewed_at.isoformat() if row.reviewed_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def _admin_withdrawal_out(db: Session, row: WithdrawalRequest) -> dict:
    balance = db.execute(
        select(WalletBalance.balance_toman)
        .join(WalletAccount, WalletAccount.id == WalletBalance.account_id)
        .where(
            WalletAccount.holder_type == row.holder_type,
            WalletAccount.holder_id == row.holder_id,
            WalletAccount.bucket == "available",
        )
    ).scalar_one_or_none()
    return {**_withdrawal_out(row), "available_toman": int(balance or 0)}


def request_withdrawal(
    db: Session,
    *,
    holder_type: str,
    holder_id: str,
    amount_toman: int,
    idempotency_key: str,
    requested_by: str,
) -> WithdrawalRequest:
    """Reserve only available funds and save no unmasked bank details in wallet."""
    _feature(holder_type)
    holder_id = str(holder_id)
    scoped_key = _stored_idempotency(holder_type, holder_id, idempotency_key)
    existing = db.query(WithdrawalRequest).filter_by(idempotency_key=scoped_key).first()
    if existing:
        if existing.holder_type != holder_type or existing.holder_id != holder_id or existing.amount_toman != amount_toman:
            _fa_error(409, "idempotency_conflict", "این کلید قبلاً برای درخواست دیگری استفاده شده است.")
        return existing
    minimum = settings.withdraw_min_toman
    if amount_toman <= 0 or minimum is not None and amount_toman < minimum:
        _fa_error(422, "withdrawal_below_minimum", "مبلغ درخواست برداشت از حداقل مجاز کمتر است.")
    payout_account = _account_for_payout(holder_type, holder_id)
    if not payout_account.get("iban"):
        _fa_error(409, "payout_account_missing", "ابتدا حساب بانکی معتبر برای تسویه ثبت کنید.")
    now = datetime.now(timezone.utc)
    expires_at = (
        now + timedelta(hours=max(1, settings.withdrawal_request_ttl_hours))
        if settings.withdrawal_request_ttl_hours is not None
        else datetime.max.replace(tzinfo=timezone.utc)
    )
    try:
        hold = create_hold(
            db,
            holder_type=holder_type,
            holder_id=holder_id,
            purpose="withdrawal",
            amount_toman=amount_toman,
            idempotency_key=scoped_key,
            expires_at=expires_at,
            ref_id=scoped_key,
            actor=f"user:{requested_by}",
        )
        row = WithdrawalRequest(
            holder_type=holder_type,
            holder_id=holder_id,
            amount_toman=amount_toman,
            status="requested",
            hold_id=hold.id,
            iban_snapshot_masked=_mask_iban(payout_account.get("iban") or ""),
            requested_by=str(requested_by)[:128],
            review_note="",
            idempotency_key=scoped_key,
        )
        db.add(row)
        db.flush()
        # create_hold serializes requests by locking the holder's available balance.
        # Check the per-day caps after taking that lock so concurrent requests cannot
        # both pass against the same earlier count/total.
        if settings.withdraw_max_per_day_toman is not None or settings.withdraw_max_requests_per_day is not None:
            local_now = datetime.now(_TEHRAN)
            start = local_now.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
            end = (local_now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)).astimezone(timezone.utc)
            query = db.query(WithdrawalRequest).filter(
                WithdrawalRequest.holder_type == holder_type,
                WithdrawalRequest.holder_id == holder_id,
                WithdrawalRequest.created_at >= start,
                WithdrawalRequest.created_at < end,
            )
            if settings.withdraw_max_requests_per_day is not None and query.count() > settings.withdraw_max_requests_per_day:
                _fa_error(409, "withdrawal_daily_count_limit", "سقف تعداد درخواست برداشت امروز تکمیل شده است.")
            if settings.withdraw_max_per_day_toman is not None:
                total = query.with_entities(func.coalesce(func.sum(WithdrawalRequest.amount_toman), 0)).scalar() or 0
                if int(total) > settings.withdraw_max_per_day_toman:
                    _fa_error(409, "withdrawal_daily_amount_limit", "مبلغ از سقف برداشت روزانه بیشتر است.")
        write_audit(db, actor_type="user", actor_id=requested_by, action="withdrawal.requested",
                    entity="withdrawal", entity_id=row.id,
                    after={"holder_type": holder_type, "holder_id": holder_id, "amount_toman": amount_toman,
                           "status": row.status, "iban_masked": row.iban_snapshot_masked})
        db.commit()
        db.refresh(row)
        return row
    except HTTPException:
        db.rollback()
        raise
    except IdempotencyConflict as exc:
        db.rollback()
        _fa_error(409, "idempotency_conflict", str(exc))
    except (InsufficientBalance, InvalidTransaction) as exc:
        db.rollback()
        _fa_error(409, getattr(exc, "code", "insufficient_available_balance"), str(exc))
    except IntegrityError:
        db.rollback()
        existing = db.query(WithdrawalRequest).filter_by(idempotency_key=scoped_key).first()
        if existing and existing.amount_toman == amount_toman and existing.holder_id == holder_id:
            return existing
        _fa_error(409, "idempotency_conflict", "این کلید قبلاً برای درخواست دیگری استفاده شده است.")


def _holder_finance(db: Session, holder_type: str, holder_id: str) -> dict:
    accounts = db.execute(
        select(WalletAccount.bucket, WalletBalance.balance_toman)
        .join(WalletBalance, WalletBalance.account_id == WalletAccount.id)
        .where(WalletAccount.holder_type == holder_type, WalletAccount.holder_id == str(holder_id))
    ).all()
    raw_balances = {bucket: int(amount) for bucket, amount in accounts}
    clearing = db.execute(
        select(WalletBalance.balance_toman).join(WalletAccount, WalletAccount.id == WalletBalance.account_id)
        .where(WalletAccount.holder_type == "system",
               WalletAccount.holder_id == f"payout_clearing:{holder_type}:{holder_id}",
               WalletAccount.bucket == "clearing")
    ).scalar_one_or_none()
    entries = []
    rows = (db.query(WalletPosting, WalletTransaction, WalletAccount.bucket)
            .join(WalletTransaction, WalletTransaction.id == WalletPosting.txn_id)
            .join(WalletAccount, WalletAccount.id == WalletPosting.account_id)
            .filter(WalletAccount.holder_type == holder_type, WalletAccount.holder_id == str(holder_id))
            .order_by(WalletPosting.id.desc()).limit(100).all())
    for posting, txn, bucket in rows:
        try:
            order_id = int(txn.ref_id) if txn.ref_type == "order" and txn.ref_id else 0
        except ValueError:
            order_id = 0
        entries.append({
            "id": posting.id,
            "txn_id": txn.id,
            "order_id": order_id,
            "vendor_order_id": None,
            "channel": None,
            "kind": txn.kind,
            "kind_fa": txn.note_fa or txn.kind,
            "amount_toman": int(posting.amount_toman),
            "status": "posted",
            "payable_at": None,
            "payout_id": None,
            "note_fa": txn.note_fa or "",
            "created_at": txn.created_at.isoformat() if txn.created_at else None,
            "bucket": bucket,
        })
    payouts = (db.query(WithdrawalRequest, PayoutBatchItem)
               .outerjoin(PayoutBatchItem, PayoutBatchItem.withdrawal_id == WithdrawalRequest.id)
               .filter(WithdrawalRequest.holder_type == holder_type, WithdrawalRequest.holder_id == str(holder_id))
               .order_by(WithdrawalRequest.id.desc()).limit(30).all())
    return {
        "balances": {
            "pending": raw_balances.get("pending", 0),
            "payable": raw_balances.get("available", 0),
            "in_payout": raw_balances.get("reserved", 0),
            "paid": int(clearing or 0),
            "deposit": raw_balances.get("deposit", 0),
            "gift": raw_balances.get("gift", 0),
            "refund": raw_balances.get("refund", 0),
            "topup": raw_balances.get("topup", 0),
            "debt_toman": max(0, -int(raw_balances.get("available", 0))),
        },
        "totals": {"sales": 0, "commission": 0, "service_fees": 0, "shipping": 0, "refunds": 0, "adjustments": 0},
        "entries": entries,
        "payouts": [{
            "id": row.id,
            "amount_toman": int(row.amount_toman),
            "status": row.status,
            "bank_reference": item.bank_reference if item else "",
            "paid_at": item.paid_at.isoformat() if item and item.paid_at else None,
            "created_at": row.created_at.isoformat() if row.created_at else None,
            "breakdown": {},
            "iban_masked": row.iban_snapshot_masked,
        } for row, item in payouts],
        "withdrawal_rules": {
            "min_toman": settings.withdraw_min_toman,
            "max_per_day_toman": settings.withdraw_max_per_day_toman,
            "max_requests_per_day": settings.withdraw_max_requests_per_day,
        },
        "wallet_mode": True,
        "withdrawals_enabled": bool(settings.feature_wallet and (
            settings.feature_wallet_vendor if holder_type == "vendor" else settings.feature_wallet_creator
        )),
        "rules": {
            "payable_after_days": settings.payable_after_days,
            "min_payout_toman": settings.withdraw_min_toman,
            "note_fa": "موجودی دفتر کیف پول بر پایهٔ ثبت‌های مالی تغییرناپذیر نمایش داده می‌شود.",
        },
        "gift_campaigns": active_campaigns_for_holder(db, holder_type),
    }


def book_vendor_deposit(db: Session, *, vendor_id: str | int, payment_id: int, amount_toman: int) -> dict:
    """Record a verified gateway deposit once, then offset vendor debt from deposit funds."""
    vendor_id = str(vendor_id)
    if not vendor_id or int(amount_toman) <= 0 or int(payment_id) <= 0:
        raise InvalidTransaction("واریز فروشنده نامعتبر است")
    # Lock all balances in the ledger's global account_id order before reading
    # debt. This keeps simultaneous deposits and incoming seller earnings from
    # over-offsetting a debt that another transaction has already reduced.
    accounts = [
        ensure_account(db, "vendor", vendor_id, "available"),
        ensure_account(db, "vendor", vendor_id, "deposit"),
        ensure_account(db, "system", "payment-clearing", "clearing"),
    ]
    locked = db.execute(
        select(WalletBalance)
        .where(WalletBalance.account_id.in_([account.id for account in accounts]))
        .order_by(WalletBalance.account_id.asc())
        .with_for_update()
    ).scalars().all()
    locked_by_account = {row.account_id: row for row in locked}
    deposit_txn = post_txn(
        db,
        "deposit",
        [
            PostingSpec("vendor", vendor_id, "deposit", int(amount_toman)),
            PostingSpec("system", "payment-clearing", "clearing", -int(amount_toman)),
        ],
        f"payment:{int(payment_id)}",
        ref_type="payment",
        ref_id=str(int(payment_id)),
        holder_type="vendor",
        holder_id=vendor_id,
        actor="system:payments",
        note_fa="واریز فروشنده از درگاه پرداخت",
    )
    offset_toman = 0
    if settings.auto_offset_debt_from_deposit:
        available_account, deposit_account, _ = accounts
        debt_toman = max(0, -int(locked_by_account[available_account.id].balance_toman))
        deposit_toman = max(0, int(locked_by_account[deposit_account.id].balance_toman))
        offset_toman = min(debt_toman, deposit_toman)
        if offset_toman:
            post_txn(
                db,
                "debt_offset",
                [
                    PostingSpec("vendor", vendor_id, "deposit", -offset_toman),
                    PostingSpec("vendor", vendor_id, "available", offset_toman),
                ],
                f"payment:{int(payment_id)}:debt_offset",
                ref_type="payment",
                ref_id=str(int(payment_id)),
                holder_type="vendor",
                holder_id=vendor_id,
                actor="system:wallet-debt-offset",
                note_fa="تسویهٔ خودکار بدهی فروشنده از واریز",
            )
    db.flush()
    available = _balance_for(db, "vendor", vendor_id, "available")
    deposit = _balance_for(db, "vendor", vendor_id, "deposit")
    return {
        "payment_id": int(payment_id),
        "transaction_id": int(deposit_txn.id),
        "credited_toman": int(amount_toman),
        "debt_offset_toman": int(offset_toman),
        "debt_toman": max(0, -available),
        "deposit_toman": deposit,
    }


def _balance_for(db: Session, holder_type: str, holder_id: str, bucket: str) -> int:
    value = db.execute(
        select(WalletBalance.balance_toman)
        .join(WalletAccount, WalletAccount.id == WalletBalance.account_id)
        .where(WalletAccount.holder_type == holder_type, WalletAccount.holder_id == str(holder_id),
               WalletAccount.bucket == bucket)
    ).scalar_one_or_none()
    return int(value or 0)


def _customer_wallet_state(db: Session, holder_id: str) -> dict:
    rows = db.execute(
        select(WalletAccount.bucket, WalletBalance.balance_toman)
        .join(WalletBalance, WalletBalance.account_id == WalletAccount.id)
        .where(WalletAccount.holder_type == "customer", WalletAccount.holder_id == str(holder_id))
    ).all()
    balances = {str(bucket): int(amount or 0) for bucket, amount in rows}
    now = utcnow()
    available_gifts = db.execute(
        select(func.coalesce(func.sum(WalletGiftLot.remaining_toman), 0))
        .join(WalletAccount, WalletAccount.id == WalletGiftLot.account_id)
        .where(
            WalletAccount.holder_type == "customer",
            WalletAccount.holder_id == str(holder_id),
            WalletAccount.bucket == "gift",
            WalletGiftLot.remaining_toman > 0,
            (WalletGiftLot.expires_at.is_(None)) | (WalletGiftLot.expires_at > now),
        )
    ).scalar_one()
    balances["gift"] = int(available_gifts or 0)
    total = sum(balances.values())
    unlimited = settings.topup_unlimited
    minimum = settings.topup_min_toman
    maximum = settings.topup_max_toman
    ceiling = settings.wallet_max_balance_toman
    if unlimited:
        minimum = int(minimum) if minimum is not None else 1
        maximum = None
        ceiling = None
        configured = True
        max_charge = None
    else:
        configured = (
            minimum is not None and maximum is not None and ceiling is not None
            and int(minimum) > 0 and int(maximum) >= int(minimum) and int(ceiling) > 0
        )
        headroom = max(0, int(ceiling) - total) if ceiling is not None else 0
        max_charge = min(int(maximum), headroom) if configured else 0
    topup_enabled = bool(
        settings.feature_wallet and settings.feature_wallet_customer_topup
        and configured and (unlimited or max_charge >= int(minimum))
    )
    return {
        "wallet_enabled": bool(settings.feature_wallet),
        "pay_orders_enabled": bool(settings.feature_wallet and settings.feature_wallet_pay_orders),
        "balance_toman": total,
        "balances": {bucket: balances.get(bucket, 0) for bucket in ("topup", "gift", "refund")},
        "topup": {
            "enabled": topup_enabled,
            "min_toman": int(minimum) if minimum is not None else None,
            "max_toman": max_charge,
            "max_balance_toman": int(ceiling) if ceiling is not None else None,
        },
    }


def _validate_customer_topup(db: Session, holder_id: str, amount_toman: int) -> dict:
    state = _customer_wallet_state(db, holder_id)
    topup = state["topup"]
    if not topup["enabled"]:
        _fa_error(503, "customer_topup_unavailable", "شارژ کیف پول فعلاً فعال نیست یا سقف‌های آن تنظیم نشده‌اند.")
    amount = int(amount_toman)
    if amount < topup["min_toman"]:
        _fa_error(422, "topup_below_minimum", "مبلغ شارژ از حداقل مجاز کمتر است.")
    if topup["max_toman"] is not None and amount > topup["max_toman"]:
        _fa_error(422, "topup_above_limit", "مبلغ شارژ از سقف مجاز این کیف پول بیشتر است.")
    return {"allowed": True, "amount_toman": amount, "balance_toman": state["balance_toman"],
            "max_balance_toman": topup["max_balance_toman"]}


def book_customer_topup(db: Session, *, customer_id: str | int, payment_id: int, amount_toman: int) -> dict:
    """Credit gateway-confirmed funds exactly once to the non-withdrawable customer topup bucket."""
    customer_id = str(customer_id)
    amount = int(amount_toman)
    if not customer_id or not customer_id.isdigit() or amount <= 0 or int(payment_id) <= 0:
        raise InvalidTransaction("شارژ کیف پول مشتری نامعتبر است")
    topup_account = ensure_account(db, "customer", customer_id, "topup")
    clearing_account = ensure_account(db, "system", "payment-clearing", "clearing")
    account_ids = [topup_account.id, clearing_account.id]
    locked = db.execute(
        select(WalletBalance)
        .where(WalletBalance.account_id.in_(account_ids))
        .order_by(WalletBalance.account_id.asc())
        .with_for_update()
    ).scalars().all()
    txn = post_txn(
        db,
        "customer_topup",
        [
            PostingSpec("customer", customer_id, "topup", amount),
            PostingSpec("system", "payment-clearing", "clearing", -amount),
        ],
        f"payment:{int(payment_id)}",
        ref_type="payment",
        ref_id=str(int(payment_id)),
        holder_type="customer",
        holder_id=customer_id,
        actor="system:payments",
        note_fa="شارژ کیف پول مشتری از درگاه پرداخت",
    )
    db.flush()
    balances = _customer_wallet_state(db, customer_id)
    ceiling = balances["topup"]["max_balance_toman"]
    return {
        "payment_id": int(payment_id),
        "transaction_id": int(txn.id),
        "credited_toman": amount,
        "balance_toman": balances["balance_toman"],
        "max_balance_exceeded": ceiling is not None and balances["balance_toman"] > ceiling,
    }


@router.get("/me/finance")
def customer_finance(db: Session = Depends(get_db), payload: dict = Depends(require_customer)):
    if not settings.feature_wallet:
        _fa_error(503, "wallet_unavailable", "کیف پول فعلاً در دسترس نیست.")
    try:
        customer_id = str(int(payload.get("sub")))
    except (TypeError, ValueError):
        raise HTTPException(401, "Invalid customer identity")
    return {**_customer_wallet_state(db, customer_id),
            "gift_campaigns": active_campaigns_for_holder(db, "customer")}


@router.post("/internal/holders/customer/{holder_id}/topup-policy")
def internal_customer_topup_policy(holder_id: str, body: CustomerTopupIn, db: Session = Depends(get_db)):
    if not holder_id.isdigit():
        _fa_error(422, "invalid_customer", "شناسهٔ مشتری معتبر نیست.")
    return _validate_customer_topup(db, holder_id, body.amount_toman)


@router.post("/internal/holders/customer/{holder_id}/topups")
def internal_customer_topup(holder_id: str, body: CustomerTopupCreditIn, db: Session = Depends(get_db)):
    try:
        result = book_customer_topup(db, customer_id=holder_id, payment_id=body.payment_id,
                                     amount_toman=body.amount_toman)
        result["gift"] = evaluate_topup_gifts(
            db, holder_type="customer", holder_id=holder_id,
            payment_id=body.payment_id, amount_toman=body.amount_toman,
        )
        db.commit()
        if int((result.get("gift") or {}).get("gifted_toman") or 0) > 0:
            notify_client.customer_credit(
                int(holder_id), int(result["gift"]["gifted_toman"]),
                reference_key=f"wallet-credit:topup-gift:{int(body.payment_id)}",
            )
        return result
    except GiftError as exc:
        db.rollback()
        _fa_error(exc.status_code, exc.code, exc.message_fa)
    except (IdempotencyConflict, InsufficientBalance, InvalidTransaction) as exc:
        db.rollback()
        _fa_error(exc.status_code, exc.code, str(exc))


@router.post("/internal/holders/{holder_type}/{holder_id}/withdrawals")
def internal_request_withdrawal(
    holder_type: str,
    holder_id: str,
    body: WithdrawalCreateIn,
    db: Session = Depends(get_db),
):
    if holder_type not in {"vendor", "creator"}:
        _fa_error(422, "invalid_withdrawal_holder", "برداشت فقط برای فروشنده و تولیدکننده فعال است.")
    row = request_withdrawal(db, holder_type=holder_type, holder_id=holder_id,
        amount_toman=body.amount_toman, idempotency_key=body.idempotency_key, requested_by=body.requested_by)
    notify_client.withdrawal_status(row, status="requested")
    notify_client.staff_withdrawal_request(row)
    return _withdrawal_out(row)


@router.post("/internal/holders/vendor/{holder_id}/deposits")
def internal_vendor_deposit(holder_id: str, body: VendorDepositIn, db: Session = Depends(get_db)):
    _feature("vendor")
    try:
        result = book_vendor_deposit(
            db, vendor_id=holder_id, payment_id=body.payment_id, amount_toman=body.amount_toman,
        )
        result["gift"] = evaluate_topup_gifts(
            db, holder_type="vendor", holder_id=holder_id,
            payment_id=body.payment_id, amount_toman=body.amount_toman,
        )
        db.commit()
        return result
    except GiftError as exc:
        db.rollback()
        _fa_error(exc.status_code, exc.code, exc.message_fa)
    except (IdempotencyConflict, InsufficientBalance, InvalidTransaction) as exc:
        db.rollback()
        _fa_error(exc.status_code, exc.code, str(exc))


@router.get("/internal/holders/vendor/{holder_id}/debt-status")
def internal_vendor_debt_status(holder_id: str, db: Session = Depends(get_db)):
    _feature("vendor")
    debt_toman = max(0, -_balance_for(db, "vendor", holder_id, "available"))
    listing_limit = settings.debt_block_new_listings_above_toman
    hide_limit = settings.debt_hide_products_above_toman
    return {
        "vendor_id": str(holder_id),
        "debt_toman": debt_toman,
        "can_create_listing": listing_limit is None or debt_toman <= int(listing_limit),
        "hide_products": hide_limit is not None and debt_toman > int(hide_limit),
        "reminder_days": settings.debt_reminder_days,
    }


@router.get("/internal/holders/{holder_type}/{holder_id}/finance")
def internal_holder_finance(holder_type: str, holder_id: str, db: Session = Depends(get_db)):
    if holder_type not in {"vendor", "creator"}:
        _fa_error(422, "invalid_finance_holder", "نوع کیف مالی معتبر نیست.")
    _feature(holder_type)
    return _holder_finance(db, holder_type, holder_id)


@router.get("/admin/gift-campaigns")
def admin_gift_campaigns(db: Session = Depends(get_db), _admin: dict = Depends(require_admin)):
    _gifts_enabled()
    rows = db.execute(select(WalletGiftCampaign).order_by(WalletGiftCampaign.id.desc()).limit(200)).scalars().all()
    return {"campaigns": [campaign_out(row) for row in rows]}


@router.post("/admin/gift-campaigns")
def admin_create_gift_campaign(
    body: GiftCampaignIn,
    db: Session = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    _gifts_enabled()
    actor = str(admin.get("sub") or admin.get("email") or "admin")[:128]
    try:
        row = create_campaign(db, values=body.model_dump(), actor=actor)
        db.commit()
        db.refresh(row)
        return campaign_out(row)
    except GiftError as exc:
        db.rollback()
        _fa_error(exc.status_code, exc.code, exc.message_fa)


@router.put("/admin/gift-campaigns/{campaign_id}/active")
def admin_set_gift_campaign_active(
    campaign_id: int,
    body: GiftCampaignActiveIn,
    db: Session = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    _gifts_enabled()
    row = db.execute(select(WalletGiftCampaign).where(WalletGiftCampaign.id == campaign_id).with_for_update()).scalar_one_or_none()
    if row is None:
        _fa_error(404, "gift_campaign_not_found", "کمپین هدیه پیدا نشد.")
    actor = str(admin.get("sub") or admin.get("email") or "admin")[:128]
    before = {"active": bool(row.active)}
    row.active = body.active
    write_audit(db, actor_type="admin", actor_id=actor, action="gift_campaign.activated" if row.active else "gift_campaign.deactivated",
                entity="gift_campaign", entity_id=row.id, before=before, after={"active": row.active})
    db.commit()
    db.refresh(row)
    return campaign_out(row)


@router.get("/admin/gift-grants")
def admin_gift_grants(
    status: str | None = Query(default=None, pattern="^(proposed|credited|rejected)$"),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
    _admin: dict = Depends(require_admin),
):
    _gifts_enabled()
    query = select(WalletGiftGrant).order_by(WalletGiftGrant.id.desc()).limit(limit)
    if status:
        query = query.where(WalletGiftGrant.status == status)
    return {"grants": [grant_out(row) for row in db.execute(query).scalars().all()]}


@router.post("/admin/gift-campaigns/{campaign_id}/grants")
def admin_create_manual_gift_grant(
    campaign_id: int,
    body: ManualGiftGrantIn,
    db: Session = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    _gifts_enabled()
    actor = str(admin.get("sub") or admin.get("email") or "admin")[:128]
    try:
        row = request_manual_grant(db, campaign_id=campaign_id, holder_type=body.holder_type,
                                   holder_id=body.holder_id, request_key=body.request_key, actor=actor)
        db.commit()
        db.refresh(row)
        return grant_out(row)
    except GiftError as exc:
        db.rollback()
        _fa_error(exc.status_code, exc.code, exc.message_fa)
    except (InsufficientBalance, InvalidTransaction, IdempotencyConflict) as exc:
        db.rollback()
        _fa_error(exc.status_code, exc.code, str(exc))


@router.put("/admin/gift-grants/{grant_id}/decision")
def admin_decide_manual_gift_grant(
    grant_id: int,
    body: GiftGrantDecisionIn,
    db: Session = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    _gifts_enabled()
    actor = str(admin.get("sub") or admin.get("email") or "admin")[:128]
    try:
        row = decide_manual_grant(db, grant_id=grant_id, status=body.status,
                                  reason_fa=body.reason_fa, actor=actor)
        db.commit()
        db.refresh(row)
        return grant_out(row)
    except GiftError as exc:
        db.rollback()
        _fa_error(exc.status_code, exc.code, exc.message_fa)
    except (InsufficientBalance, InvalidTransaction, IdempotencyConflict) as exc:
        db.rollback()
        _fa_error(exc.status_code, exc.code, str(exc))


@router.get("/admin/withdrawals")
def admin_withdrawals(
    status: str | None = None,
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
    _admin: dict = Depends(require_admin),
):
    _payouts_enabled()
    query = db.query(WithdrawalRequest).filter(WithdrawalRequest.holder_type.in_(_enabled_payout_holders()))
    if status:
        query = query.filter(WithdrawalRequest.status == status)
    rows = query.order_by(WithdrawalRequest.created_at.asc(), WithdrawalRequest.id.asc()).limit(limit).all()
    return {"withdrawals": [_admin_withdrawal_out(db, row) for row in rows]}


@router.put("/admin/withdrawals/{withdrawal_id}")
def decide_withdrawal(
    withdrawal_id: int,
    body: WithdrawalDecisionIn,
    db: Session = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    row = db.execute(select(WithdrawalRequest).where(WithdrawalRequest.id == withdrawal_id).with_for_update()).scalar_one_or_none()
    if row is None:
        _fa_error(404, "withdrawal_not_found", "درخواست برداشت پیدا نشد.")
    _feature(row.holder_type)
    if body.status == "rejected" and len(body.reason_fa.strip()) < 3:
        _fa_error(422, "review_reason_required", "برای رد برداشت، دلیل فارسی لازم است.")
    if row.status != "requested":
        _fa_error(409, "withdrawal_already_reviewed", "این درخواست قبلاً بررسی شده است.")
    actor = str(admin.get("sub") or admin.get("email") or "admin")[:128]
    if settings.maker_checker_enabled and row.requested_by == actor:
        _fa_error(409, "maker_checker_separation_required", "درخواست را فرد دیگری باید بررسی کند.")
    hold = db.get(WalletHold, row.hold_id)
    if not hold or hold.status != "active":
        _fa_error(409, "withdrawal_hold_expired", "رزرو این درخواست منقضی شده است.")
    before = {"status": row.status, "review_note": row.review_note}
    if body.status in {"rejected", "cancelled"}:
        release_hold(db, hold.id)
    row.status = body.status
    row.review_note = body.reason_fa.strip()
    row.reviewed_by = actor
    row.reviewed_at = datetime.now(timezone.utc)
    write_audit(db, actor_type="admin", actor_id=actor, action=f"withdrawal.{body.status}",
                entity="withdrawal", entity_id=row.id, before=before,
                after={"status": row.status, "reason_fa": row.review_note})
    db.commit()
    db.refresh(row)
    notify_client.withdrawal_status(row)
    return _withdrawal_out(row)


@router.get("/admin/payout-batches")
def list_payout_batches(db: Session = Depends(get_db), _admin: dict = Depends(require_admin)):
    _payouts_enabled()
    batches = db.query(PayoutBatch).order_by(PayoutBatch.id.desc()).limit(100).all()
    enabled_holders = set(_enabled_payout_holders())
    visible = []
    for row in batches:
        holder_types = set(db.execute(
            select(WithdrawalRequest.holder_type)
            .join(PayoutBatchItem, PayoutBatchItem.withdrawal_id == WithdrawalRequest.id)
            .where(PayoutBatchItem.batch_id == row.id)
        ).scalars().all())
        if holder_types and holder_types.issubset(enabled_holders):
            visible.append(row)
    return {"batches": [{"id": row.id, "status": row.status, "total_toman": int(row.total_toman),
                         "items_count": row.items_count, "created_by": row.created_by,
                         "approved_by": row.approved_by,
                         "created_at": row.created_at.isoformat() if row.created_at else None}
                        for row in visible]}


@router.post("/admin/payout-batches")
def create_payout_batch(body: PayoutBatchIn, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    _payouts_enabled()
    query = db.query(WithdrawalRequest).filter(
        WithdrawalRequest.status == "approved",
        WithdrawalRequest.holder_type.in_(_enabled_payout_holders()),
    ).order_by(WithdrawalRequest.id.asc()).with_for_update()
    if body.withdrawal_ids is not None:
        if len(set(body.withdrawal_ids)) != len(body.withdrawal_ids):
            _fa_error(422, "duplicate_withdrawal_id", "درخواست تکراری در دسته وجود دارد.")
        query = query.filter(WithdrawalRequest.id.in_(body.withdrawal_ids))
    rows = query.all()
    if not rows:
        _fa_error(409, "no_approved_withdrawals", "درخواست تأییدشده‌ای برای ساخت دسته وجود ندارد.")
    total = sum(int(row.amount_toman) for row in rows)
    if settings.withdrawal_batch_min_toman is not None and total < settings.withdrawal_batch_min_toman:
        _fa_error(409, "payout_batch_below_minimum", "جمع مبلغ دسته از حداقل مجاز کمتر است.")
    actor = str(admin.get("sub") or admin.get("email") or "admin")[:128]
    batch = PayoutBatch(adapter=settings.payout_adapter, status="draft", created_by=actor,
                        approved_by=actor if not settings.maker_checker_enabled else None,
                        total_toman=total, items_count=len(rows))
    db.add(batch)
    db.flush()
    for withdrawal in rows:
        withdrawal.status = "batched"
        db.add(PayoutBatchItem(batch_id=batch.id, withdrawal_id=withdrawal.id,
                               amount_toman=withdrawal.amount_toman, status="pending"))
    write_audit(db, actor_type="admin", actor_id=actor, action="payout_batch.created",
                entity="payout_batch", entity_id=batch.id,
                after={"status": batch.status, "items_count": batch.items_count, "total_toman": batch.total_toman})
    db.commit()
    for withdrawal in rows:
        notify_client.withdrawal_status(withdrawal, status="batched")
    return {"id": batch.id, "status": batch.status, "items_count": batch.items_count, "total_toman": total}


@router.put("/admin/payout-batches/{batch_id}/approve")
def approve_payout_batch(
    batch_id: int,
    body: PayoutBatchApprovalIn,
    db: Session = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    _payouts_enabled()
    batch = db.execute(select(PayoutBatch).where(PayoutBatch.id == batch_id).with_for_update()).scalar_one_or_none()
    if batch is None:
        _fa_error(404, "payout_batch_not_found", "دسته واریز پیدا نشد.")
    if batch.status != "draft" or batch.exported_at is not None:
        _fa_error(409, "payout_batch_not_approvable", "فقط دستهٔ پیش‌نویس قابل تأیید است.")
    batch_items = db.execute(
        select(PayoutBatchItem, WithdrawalRequest)
        .join(WithdrawalRequest, WithdrawalRequest.id == PayoutBatchItem.withdrawal_id)
        .where(PayoutBatchItem.batch_id == batch.id)
        .order_by(PayoutBatchItem.id.asc()).with_for_update()
    ).all()
    if not batch_items or any(item.status != "pending" for item, _ in batch_items):
        _fa_error(409, "payout_batch_not_approvable", "دستهٔ خالی یا تعیین‌تکلیف‌شده قابل تأیید نیست.")
    holder_types = {withdrawal.holder_type for _, withdrawal in batch_items}
    if not holder_types:
        _fa_error(409, "payout_batch_empty", "دستهٔ خالی قابل تأیید نیست.")
    for holder_type in holder_types:
        _feature(holder_type)
    # Keep the draft and its membership stable until the approval is committed.
    db.flush()
    actor = str(admin.get("sub") or admin.get("email") or "admin")[:128]
    if settings.maker_checker_enabled and batch.created_by == actor:
        _fa_error(409, "maker_checker_separation_required", "دسته را فرد دیگری باید تأیید کند.")
    if batch.approved_by and batch.approved_by != actor:
        _fa_error(409, "payout_batch_already_approved", "این دسته قبلاً توسط فرد دیگری تأیید شده است.")
    batch.approved_by = actor
    write_audit(db, actor_type="admin", actor_id=actor, action="payout_batch.approved",
                entity="payout_batch", entity_id=batch.id,
                after={"approved_by": actor, "reason_fa": body.reason_fa.strip()})
    db.commit()
    return {"id": batch.id, "status": batch.status, "approved_by": batch.approved_by}


@router.post("/admin/payout-batches/{batch_id}/cancel")
def cancel_payout_batch(
    batch_id: int,
    body: PayoutBatchApprovalIn,
    db: Session = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    _payouts_enabled()
    batch = db.execute(select(PayoutBatch).where(PayoutBatch.id == batch_id).with_for_update()).scalar_one_or_none()
    if batch is None:
        _fa_error(404, "payout_batch_not_found", "دسته واریز پیدا نشد.")
    if batch.status != "draft" or batch.exported_at is not None:
        _fa_error(409, "payout_batch_not_cancellable", "پس از دریافت فایل بانکی، لغو دسته از این مسیر مجاز نیست.")
    actor = str(admin.get("sub") or admin.get("email") or "admin")[:128]
    if settings.maker_checker_enabled and batch.created_by == actor:
        _fa_error(409, "maker_checker_separation_required", "لغو دسته را فرد دیگری باید انجام دهد.")
    items = db.execute(select(PayoutBatchItem).where(
        PayoutBatchItem.batch_id == batch.id
    ).order_by(PayoutBatchItem.id.asc()).with_for_update()).scalars().all()
    affected_withdrawals = []
    for item in items:
        withdrawal = db.execute(select(WithdrawalRequest).where(
            WithdrawalRequest.id == item.withdrawal_id
        ).with_for_update()).scalar_one()
        _feature(withdrawal.holder_type)
        if item.status != "pending":
            _fa_error(409, "payout_batch_not_cancellable", "دسته شامل ردیفی است که قبلاً تعیین‌تکلیف شده است.")
        hold = db.get(WalletHold, withdrawal.hold_id)
        if not hold or hold.status != "active":
            _fa_error(409, "withdrawal_hold_expired", "رزرو یکی از درخواست‌ها دیگر فعال نیست.")
        release_hold(db, hold.id)
        withdrawal.status = "cancelled"
        withdrawal.reviewed_by = actor
        withdrawal.reviewed_at = datetime.now(timezone.utc)
        withdrawal.review_note = body.reason_fa.strip() or "دستهٔ واریز پیش از دریافت فایل لغو شد."
        item.status = "cancelled"
        affected_withdrawals.append(withdrawal)
    batch.status = "cancelled"
    write_audit(db, actor_type="admin", actor_id=actor, action="payout_batch.cancelled",
                entity="payout_batch", entity_id=batch.id,
                after={"status": batch.status, "reason_fa": body.reason_fa.strip(), "items_count": len(items)})
    db.commit()
    for withdrawal in affected_withdrawals:
        notify_client.withdrawal_status(withdrawal, status="cancelled")
    return {"id": batch.id, "status": batch.status, "items_count": len(items)}


@router.get("/admin/payout-batches/{batch_id}")
def payout_batch_detail(batch_id: int, db: Session = Depends(get_db), _admin: dict = Depends(require_admin)):
    _payouts_enabled()
    batch = db.get(PayoutBatch, batch_id)
    if batch is None:
        _fa_error(404, "payout_batch_not_found", "دستهٔ واریز پیدا نشد.")
    items = (db.query(PayoutBatchItem, WithdrawalRequest)
             .join(WithdrawalRequest, WithdrawalRequest.id == PayoutBatchItem.withdrawal_id)
             .filter(PayoutBatchItem.batch_id == batch_id)
             .order_by(PayoutBatchItem.id.asc()).all())
    for _, withdrawal in items:
        _feature(withdrawal.holder_type)
    return {
        "id": batch.id,
        "status": batch.status,
        "total_toman": int(batch.total_toman),
        "items_count": batch.items_count,
        "created_by": batch.created_by,
        "approved_by": batch.approved_by,
        "created_at": batch.created_at.isoformat() if batch.created_at else None,
        "items": [{
            "id": item.id,
            "withdrawal_id": withdrawal.id,
            "holder_type": withdrawal.holder_type,
            "holder_id": withdrawal.holder_id,
            "amount_toman": int(item.amount_toman),
            "status": item.status,
            "bank_reference": item.bank_reference,
            "failure_reason": item.failure_reason,
            "paid_at": item.paid_at.isoformat() if item.paid_at else None,
            "iban_masked": withdrawal.iban_snapshot_masked,
        } for item, withdrawal in items],
    }


def _iban_accounts(holder_type: str, holder_ids: list[str]) -> dict[str, dict]:
    if not holder_ids or not settings.internal_api_token:
        return {}
    base = settings.vendor_service_url.rstrip("/") if holder_type == "vendor" else settings.creator_service_url.rstrip("/")
    param = "catalog_vendor_ids" if holder_type == "vendor" else "creator_ids"
    ids = sorted({str(value) for value in holder_ids})
    chunks: list[list[str]] = []
    current: list[str] = []
    current_length = 0
    for value in ids:
        added_length = len(value) + (1 if current else 0)
        if current and current_length + added_length > 1900:
            chunks.append(current)
            current, current_length = [], 0
            added_length = len(value)
        if len(value) > 1900:
            return {}
        current.append(value)
        current_length += added_length
    if current:
        chunks.append(current)
    accounts: dict[str, dict] = {}
    try:
        with httpx.Client(timeout=15, headers=internal_headers()) as client:
            for chunk in chunks:
                response = client.get(f"{base}/internal/payout-accounts", params={param: ",".join(chunk)})
                if response.status_code != 200:
                    return {}
                accounts.update(response.json().get("accounts") or {})
        return accounts
    except (httpx.HTTPError, ValueError, AttributeError):
        return {}


def _safe_csv(value: object) -> str:
    text = str(value if value is not None else "")
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


@router.get("/admin/payout-batches/{batch_id}/csv")
def payout_batch_csv(batch_id: int, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    _payouts_enabled()
    batch = db.get(PayoutBatch, batch_id)
    if not batch or batch.status not in {"draft", "exported", "partially_paid"}:
        _fa_error(404, "payout_batch_not_exportable", "دسته واریز آمادهٔ دریافت نیست.")
    all_items = (db.query(PayoutBatchItem, WithdrawalRequest)
             .join(WithdrawalRequest, WithdrawalRequest.id == PayoutBatchItem.withdrawal_id)
             .filter(PayoutBatchItem.batch_id == batch_id)
             .order_by(PayoutBatchItem.id.asc()).all())
    for _, withdrawal in all_items:
        _feature(withdrawal.holder_type)
    items = [pair for pair in all_items if pair[0].status == "pending"]
    actor = str(admin.get("sub") or admin.get("email") or "admin")[:128]
    if settings.maker_checker_enabled and (
        not batch.approved_by or batch.created_by == actor
    ):
        _fa_error(409, "maker_checker_approval_required", "دسته باید توسط فرد دیگری تأیید شود و سازنده نمی‌تواند فایل را دریافت کند.")
    vendor_ids = [row.holder_id for _, row in items if row.holder_type == "vendor"]
    creator_ids = [row.holder_id for _, row in items if row.holder_type == "creator"]
    accounts = {"vendor": _iban_accounts("vendor", vendor_ids), "creator": _iban_accounts("creator", creator_ids)}
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["ردیف", "شناسه فروشنده", "فروشگاه", "صاحب حساب", "شبا", "مبلغ (تومان)", "مبلغ (ریال)",
                     "فروش کالا", "کمیسیون", "کارمزد ثابت خدمات", "هزینهٔ ارسال", "مرجوعی", "اصلاحیه",
                     "شمارهٔ پیگیری بانک", "کانال فروش", "شناسهٔ برداشت"])
    for number, (item, withdrawal) in enumerate(items, start=1):
        account = accounts[withdrawal.holder_type].get(withdrawal.holder_id) or {}
        iban = account.get("iban") or ""
        if not iban:
            _fa_error(409, "payout_account_missing", "حساب بانکی یک درخواست برای دریافت دسته موجود نیست.")
        writer.writerow([number, _safe_csv(withdrawal.holder_id if withdrawal.holder_type == "vendor" else ""),
                         _safe_csv(account.get("shop_name_fa") or ""),
                         _safe_csv(account.get("holder_name") or ""), _safe_csv(iban), int(item.amount_toman),
                         int(item.amount_toman) * 10, 0, 0, 0, 0, 0, 0, "", "", withdrawal.id])
    if batch.status == "draft":
        batch.status = "exported"
        batch.exported_at = datetime.now(timezone.utc)
        write_audit(db, actor_type="admin", actor_id=actor, action="payout_batch.exported",
                    entity="payout_batch", entity_id=batch.id,
                    after={"status": batch.status, "items_count": batch.items_count})
        db.commit()
    return Response(content="\ufeff" + output.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="wallet-payout-{batch.id}.csv"',
                             "Cache-Control": "no-store"})


@router.put("/admin/payout-batches/{batch_id}/items/{item_id}")
def resolve_payout_item(
    batch_id: int,
    item_id: int,
    body: PayoutItemResultIn,
    db: Session = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    _payouts_enabled()
    batch = db.execute(select(PayoutBatch).where(PayoutBatch.id == batch_id).with_for_update()).scalar_one_or_none()
    item = db.execute(select(PayoutBatchItem).where(
        PayoutBatchItem.id == item_id, PayoutBatchItem.batch_id == batch_id
    ).with_for_update()).scalar_one_or_none()
    if batch is None or item is None:
        _fa_error(404, "payout_item_not_found", "ردیف واریز پیدا نشد.")
    if item.status != "pending":
        _fa_error(409, "payout_item_resolved", "این ردیف قبلاً تعیین‌تکلیف شده است.")
    if body.status == "paid" and len(body.bank_reference.strip()) < 3:
        _fa_error(422, "bank_reference_required", "برای ثبت واریز، شمارهٔ پیگیری بانک لازم است.")
    if body.status == "failed" and len(body.reason_fa.strip()) < 3:
        _fa_error(422, "failure_reason_required", "برای برگشت وجه، دلیل فارسی لازم است.")
    actor = str(admin.get("sub") or admin.get("email") or "admin")[:128]
    if batch.status not in {"exported", "partially_paid"}:
        _fa_error(409, "payout_batch_not_exported", "ابتدا فایل این دسته را دریافت کنید.")
    if settings.maker_checker_enabled and actor in {batch.created_by, batch.approved_by}:
        _fa_error(409, "maker_checker_separation_required", "ثبت نتیجهٔ واریز را فرد دیگری باید انجام دهد.")
    withdrawal = db.execute(select(WithdrawalRequest).where(
        WithdrawalRequest.id == item.withdrawal_id
    ).with_for_update()).scalar_one()
    _feature(withdrawal.holder_type)
    hold = db.get(WalletHold, withdrawal.hold_id)
    if not hold or hold.status != "active":
        _fa_error(409, "withdrawal_hold_expired", "رزرو برداشت دیگر فعال نیست.")
    if body.status == "paid":
        capture_hold(db, hold.id)
        withdrawal.status = "paid"
        item.status = "paid"
        item.bank_reference = body.bank_reference.strip()
        item.paid_at = datetime.now(timezone.utc)
    else:
        release_hold(db, hold.id)
        withdrawal.status = "failed"
        withdrawal.review_note = body.reason_fa.strip()
        item.status = "failed"
        item.failure_reason = body.reason_fa.strip()
    db.flush()
    statuses = [value for (value,) in db.query(PayoutBatchItem.status).filter(PayoutBatchItem.batch_id == batch_id).all()]
    if statuses and all(value == "paid" for value in statuses):
        batch.status = "paid"
    elif any(value in {"paid", "failed"} for value in statuses):
        batch.status = "partially_paid"
    write_audit(db, actor_type="admin", actor_id=actor, action=f"payout_item.{body.status}",
                entity="payout_batch_item", entity_id=item.id,
                after={"status": item.status, "bank_reference": item.bank_reference,
                       "failure_reason": item.failure_reason})
    db.commit()
    notify_client.withdrawal_status(withdrawal, status=withdrawal.status)
    return {"id": item.id, "status": item.status, "batch_status": batch.status}
