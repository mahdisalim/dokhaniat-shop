"""Internal wallet holds and source-preserving refunds for customer orders."""
from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app import notify_client
from app.internal_auth import internal_headers
from app.ledger import (
    IdempotencyConflict,
    InsufficientBalance,
    InvalidHoldState,
    InvalidTransaction,
    PostingSpec,
    capture_hold,
    create_hold,
    post_txn,
    release_hold,
    write_audit,
)
from app.models import (
    LedgerSyncState,
    WalletAccount,
    WalletGiftLot,
    WalletHold,
    WalletOrderRefund,
    WalletPosting,
    WalletTransaction,
    utcnow,
)
from app.security import get_auth_payload, require_customer


router = APIRouter(tags=["wallet order payments"])


class OrderHoldIn(BaseModel):
    payment_id: int = Field(gt=0)
    amount_toman: int = Field(gt=0)
    expires_at: datetime
    idempotency_key: str = Field(min_length=8, max_length=200)


class OrderHoldTransitionIn(BaseModel):
    amount_toman: int | None = Field(default=None, gt=0)


class OrderRefundIn(BaseModel):
    payment_id: int = Field(gt=0)
    amount_toman: int = Field(gt=0)
    refund_ref: str = Field(min_length=1, max_length=128)


class PaymentRefundIn(BaseModel):
    amount_toman: int = Field(gt=0)


def _enabled() -> None:
    if not settings.feature_wallet or not settings.feature_wallet_pay_orders:
        raise HTTPException(503, detail={"code": "wallet_order_payments_unavailable",
                                         "message_fa": "پرداخت سفارش با کیف پول فعلاً در دسترس نیست."})


def _hold_for_payment(db: Session, holder_id: str, payment_id: int, *, captured_only: bool = False) -> WalletHold | None:
    query = select(WalletHold).where(
        WalletHold.holder_type == "customer",
        WalletHold.holder_id == str(holder_id),
        WalletHold.purpose == "order",
        WalletHold.ref_id == str(payment_id),
    )
    if captured_only:
        query = query.where(WalletHold.status == "captured")
    return db.execute(query.order_by(WalletHold.id.desc()).with_for_update()).scalars().first()


def _out(hold: WalletHold) -> dict:
    return {"hold_id": hold.id, "payment_id": int(hold.ref_id or 0), "amount_toman": int(hold.amount_toman),
            "status": hold.status, "allocation": hold.allocation_json}


def create_order_hold(db: Session, holder_id: str, body: OrderHoldIn) -> dict:
    _enabled()
    if not str(holder_id).isdigit():
        raise HTTPException(422, detail={"code": "invalid_customer", "message_fa": "شناسهٔ مشتری معتبر نیست."})
    try:
        hold = create_hold(
            db, holder_type="customer", holder_id=holder_id, purpose="order",
            amount_toman=int(body.amount_toman), idempotency_key=body.idempotency_key,
            expires_at=body.expires_at, ref_id=body.payment_id, actor="system:payments",
        )
        db.commit()
        return _out(hold)
    except (IdempotencyConflict, InsufficientBalance, InvalidTransaction) as exc:
        db.rollback()
        raise HTTPException(exc.status_code, detail={"code": exc.code, "message_fa": exc.message}) from exc


def _recovery_debt(db: Session, *, holder_id: str, payment_id: int, amount_toman: int) -> WalletTransaction:
    return post_txn(
        db, "wallet_order_recovery_debt", [
            PostingSpec("system", "order_clearing", "clearing", -int(amount_toman)),
            PostingSpec("system", f"wallet_recovery_debt:{holder_id}", "receivable", int(amount_toman)),
        ], f"wallet-order-recovery-debt:{int(payment_id)}", ref_type="payment", ref_id=payment_id,
        holder_type="customer", holder_id=holder_id, actor="system:wallet-worker",
        note_fa="بدهی موقت بازیابی پرداخت کیف برای بررسی ادمین",
    )


def capture_order_hold(db: Session, *, holder_id: str, payment_id: int, amount_toman: int | None = None,
                       recover: bool = False) -> dict:
    _enabled()
    hold = _hold_for_payment(db, holder_id, payment_id, captured_only=True)
    if hold:
        return {**_out(hold), "recovery_debt_toman": 0}

    hold = _hold_for_payment(db, holder_id, payment_id)
    if hold and hold.status == "active":
        txn = capture_hold(db, hold.id)
        db.commit()
        return {**_out(hold), "transaction_id": txn.id, "recovery_debt_toman": 0}
    if not recover or amount_toman is None:
        raise HTTPException(409, detail={"code": "wallet_order_hold_not_active",
                                         "message_fa": "رزرو پرداخت دیگر فعال نیست."})

    # A paid order whose original hold expired is re-reserved and captured in
    # this same request. The short TTL only protects a failed in-flight call.
    count = int(db.execute(select(WalletHold.id).where(
        WalletHold.holder_type == "customer", WalletHold.holder_id == str(holder_id),
        WalletHold.purpose == "order", WalletHold.ref_id == str(payment_id),
    )).scalars().all().__len__())
    recovery_key = f"wallet-order:{int(payment_id)}:recovery:{max(1, count)}"
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=max(1, int(settings.hold_ttl_minutes or 1)))
    try:
        recovered = create_hold(
            db, holder_type="customer", holder_id=holder_id, purpose="order",
            amount_toman=int(amount_toman), idempotency_key=recovery_key,
            expires_at=expires_at, ref_id=payment_id, actor="system:wallet-worker",
        )
        txn = capture_hold(db, recovered.id)
        db.commit()
        return {**_out(recovered), "transaction_id": txn.id, "recovery_debt_toman": 0, "recovered": True}
    except InsufficientBalance:
        db.rollback()
        debt = _recovery_debt(db, holder_id=str(holder_id), payment_id=payment_id,
                              amount_toman=int(amount_toman))
        db.commit()
        return {"payment_id": int(payment_id), "status": "recovery_debt", "transaction_id": debt.id,
                "recovery_debt_toman": int(amount_toman)}
    except (IdempotencyConflict, InsufficientBalance, InvalidTransaction, InvalidHoldState) as exc:
        db.rollback()
        raise HTTPException(getattr(exc, "status_code", 409), detail={
            "code": getattr(exc, "code", "wallet_order_recovery_failed"),
            "message_fa": getattr(exc, "message", str(exc)),
        }) from exc


def release_order_hold(db: Session, *, holder_id: str, payment_id: int) -> dict:
    _enabled()
    hold = _hold_for_payment(db, holder_id, payment_id)
    if not hold:
        return {"payment_id": int(payment_id), "status": "not_found"}
    if hold.status in {"released", "expired"}:
        return _out(hold)
    if hold.status == "captured":
        raise HTTPException(409, detail={"code": "wallet_order_already_captured",
                                         "message_fa": "پرداخت سفارش قبلاً از کیف کسر شده است."})
    txn = release_hold(db, hold.id)
    db.commit()
    return {**_out(hold), "transaction_id": txn.id}


def _aware(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def refund_destination_for_allocation(
    db: Session, *, holder_type: str, holder_id: str, account_id: int,
    source_lot_id: int | None, amount_toman: int, now: datetime | None = None,
) -> dict:
    """Resolve where a captured allocation can be refunded, including expired gifts."""
    now = now or datetime.now(timezone.utc)
    account = db.get(WalletAccount, int(account_id))
    if account is None or account.holder_type != holder_type or account.holder_id != str(holder_id):
        raise InvalidTransaction("سطل منبع بازپرداخت با کیف دارنده سازگار نیست")

    destination_holder, destination_id, destination_bucket = holder_type, str(holder_id), account.bucket
    lot_id: int | None = None
    if account.bucket == "gift":
        lot = db.execute(select(WalletGiftLot).where(
            WalletGiftLot.id == source_lot_id,
        ).with_for_update()).scalar_one_or_none()
        if lot is None or lot.account_id != account.id:
            raise InvalidTransaction("لات هدیهٔ مبدأ بازپرداخت پیدا نشد")
        expiry = _aware(lot.expires_at)
        if expiry is not None and expiry <= now:
            grace_days = settings.gift_refund_grace_days
            if grace_days is None or int(grace_days) <= 0:
                destination_holder, destination_id, destination_bucket = "system", "expired-order-gifts", "gift_expired"
            else:
                new_lot = WalletGiftLot(
                    account_id=account.id, campaign_id=lot.campaign_id,
                    amount_toman=int(amount_toman), remaining_toman=0,
                    expires_at=now + timedelta(days=int(grace_days)),
                )
                db.add(new_lot)
                db.flush()
                lot_id = new_lot.id
        else:
            lot_id = lot.id
        if destination_holder == holder_type and lot_id is None:
            raise InvalidTransaction("بازپرداخت هدیه نیازمند لات معتبر است")
    return {"holder_type": destination_holder, "holder_id": destination_id,
            "bucket": destination_bucket, "lot_id": lot_id}


def refund_order(db: Session, *, holder_id: str, payment_id: int, amount_toman: int, refund_ref: str) -> dict:
    if not settings.feature_wallet:
        raise HTTPException(503, detail={"code": "wallet_unavailable",
                                         "message_fa": "کیف پول فعلاً در دسترس نیست."})
    if not str(holder_id).isdigit() or int(amount_toman) <= 0:
        raise InvalidTransaction("بازپرداخت کیف سفارش معتبر نیست")
    existing = db.execute(select(WalletOrderRefund).where(
        WalletOrderRefund.refund_ref == str(refund_ref),
    ).with_for_update()).scalar_one_or_none()
    if existing:
        if (existing.payment_id != str(payment_id) or existing.holder_id != str(holder_id)
                or int(existing.amount_toman) != int(amount_toman)):
            raise IdempotencyConflict("کلید بازپرداخت قبلاً برای اطلاعات دیگری ثبت شده است")
        return {"refund_id": existing.id, "transaction_id": existing.transaction_id,
                "amount_toman": int(existing.amount_toman), "allocations": existing.allocations_json}

    hold = _hold_for_payment(db, holder_id, payment_id, captured_only=True)
    if not hold:
        raise InvalidTransaction("رزرو پرداخت‌شدهٔ سفارش پیدا نشد")
    prior = db.execute(select(WalletOrderRefund).where(
        WalletOrderRefund.payment_id == str(payment_id),
    ).order_by(WalletOrderRefund.id.asc()).with_for_update()).scalars().all()
    already_refunded = sum(int(row.amount_toman) for row in prior)
    if already_refunded + int(amount_toman) > int(hold.amount_toman):
        raise InsufficientBalance("مبلغ بازپرداخت از مبلغ پرداخت‌شدهٔ سفارش بیشتر است")

    used: dict[tuple[int, int | None], int] = {}
    for row in prior:
        for item in row.allocations_json:
            key = (int(item["source_account_id"]), item.get("source_lot_id"))
            used[key] = used.get(key, 0) + int(item["amount_toman"])

    remaining = int(amount_toman)
    now = datetime.now(timezone.utc)
    plan: list[dict] = []
    for item in reversed(hold.allocation_json):
        source_account_id = int(item["account_id"])
        source_lot_id = int(item["lot_id"]) if item.get("lot_id") is not None else None
        key = (source_account_id, source_lot_id)
        capacity = int(item["amount_toman"]) - used.get(key, 0)
        take = min(remaining, max(0, capacity))
        if not take:
            continue
        returned_to = refund_destination_for_allocation(
            db, holder_type="customer", holder_id=str(holder_id),
            account_id=source_account_id, source_lot_id=source_lot_id,
            amount_toman=take, now=now,
        )
        plan.append({
            "source_account_id": source_account_id,
            "source_lot_id": source_lot_id,
            "amount_toman": take,
            "returned_to": returned_to,
        })
        remaining -= take
        if remaining == 0:
            break
    if remaining:
        raise InsufficientBalance("سهم باقی‌ماندهٔ بازپرداخت در تخصیص پرداخت پیدا نشد")

    specs = [PostingSpec("system", "order_clearing", "clearing", -int(amount_toman))]
    for item in plan:
        target = item["returned_to"]
        specs.append(PostingSpec(target["holder_type"], target["holder_id"], target["bucket"],
                                 int(item["amount_toman"]), target.get("lot_id")))
    digest = hashlib.sha256(str(refund_ref).encode("utf-8")).hexdigest()
    txn = post_txn(
        db, "wallet_order_refund", specs, f"wallet-order-refund:{digest}",
        ref_type="wallet_order_refund", ref_id=refund_ref,
        holder_type="customer", holder_id=holder_id, actor="system:wallet-refund",
        note_fa="بازپرداخت سفارش به سطل‌ها و لات‌های مبدأ",
    )
    row = WalletOrderRefund(payment_id=str(payment_id), holder_id=str(holder_id), refund_ref=str(refund_ref),
                            amount_toman=int(amount_toman), transaction_id=txn.id, allocations_json=plan)
    db.add(row)
    db.flush()
    write_audit(db, actor_type="system", actor_id="wallet-refund", action="order.refunded",
                entity="wallet_order_refund", entity_id=row.id,
                after={"payment_id": payment_id, "amount_toman": amount_toman, "allocations": plan})
    return {"refund_id": row.id, "transaction_id": txn.id, "amount_toman": int(amount_toman), "allocations": plan}


def book_customer_payment_refund(db: Session, *, holder_id: str, payment_id: int, amount_toman: int) -> WalletTransaction:
    if not settings.feature_wallet or not (
        settings.feature_wallet_pay_orders or settings.feature_wallet_customer_topup
    ):
        raise HTTPException(503, detail={"code": "customer_refund_unavailable",
                                         "message_fa": "بازپرداخت کیف پول فعلاً فعال نیست."})
    if not str(holder_id).isdigit() or int(payment_id) <= 0 or int(amount_toman) <= 0:
        raise InvalidTransaction("اطلاعات بازپرداخت مشتری معتبر نیست")
    return post_txn(
        db, "customer_refund", [
            PostingSpec("customer", str(holder_id), "refund", int(amount_toman)),
            PostingSpec("system", "payment-clearing", "clearing", -int(amount_toman)),
        ], f"payment-refund:{int(payment_id)}", ref_type="payment_refund", ref_id=payment_id,
        holder_type="customer", holder_id=holder_id, actor="system:payments",
        note_fa="بازپرداخت پرداخت تأییدشده به کیف پول مشتری",
    )


def finalize_customer_payment_card_refund(db: Session, *, holder_id: str, payment_id: int) -> WalletTransaction:
    transfer_key = f"customer-refund-card:payment:{int(payment_id)}"
    transfer = db.execute(select(WalletTransaction).where(
        WalletTransaction.idempotency_key == transfer_key,
        WalletTransaction.ref_type == "customer_refund_card",
        WalletTransaction.ref_id == str(int(payment_id)),
        WalletTransaction.holder_type == "customer",
        WalletTransaction.holder_id == str(holder_id),
    )).scalar_one_or_none()
    if transfer is None:
        raise HTTPException(409, detail={"code": "card_refund_not_selected",
                                         "message_fa": "این پرداخت برای بازپرداخت کارت انتخاب نشده است."})
    amount = db.scalar(select(WalletPosting.amount_toman).join(
        WalletAccount, WalletAccount.id == WalletPosting.account_id,
    ).where(
        WalletPosting.txn_id == int(transfer.id), WalletAccount.holder_type == "system",
        WalletAccount.holder_id == "customer_refund_clearing", WalletAccount.bucket == "clearing",
        WalletPosting.amount_toman > 0,
    ))
    if amount is None or int(amount) <= 0:
        raise InvalidTransaction("مبلغ بازپرداخت کارت برای تسویه پیدا نشد")
    return post_txn(
        db, "customer_refund_card_paid", [
            PostingSpec("system", "customer_refund_clearing", "clearing", -int(amount)),
            PostingSpec("system", "payment-clearing", "clearing", int(amount)),
        ], f"customer-refund-card-paid:{int(payment_id)}", ref_type="customer_refund_card_paid",
        ref_id=payment_id, holder_type="customer", holder_id=holder_id, actor="system:payments",
        note_fa="تسویهٔ بازپرداخت کارت مشتری",
    )


def _mirror_refund_transaction_id(db: Session, state: LedgerSyncState) -> int | None:
    digest = hashlib.sha256(state.ref_key.encode()).hexdigest()
    key = f"mirror:payments:{digest}:v{int(state.sync_version or 0)}"
    return db.scalar(select(WalletTransaction.id).where(WalletTransaction.idempotency_key == key))


def _mark_payment_refund_card(ref_key: str, txn_id: int) -> None:
    base = (settings.payments_service_url or "").strip().rstrip("/")
    headers = internal_headers()
    if not base or not headers:
        raise HTTPException(503, detail={"code": "payments_unavailable",
                                         "message_fa": "ثبت درخواست بازپرداخت کارت فعلاً ممکن نیست."})
    try:
        with httpx.Client(timeout=20, headers=headers) as client:
            response = client.post(
                f"{base}/internal/ledger/entries/wallet-card-selected",
                json={"ref_key": ref_key, "txn_id": int(txn_id)},
            )
    except Exception as exc:
        raise HTTPException(503, detail={"code": "payments_unavailable",
                                         "message_fa": "ثبت درخواست بازپرداخت کارت فعلاً ممکن نیست."}) from exc
    if response.status_code == 200:
        return
    try:
        detail = response.json().get("detail")
    except Exception:
        detail = None
    if 400 <= response.status_code < 500 and detail:
        raise HTTPException(response.status_code, detail=detail)
    raise HTTPException(503, detail={"code": "payments_unavailable",
                                     "message_fa": "ثبت درخواست بازپرداخت کارت فعلاً ممکن نیست."})


def _mark_payment_refund_payment_card(payment_id: int, txn_id: int) -> None:
    base = (settings.payments_service_url or "").strip().rstrip("/")
    headers = internal_headers()
    if not base or not headers:
        raise HTTPException(503, detail={"code": "payments_unavailable",
                                         "message_fa": "ثبت درخواست بازپرداخت کارت فعلاً ممکن نیست."})
    try:
        with httpx.Client(timeout=20, headers=headers) as client:
            response = client.post(
                f"{base}/internal/refunds/payments/{int(payment_id)}/wallet-card-selected",
                json={"txn_id": int(txn_id)},
            )
    except Exception as exc:
        raise HTTPException(503, detail={"code": "payments_unavailable",
                                         "message_fa": "ثبت درخواست بازپرداخت کارت فعلاً ممکن نیست."}) from exc
    if response.status_code == 200:
        return
    try:
        detail = response.json().get("detail")
    except Exception:
        detail = None
    if 400 <= response.status_code < 500 and detail:
        raise HTTPException(response.status_code, detail=detail)
    raise HTTPException(503, detail={"code": "payments_unavailable",
                                     "message_fa": "ثبت درخواست بازپرداخت کارت فعلاً ممکن نیست."})


def select_card_refund(db: Session, *, holder_id: str, txn_id: int) -> dict:
    if not settings.feature_wallet or not (
        settings.feature_wallet_pay_orders or settings.feature_wallet_customer_topup
    ):
        raise HTTPException(503, detail={"code": "customer_refund_unavailable",
                                         "message_fa": "بازپرداخت کیف پول فعلاً فعال نیست."})
    wallet_order_refund = db.execute(select(WalletOrderRefund).where(
        WalletOrderRefund.transaction_id == int(txn_id),
        WalletOrderRefund.holder_id == str(holder_id),
    ).with_for_update()).scalar_one_or_none()
    if wallet_order_refund:
        raise HTTPException(409, detail={"code": "card_refund_unavailable",
                                         "message_fa": "بازپرداخت سفارشِ پرداخت‌شده با کیف پول به کارت بانکی قابل انتقال نیست."})
    states = db.execute(select(LedgerSyncState).where(
        LedgerSyncState.source == "payments",
        LedgerSyncState.ref_key.like("payments:%"),
        ((LedgerSyncState.synced_holder_type == "customer") &
         (LedgerSyncState.synced_holder_id == str(holder_id)) &
         (LedgerSyncState.synced_bucket == "refund") &
         (LedgerSyncState.synced_amount > 0)) |
        ((LedgerSyncState.synced_holder_type == "system") &
         (LedgerSyncState.synced_holder_id == "customer_refund_clearing") &
         (LedgerSyncState.synced_bucket == "clearing") &
         (LedgerSyncState.synced_amount > 0)),
    ).order_by(LedgerSyncState.updated_at.desc()).with_for_update()).scalars().all()

    for state in states:
        if state.synced_holder_type == "customer":
            source_txn_id = _mirror_refund_transaction_id(db, state)
            if source_txn_id != int(txn_id):
                continue
            amount = int(state.synced_amount or 0)
            if amount <= 0 or not state.ref_key.startswith("payments:"):
                break
            digest = hashlib.sha256(state.ref_key.encode()).hexdigest()
            transfer_key = f"customer-refund-card:{digest}"
            try:
                txn = post_txn(
                    db, "customer_refund_card", [
                        PostingSpec("customer", holder_id, "refund", -amount),
                        PostingSpec("system", "customer_refund_clearing", "clearing", amount),
                    ], transfer_key, ref_type="customer_refund_card", ref_id=state.ref_key,
                    holder_type="customer", holder_id=holder_id, actor="customer:self-service",
                    note_fa="درخواست بازگشت بازپرداخت به کارت بانکی",
                )
            except InsufficientBalance as exc:
                raise HTTPException(409, detail={"code": "refund_balance_insufficient",
                                                 "message_fa": "موجودی بازپرداخت کیف پول کافی نیست؛ بخشی از این مبلغ خرج شده است."}) from exc
            state.synced_holder_type = "system"
            state.synced_holder_id = "customer_refund_clearing"
            state.synced_bucket = "clearing"
            state.synced_status = "wallet-card"
            state.sync_version = int(state.sync_version or 0) + 1
            state.updated_at = utcnow()
            payment_ref_key = state.ref_key.removeprefix("payments:")
            db.commit()
            _mark_payment_refund_card(payment_ref_key, int(txn_id))
            return {"transaction_id": int(txn.id), "amount_toman": amount, "status": "card_refund_due"}

        digest = hashlib.sha256(state.ref_key.encode()).hexdigest()
        source_key = f"mirror:payments:{digest}:v{max(0, int(state.sync_version or 0) - 1)}"
        source_txn_id = db.scalar(select(WalletTransaction.id).where(
            WalletTransaction.idempotency_key == source_key
        ))
        if source_txn_id != int(txn_id):
            continue
        transfer_key = f"customer-refund-card:{digest}"
        prior = db.execute(select(WalletTransaction).where(
            WalletTransaction.idempotency_key == transfer_key,
            WalletTransaction.holder_type == "customer",
            WalletTransaction.holder_id == str(holder_id),
        )).scalar_one_or_none()
        if prior:
            prior_id = int(prior.id)
            prior_amount = int(state.synced_amount)
            payment_ref_key = state.ref_key.removeprefix("payments:")
            db.commit()
            _mark_payment_refund_card(payment_ref_key, int(txn_id))
            return {"transaction_id": prior_id, "amount_toman": prior_amount,
                    "status": "card_refund_due"}

    payment_refund = db.execute(select(WalletTransaction).where(
        WalletTransaction.id == int(txn_id),
        WalletTransaction.kind == "customer_refund",
        WalletTransaction.ref_type == "payment_refund",
        WalletTransaction.holder_type == "customer",
        WalletTransaction.holder_id == str(holder_id),
    )).scalar_one_or_none()
    if payment_refund and str(payment_refund.ref_id or "").isdigit():
        payment_id = int(payment_refund.ref_id)
        amount = db.scalar(select(WalletPosting.amount_toman).join(
            WalletAccount, WalletAccount.id == WalletPosting.account_id,
        ).where(
            WalletPosting.txn_id == int(txn_id), WalletAccount.holder_type == "customer",
            WalletAccount.holder_id == str(holder_id), WalletAccount.bucket == "refund",
            WalletPosting.amount_toman > 0,
        ))
        if amount is None or int(amount) <= 0:
            raise HTTPException(409, detail={"code": "refund_not_found",
                                             "message_fa": "این بازپرداخت برای حساب شما پیدا نشد."})
        transfer_key = f"customer-refund-card:payment:{payment_id}"
        prior = db.execute(select(WalletTransaction).where(
            WalletTransaction.idempotency_key == transfer_key,
            WalletTransaction.holder_type == "customer",
            WalletTransaction.holder_id == str(holder_id),
        )).scalar_one_or_none()
        if prior:
            prior_id = int(prior.id)
            db.commit()
            _mark_payment_refund_payment_card(payment_id, int(txn_id))
            return {"transaction_id": prior_id, "amount_toman": int(amount), "status": "card_refund_due"}
        try:
            txn = post_txn(
                db, "customer_refund_card", [
                    PostingSpec("customer", holder_id, "refund", -int(amount)),
                    PostingSpec("system", "customer_refund_clearing", "clearing", int(amount)),
                ], transfer_key, ref_type="customer_refund_card", ref_id=payment_id,
                holder_type="customer", holder_id=holder_id, actor="customer:self-service",
                note_fa="درخواست بازگشت بازپرداخت به کارت بانکی",
            )
        except InsufficientBalance as exc:
            raise HTTPException(409, detail={"code": "refund_balance_insufficient",
                                             "message_fa": "موجودی بازپرداخت کیف پول کافی نیست؛ بخشی از این مبلغ خرج شده است."}) from exc
        db.commit()
        _mark_payment_refund_payment_card(payment_id, int(txn_id))
        return {"transaction_id": int(txn.id), "amount_toman": int(amount), "status": "card_refund_due"}
    raise HTTPException(404, detail={"code": "refund_not_found",
                                     "message_fa": "این بازپرداخت برای حساب شما پیدا نشد یا قبلاً تعیین تکلیف شده است."})


@router.post("/internal/holders/customer/{holder_id}/order-holds")
def internal_create_order_hold(holder_id: str, body: OrderHoldIn, db: Session = Depends(get_db)):
    return create_order_hold(db, holder_id, body)


@router.post("/internal/holders/customer/{holder_id}/order-holds/{payment_id}/capture")
def internal_capture_order_hold(holder_id: str, payment_id: int, body: OrderHoldTransitionIn,
                                db: Session = Depends(get_db)):
    return capture_order_hold(db, holder_id=holder_id, payment_id=payment_id,
                              amount_toman=body.amount_toman, recover=False)


@router.post("/internal/holders/customer/{holder_id}/order-holds/{payment_id}/recover-capture")
def internal_recover_order_hold(holder_id: str, payment_id: int, body: OrderHoldTransitionIn,
                                db: Session = Depends(get_db)):
    return capture_order_hold(db, holder_id=holder_id, payment_id=payment_id,
                              amount_toman=body.amount_toman, recover=True)


@router.post("/internal/holders/customer/{holder_id}/order-holds/{payment_id}/release")
def internal_release_order_hold(holder_id: str, payment_id: int, db: Session = Depends(get_db)):
    return release_order_hold(db, holder_id=holder_id, payment_id=payment_id)


@router.post("/internal/holders/customer/{holder_id}/order-refunds")
def internal_refund_order(holder_id: str, body: OrderRefundIn, db: Session = Depends(get_db)):
    try:
        result = refund_order(db, holder_id=holder_id, payment_id=body.payment_id,
                              amount_toman=body.amount_toman, refund_ref=body.refund_ref)
        db.commit()
        notify_client.customer_credit(
            int(holder_id), int(result["amount_toman"]),
            reference_key=f"wallet-credit:order-refund:{int(result['refund_id'])}",
        )
        return result
    except (IdempotencyConflict, InsufficientBalance, InvalidTransaction) as exc:
        db.rollback()
        raise HTTPException(exc.status_code, detail={"code": exc.code, "message_fa": exc.message}) from exc


@router.post("/internal/holders/customer/{holder_id}/payment-refunds/{payment_id}")
def internal_customer_payment_refund(holder_id: str, payment_id: int, body: PaymentRefundIn,
                                     db: Session = Depends(get_db)):
    try:
        txn = book_customer_payment_refund(
            db, holder_id=holder_id, payment_id=payment_id, amount_toman=body.amount_toman,
        )
        db.commit()
        notify_client.customer_credit(
            int(holder_id), int(body.amount_toman),
            reference_key=f"wallet-credit:payment-refund:{int(payment_id)}",
        )
        return {"payment_id": int(payment_id), "transaction_id": int(txn.id),
                "amount_toman": int(body.amount_toman)}
    except HTTPException:
        db.rollback()
        raise
    except (IdempotencyConflict, InsufficientBalance, InvalidTransaction) as exc:
        db.rollback()
        raise HTTPException(exc.status_code, detail={"code": exc.code, "message_fa": exc.message}) from exc


@router.post("/internal/holders/customer/{holder_id}/payment-refunds/{payment_id}/card-paid")
def internal_finalize_customer_payment_card_refund(holder_id: str, payment_id: int,
                                                   db: Session = Depends(get_db)):
    try:
        txn = finalize_customer_payment_card_refund(db, holder_id=holder_id, payment_id=payment_id)
        db.commit()
        return {"payment_id": int(payment_id), "transaction_id": int(txn.id), "status": "paid"}
    except HTTPException:
        db.rollback()
        raise
    except (IdempotencyConflict, InsufficientBalance, InvalidTransaction) as exc:
        db.rollback()
        raise HTTPException(exc.status_code, detail={"code": exc.code, "message_fa": exc.message}) from exc


@router.post("/me/refunds/{txn_id}/card")
def customer_select_card_refund(txn_id: int, db: Session = Depends(get_db),
                                payload: dict = Depends(require_customer)):
    try:
        customer_id = str(int(payload.get("sub")))
    except (TypeError, ValueError):
        raise HTTPException(401, "Invalid customer identity")
    try:
        return select_card_refund(db, holder_id=customer_id, txn_id=txn_id)
    except HTTPException:
        db.rollback()
        raise
    except (IdempotencyConflict, InvalidTransaction) as exc:
        db.rollback()
        raise HTTPException(exc.status_code, detail={"code": exc.code, "message_fa": exc.message}) from exc
