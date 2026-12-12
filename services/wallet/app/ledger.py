from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import wraps
from typing import Any, Iterable

from sqlalchemy import case, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.config import settings
from app.models import (
    IdempotencyKey,
    WalletAccount,
    WalletAuditLog,
    WalletBalance,
    WalletGiftLot,
    WalletHold,
    WalletPosting,
    WalletTransaction,
)


DEBT_ALLOWED_KINDS = frozenset({
    "vendor_refund_debit", "commission_reversal", "targeted_vendor_fee",
    "manual_adjustment", "debt_offset", "mirror_adjust", "opening_balance",
})
DEFAULT_SPEND_ORDER = {
    "customer": ("gift", "topup", "refund"),
    "vendor": ("gift", "deposit", "available"),
    "creator": ("gift", "available"),
}
SPENDABLE_BUCKETS = {
    "customer": frozenset({"gift", "topup", "refund"}),
    "vendor": frozenset({"gift", "deposit", "available"}),
    "creator": frozenset({"gift", "available"}),
}


class LedgerError(Exception):
    status_code = 422
    code = "wallet_ledger_error"

    def __init__(self, message: str, *, code: str | None = None, status_code: int | None = None):
        super().__init__(message)
        if code:
            self.code = code
        if status_code:
            self.status_code = status_code
        self.message = message


class IdempotencyConflict(LedgerError):
    status_code = 409
    code = "idempotency_conflict"


class InsufficientBalance(LedgerError):
    status_code = 409
    code = "insufficient_wallet_balance"


class InvalidHoldState(LedgerError):
    status_code = 409
    code = "invalid_wallet_hold_state"


class InvalidTransaction(LedgerError):
    status_code = 422
    code = "invalid_wallet_transaction"


@dataclass(frozen=True)
class PostingSpec:
    holder_type: str
    holder_id: str | int
    bucket: str
    amount_toman: int
    lot_id: int | None = None


@dataclass(frozen=True)
class SpendAllocation:
    account_id: int
    bucket: str
    amount_toman: int
    lot_id: int | None = None

    def as_json(self) -> dict[str, Any]:
        return {
            "account_id": self.account_id,
            "bucket": self.bucket,
            "amount_toman": self.amount_toman,
            "lot_id": self.lot_id,
        }


def _stable_hash(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _atomic_operation(function):
    """Keep one ledger operation clean if its caller handles a domain error."""
    @wraps(function)
    def wrapped(session: Session, *args, **kwargs):
        with session.begin_nested():
            return function(session, *args, **kwargs)
    return wrapped


def _insert_do_nothing(session: Session, model, values: dict[str, Any], conflict_columns: list[str]) -> None:
    dialect = session.get_bind().dialect.name
    if dialect == "postgresql":
        statement = pg_insert(model).values(**values).on_conflict_do_nothing(index_elements=conflict_columns)
        session.execute(statement)
    elif dialect == "sqlite":
        statement = sqlite_insert(model).values(**values).on_conflict_do_nothing(index_elements=conflict_columns)
        session.execute(statement)
    else:
        existing = session.execute(select(model).where(*[
            getattr(model, column) == values[column] for column in conflict_columns
        ])).scalar_one_or_none()
        if existing is None:
            session.add(model(**values))
            session.flush()


def ensure_account(session: Session, holder_type: str, holder_id: str | int, bucket: str) -> WalletAccount:
    if holder_type not in {"customer", "vendor", "creator", "system"}:
        raise InvalidTransaction("نوع دارندهٔ کیف معتبر نیست")
    holder_id = str(holder_id)
    if not holder_id or not bucket:
        raise InvalidTransaction("شناسهٔ دارنده و سطل کیف الزامی است")
    may_be_negative = holder_type == "system" or (
        holder_type in {"vendor", "creator"} and bucket == "available"
    )
    _insert_do_nothing(session, WalletAccount, {
        "holder_type": holder_type,
        "holder_id": holder_id,
        "bucket": bucket,
        "currency": "IRT",
        "status": "active",
        "allow_negative": may_be_negative,
    }, ["holder_type", "holder_id", "bucket"])
    account = session.execute(select(WalletAccount).where(
        WalletAccount.holder_type == holder_type,
        WalletAccount.holder_id == holder_id,
        WalletAccount.bucket == bucket,
    )).scalar_one()
    _insert_do_nothing(session, WalletBalance, {"account_id": account.id, "balance_toman": 0, "version": 0}, ["account_id"])
    return account


def _lock_balances(session: Session, account_ids: Iterable[int]) -> dict[int, WalletBalance]:
    ordered_ids = sorted(set(account_ids))
    for account_id in ordered_ids:
        _insert_do_nothing(session, WalletBalance, {
            "account_id": account_id, "balance_toman": 0, "version": 0,
        }, ["account_id"])
    rows = session.execute(
        select(WalletBalance)
        .where(WalletBalance.account_id.in_(ordered_ids))
        .order_by(WalletBalance.account_id.asc())
        .with_for_update()
    ).scalars().all()
    return {row.account_id: row for row in rows}


def _claim_idempotency(session: Session, key: str, request_hash: str) -> tuple[IdempotencyKey, bool]:
    if not key or len(key) > 200:
        raise InvalidTransaction("کلید Idempotency-Key الزامی است و باید حداکثر ۲۰۰ نویسه باشد")
    _insert_do_nothing(session, IdempotencyKey, {
        "key": key,
        "request_hash": request_hash,
        "response_json": None,
    }, ["key"])
    row = session.execute(
        select(IdempotencyKey).where(IdempotencyKey.key == key).with_for_update()
    ).scalar_one()
    if row.request_hash != request_hash:
        raise IdempotencyConflict("این کلید Idempotency-Key قبلاً برای درخواست دیگری استفاده شده است")
    return row, row.response_json is None


def _existing_transaction(session: Session, row: IdempotencyKey) -> WalletTransaction:
    transaction_id = (row.response_json or {}).get("transaction_id")
    if transaction_id is None:
        raise IdempotencyConflict("درخواست هم‌زمان هنوز نتیجهٔ ثبت‌شده ندارد")
    transaction = session.get(WalletTransaction, int(transaction_id))
    if transaction is None:
        raise InvalidTransaction("تراکنش ثبت‌شده برای کلید idempotency پیدا نشد")
    return transaction


@_atomic_operation
def post_txn(
    session: Session,
    kind: str,
    postings: Iterable[PostingSpec | dict[str, Any]],
    idempotency_key: str,
    *,
    ref_type: str | None = None,
    ref_id: str | int | None = None,
    holder_type: str | None = None,
    holder_id: str | int | None = None,
    actor: str = "system",
    note_fa: str | None = None,
) -> WalletTransaction:
    """Post one balanced transaction; the caller owns the surrounding DB commit."""
    normalized: list[PostingSpec] = []
    for item in postings:
        spec = item if isinstance(item, PostingSpec) else PostingSpec(**item)
        if not isinstance(spec.amount_toman, int) or isinstance(spec.amount_toman, bool) or spec.amount_toman == 0:
            raise InvalidTransaction("مبلغ هر سطر دفتر باید عدد صحیح و غیرصفر باشد")
        normalized.append(PostingSpec(spec.holder_type, str(spec.holder_id), spec.bucket, spec.amount_toman, spec.lot_id))
    if len(normalized) < 2 or sum(item.amount_toman for item in normalized) != 0:
        raise InvalidTransaction("جمع پستینگ‌های هر تراکنش باید صفر و دست‌کم دو سطر باشد")
    if not kind or not actor:
        raise InvalidTransaction("نوع تراکنش و عامل ثبت الزامی است")

    request_payload = {
        "kind": kind,
        "postings": sorted([
            {"holder_type": p.holder_type, "holder_id": str(p.holder_id), "bucket": p.bucket,
             "amount_toman": p.amount_toman, "lot_id": p.lot_id}
            for p in normalized
        ], key=lambda row: (row["holder_type"], row["holder_id"], row["bucket"], row["lot_id"] or 0, row["amount_toman"])),
        "ref_type": ref_type,
        "ref_id": str(ref_id) if ref_id is not None else None,
        "holder_type": holder_type,
        "holder_id": str(holder_id) if holder_id is not None else None,
        "actor": actor,
        "note_fa": note_fa,
    }
    idem, is_new = _claim_idempotency(session, idempotency_key, _stable_hash(request_payload))
    if not is_new:
        return _existing_transaction(session, idem)

    accounts: dict[tuple[str, str, str], WalletAccount] = {}
    for spec in normalized:
        key = (spec.holder_type, str(spec.holder_id), spec.bucket)
        if key not in accounts:
            accounts[key] = ensure_account(session, *key)
    account_by_id = {account.id: account for account in accounts.values()}
    account_for_spec = [accounts[(p.holder_type, str(p.holder_id), p.bucket)] for p in normalized]
    balances = _lock_balances(session, [account.id for account in account_by_id.values()])

    account_deltas: dict[int, int] = {}
    for spec, account in zip(normalized, account_for_spec):
        account_deltas[account.id] = account_deltas.get(account.id, 0) + spec.amount_toman
    for account_id, delta in account_deltas.items():
        account = account_by_id[account_id]
        if delta < 0 and account.status == "frozen":
            raise InsufficientBalance("خرج از کیف مسدودشده مجاز نیست")
        future = balances[account_id].balance_toman + delta
        if future < 0:
            allowed_debt = account.allow_negative and (
                account.holder_type == "system"
                or (
                    account.holder_type in {"vendor", "creator"}
                    and account.bucket == "available"
                    and kind in DEBT_ALLOWED_KINDS
                    and actor.startswith("system")
                )
            )
            if not allowed_debt:
                raise InsufficientBalance("موجودی قابل‌خرج برای این تراکنش کافی نیست")

    lot_updates: dict[int, int] = {}
    for spec, account in zip(normalized, account_for_spec):
        if spec.lot_id is not None:
            lot = session.execute(
                select(WalletGiftLot).where(WalletGiftLot.id == spec.lot_id).with_for_update()
            ).scalar_one_or_none()
            if lot is None or lot.account_id != account.id or account.bucket != "gift":
                raise InvalidTransaction("لات هدیه با حساب پستینگ سازگار نیست")
            new_remaining = lot_updates.get(lot.id, lot.remaining_toman) + spec.amount_toman
            if new_remaining < 0 or new_remaining > lot.amount_toman:
                raise InsufficientBalance("موجودی لات هدیه برای این تراکنش کافی نیست")
            if spec.amount_toman < 0 and lot.expires_at is not None:
                expires_at = lot.expires_at
                if expires_at.tzinfo is None:
                    expires_at = expires_at.replace(tzinfo=timezone.utc)
                is_expiry_posting = kind == "gift_expire" and actor == "system:wallet-worker"
                if expires_at <= datetime.now(timezone.utc) and not is_expiry_posting:
                    raise InsufficientBalance("لات هدیه منقضی شده و قابل خرج نیست")
            lot_updates[lot.id] = new_remaining

    txn = WalletTransaction(
        kind=kind,
        idempotency_key=idempotency_key,
        ref_type=ref_type,
        ref_id=str(ref_id) if ref_id is not None else None,
        holder_type=holder_type,
        holder_id=str(holder_id) if holder_id is not None else None,
        actor=actor,
        note_fa=note_fa,
    )
    session.add(txn)
    session.flush()
    for spec, account in zip(normalized, account_for_spec):
        session.add(WalletPosting(
            txn_id=txn.id,
            account_id=account.id,
            amount_toman=spec.amount_toman,
            lot_id=spec.lot_id,
        ))
        balance = balances[account.id]
        balance.balance_toman += spec.amount_toman
        balance.version += 1
    for lot_id, remaining in lot_updates.items():
        session.get(WalletGiftLot, lot_id).remaining_toman = remaining
    idem.response_json = {"transaction_id": txn.id}
    session.flush()
    return txn


def write_audit(
    session: Session,
    *,
    actor_type: str,
    actor_id: str | int | None,
    action: str,
    entity: str,
    entity_id: str | int | None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    ip_hash: str | None = None,
) -> WalletAuditLog:
    row = WalletAuditLog(
        actor_type=actor_type,
        actor_id=str(actor_id) if actor_id is not None else None,
        action=action,
        entity=entity,
        entity_id=str(entity_id) if entity_id is not None else None,
        before_json=before,
        after_json=after,
        ip_hash=ip_hash,
    )
    session.add(row)
    session.flush()
    return row


def _spend_order(holder_type: str, configured: str | None = None) -> tuple[str, ...]:
    if holder_type not in SPENDABLE_BUCKETS:
        raise InvalidTransaction("این نوع کیف امکان خرج‌کردن ندارد")
    raw = configured if configured is not None else settings.spend_order
    if not raw.strip():
        return DEFAULT_SPEND_ORDER[holder_type]
    requested = tuple(part.strip().lower() for part in raw.split(",") if part.strip())
    if len(requested) != len(set(requested)) or any(bucket not in SPENDABLE_BUCKETS[holder_type] for bucket in requested):
        raise InvalidTransaction("SPEND_ORDER شامل سطل تکراری یا نامعتبر است")
    return requested + tuple(bucket for bucket in DEFAULT_SPEND_ORDER[holder_type] if bucket not in requested)


@_atomic_operation
def get_spend_allocations(
    session: Session,
    holder_type: str,
    holder_id: str | int,
    amount_toman: int,
    *,
    spend_order: str | None = None,
    purpose: str = "order",
) -> list[SpendAllocation]:
    if not isinstance(amount_toman, int) or isinstance(amount_toman, bool) or amount_toman <= 0:
        raise InvalidTransaction("مبلغ hold باید عدد صحیح مثبت باشد")
    if purpose == "withdrawal":
        if holder_type not in {"vendor", "creator"}:
            raise InvalidTransaction("درخواست برداشت فقط برای فروشنده و تولیدکننده مجاز است")
        # A withdrawal must never consume gift, deposit, or customer top-up funds.
        order = ("available",)
    else:
        order = _spend_order(holder_type, spend_order)
    accounts = {bucket: ensure_account(session, holder_type, holder_id, bucket) for bucket in order}
    balances = _lock_balances(session, [account.id for account in accounts.values()])
    debt_limit = settings.debt_block_spend_above_toman
    available_account = accounts.get("available")
    if holder_type == "vendor" and debt_limit is not None and available_account is not None:
        debt_toman = max(0, -int(balances[available_account.id].balance_toman))
        if debt_toman > int(debt_limit):
            raise InsufficientBalance(
                "به‌دلیل بدهی کیف پول، خرج‌کردن فروشنده موقتاً مسدود است",
                code="vendor_debt_spend_blocked",
            )
    lots_by_account: dict[int, list[WalletGiftLot]] = {}
    gift_accounts = [account.id for account in accounts.values() if account.bucket == "gift"]
    if gift_accounts:
        now = datetime.now(timezone.utc)
        lot_rows = session.execute(
            select(WalletGiftLot)
            .where(
                WalletGiftLot.account_id.in_(gift_accounts),
                WalletGiftLot.remaining_toman > 0,
                (WalletGiftLot.expires_at.is_(None)) | (WalletGiftLot.expires_at > now),
            )
            .order_by(case((WalletGiftLot.expires_at.is_(None), 1), else_=0), WalletGiftLot.expires_at.asc(), WalletGiftLot.id.asc())
            .with_for_update()
        ).scalars().all()
        for lot in lot_rows:
            lots_by_account.setdefault(lot.account_id, []).append(lot)

    remaining = amount_toman
    allocations: list[SpendAllocation] = []
    for bucket in order:
        account = accounts[bucket]
        available = max(0, balances[account.id].balance_toman)
        if bucket == "gift":
            lots = lots_by_account.get(account.id, [])
            available = min(available, sum(lot.remaining_toman for lot in lots))
            for lot in lots:
                take = min(remaining, lot.remaining_toman)
                if take:
                    allocations.append(SpendAllocation(account.id, bucket, take, lot.id))
                    remaining -= take
                if remaining == 0:
                    break
        else:
            take = min(remaining, available)
            if take:
                allocations.append(SpendAllocation(account.id, bucket, take))
                remaining -= take
        if remaining == 0:
            break
    if remaining:
        raise InsufficientBalance("موجودی قابل‌خرج برای hold کافی نیست")
    return allocations


@_atomic_operation
def create_hold(
    session: Session,
    *,
    holder_type: str,
    holder_id: str | int,
    purpose: str,
    amount_toman: int,
    idempotency_key: str,
    expires_at: datetime,
    ref_id: str | int | None = None,
    actor: str = "system",
    spend_order: str | None = None,
) -> WalletHold:
    """Reserve funds with an immutable ledger transaction and an idempotency record."""
    if purpose not in {"order", "offer", "withdrawal", "mixed_order"}:
        raise InvalidTransaction("هدف hold معتبر نیست")
    if not isinstance(amount_toman, int) or isinstance(amount_toman, bool) or amount_toman <= 0:
        raise InvalidTransaction("مبلغ hold باید عدد صحیح مثبت باشد")
    if not idempotency_key or len(idempotency_key) > 200:
        raise InvalidTransaction("کلید Idempotency-Key الزامی است و باید حداکثر ۲۰۰ نویسه باشد")
    if purpose == "withdrawal" and holder_type not in {"vendor", "creator"}:
        raise InvalidTransaction("درخواست برداشت فقط برای فروشنده و تولیدکننده مجاز است")
    if expires_at.tzinfo is None:
        raise InvalidTransaction("زمان انقضای hold باید timezone-aware باشد")
    if expires_at <= datetime.now(timezone.utc):
        raise InvalidTransaction("زمان انقضای hold باید در آینده باشد")
    holder_id = str(holder_id)
    body = {
        "holder_type": holder_type, "holder_id": holder_id, "purpose": purpose,
        "amount_toman": amount_toman, "expires_at": expires_at.isoformat(),
        "ref_id": str(ref_id) if ref_id is not None else None,
        "actor": actor, "spend_order": spend_order or settings.spend_order,
    }
    key_digest = _stable_hash(idempotency_key)
    idem_key = f"hold:create:{key_digest}"
    idem, is_new = _claim_idempotency(session, idem_key, _stable_hash(body))
    if not is_new:
        hold_id = (idem.response_json or {}).get("hold_id")
        if hold_id is None:
            raise IdempotencyConflict("درخواست hold هم‌زمان هنوز نتیجهٔ ثبت‌شده ندارد")
        hold = session.execute(select(WalletHold).where(WalletHold.id == int(hold_id)).with_for_update()).scalar_one_or_none()
        if hold is None:
            raise InvalidTransaction("hold ثبت‌شده برای کلید idempotency پیدا نشد")
        return hold

    allocations = get_spend_allocations(
        session, holder_type, holder_id, amount_toman,
        spend_order=spend_order, purpose=purpose,
    )
    specs = [PostingSpec(
        holder_type=holder_type,
        holder_id=holder_id,
        bucket=allocation.bucket,
        amount_toman=-allocation.amount_toman,
        lot_id=allocation.lot_id,
    ) for allocation in allocations]
    if purpose == "withdrawal":
        specs.append(PostingSpec(holder_type, holder_id, "reserved", amount_toman))
    else:
        hold_account = ensure_account(session, "system", f"hold:{holder_type}:{holder_id}", "hold")
        specs.append(PostingSpec("system", hold_account.holder_id, hold_account.bucket, amount_toman))
    reserve_key = f"hold:reserve:{key_digest}"
    txn = post_txn(
        session, "hold_reserve", specs, reserve_key,
        ref_type="hold", ref_id=idempotency_key,
        holder_type=holder_type, holder_id=holder_id, actor=actor,
    )
    hold = WalletHold(
        holder_type=holder_type,
        holder_id=holder_id,
        purpose=purpose,
        ref_id=str(ref_id) if ref_id is not None else None,
        amount_toman=amount_toman,
        allocation_json=[allocation.as_json() for allocation in allocations],
        status="active",
        expires_at=expires_at,
        idempotency_key=idempotency_key,
        request_hash=_stable_hash(body),
    )
    session.add(hold)
    session.flush()
    idem.response_json = {"hold_id": hold.id, "transaction_id": txn.id}
    write_audit(session, actor_type="system" if actor.startswith("system") else "user",
                actor_id=actor, action="hold.created", entity="wallet_hold", entity_id=hold.id,
                after={"status": hold.status, "amount_toman": amount_toman, "allocation": hold.allocation_json})
    return hold


@_atomic_operation
def offset_vendor_debt_from_existing_deposits(session: Session, *, limit: int = 500) -> int:
    """Use a seller's existing deposit to offset debt created after the deposit arrived."""
    if not settings.auto_offset_debt_from_deposit:
        return 0
    vendor_ids = session.execute(
        select(WalletAccount.holder_id)
        .join(WalletBalance, WalletBalance.account_id == WalletAccount.id)
        .where(
            WalletAccount.holder_type == "vendor",
            WalletAccount.bucket == "available",
            WalletBalance.balance_toman < 0,
        )
        .order_by(WalletAccount.holder_id.asc())
        .limit(max(1, int(limit)))
    ).scalars().all()
    offset_total = 0
    for vendor_id in vendor_ids:
        available_account = ensure_account(session, "vendor", vendor_id, "available")
        deposit_account = ensure_account(session, "vendor", vendor_id, "deposit")
        balances = _lock_balances(session, [available_account.id, deposit_account.id])
        debt_toman = max(0, -int(balances[available_account.id].balance_toman))
        deposit_toman = max(0, int(balances[deposit_account.id].balance_toman))
        if not debt_toman or not deposit_toman:
            continue
        debt_txn_id = session.execute(
            select(WalletTransaction.id)
            .join(WalletPosting, WalletPosting.txn_id == WalletTransaction.id)
            .where(
                WalletPosting.account_id == available_account.id,
                WalletPosting.amount_toman < 0,
                WalletTransaction.kind.in_(DEBT_ALLOWED_KINDS),
            )
            .order_by(WalletTransaction.created_at.desc(), WalletTransaction.id.desc())
            .limit(1)
        ).scalar_one_or_none()
        if debt_txn_id is None:
            continue
        offset_toman = min(debt_toman, deposit_toman)
        post_txn(
            session,
            "debt_offset",
            [
                PostingSpec("vendor", vendor_id, "deposit", -offset_toman),
                PostingSpec("vendor", vendor_id, "available", offset_toman),
            ],
            f"debt-offset:{int(debt_txn_id)}",
            ref_type="wallet_transaction",
            ref_id=str(int(debt_txn_id)),
            holder_type="vendor",
            holder_id=vendor_id,
            actor="system:wallet-debt-offset",
            note_fa="تسویهٔ خودکار بدهی فروشنده از واریز موجود",
        )
        offset_total += offset_toman
    return offset_total


def _find_transition_txn(session: Session, key: str) -> WalletTransaction | None:
    return session.execute(select(WalletTransaction).where(WalletTransaction.idempotency_key == key)).scalar_one_or_none()


@_atomic_operation
def _finish_hold(session: Session, hold_id: int, transition: str, *, expired: bool = False) -> WalletTransaction:
    hold = session.execute(select(WalletHold).where(WalletHold.id == hold_id).with_for_update()).scalar_one()
    terminal_state = (
        "expired" if expired else "released" if transition == "release" else transition
    )
    key = f"hold:{hold.id}:{'expire' if expired else transition}"
    if transition == "release" and hold.status in {"released", "expired"}:
        existing = _find_transition_txn(session, f"hold:{hold.id}:release") or _find_transition_txn(session, f"hold:{hold.id}:expire")
        if existing:
            return existing
        raise InvalidHoldState("hold آزادشده تراکنش برگشت ندارد")
    if transition == "capture" and hold.status == "captured":
        existing = _find_transition_txn(session, key)
        if existing:
            return existing
        raise InvalidHoldState("hold گرفته‌شده تراکنش capture ندارد")
    if hold.status != "active":
        raise InvalidHoldState("وضعیت فعلی hold اجازهٔ این عملیات را نمی‌دهد")

    if hold.purpose == "withdrawal":
        if transition == "capture":
            specs = [
                PostingSpec(hold.holder_type, hold.holder_id, "reserved", -hold.amount_toman),
                PostingSpec("system", f"payout_clearing:{hold.holder_type}:{hold.holder_id}", "clearing", hold.amount_toman),
            ]
        elif transition == "release":
            specs = [PostingSpec(hold.holder_type, hold.holder_id, "reserved", -hold.amount_toman)]
            for item in hold.allocation_json:
                specs.append(PostingSpec(
                    hold.holder_type, hold.holder_id, item["bucket"], int(item["amount_toman"]), item.get("lot_id")
                ))
        else:
            raise InvalidTransaction("عملیات hold معتبر نیست")
        txn = post_txn(
            session,
            "withdraw_paid" if transition == "capture" else "withdraw_expire" if expired else "withdraw_release",
            specs,
            key,
            ref_type="withdrawal",
            ref_id=hold.ref_id or hold.id,
            holder_type=hold.holder_type,
            holder_id=hold.holder_id,
            actor="system:wallet-payout",
        )
        hold.status = "captured" if transition == "capture" else terminal_state
    elif transition == "capture":
        hold_account = ensure_account(session, "system", f"hold:{hold.holder_type}:{hold.holder_id}", "hold")
        specs = [
            PostingSpec("system", hold_account.holder_id, hold_account.bucket, -hold.amount_toman),
            PostingSpec("system", "order_clearing", "clearing", hold.amount_toman),
        ]
        txn = post_txn(session, "hold_capture", specs, key, ref_type="hold", ref_id=hold.id,
                       holder_type=hold.holder_type, holder_id=hold.holder_id, actor="system")
        hold.status = "captured"
    elif transition == "release":
        hold_account = ensure_account(session, "system", f"hold:{hold.holder_type}:{hold.holder_id}", "hold")
        specs = [PostingSpec("system", hold_account.holder_id, hold_account.bucket, -hold.amount_toman)]
        for item in hold.allocation_json:
            specs.append(PostingSpec(
                hold.holder_type, hold.holder_id, item["bucket"], int(item["amount_toman"]), item.get("lot_id")
            ))
        txn = post_txn(session, "hold_expire" if expired else "hold_release", specs, key,
                       ref_type="hold", ref_id=hold.id,
                       holder_type=hold.holder_type, holder_id=hold.holder_id, actor="system")
        hold.status = terminal_state
    else:
        raise InvalidTransaction("عملیات hold معتبر نیست")
    session.flush()
    write_audit(session, actor_type="system", actor_id="wallet-worker" if expired else "system",
                action=f"hold.{hold.status}", entity="wallet_hold", entity_id=hold.id,
                before={"status": "active"}, after={"status": hold.status, "transaction_id": txn.id})
    return txn


def capture_hold(session: Session, hold_id: int) -> WalletTransaction:
    return _finish_hold(session, hold_id, "capture")


def release_hold(session: Session, hold_id: int) -> WalletTransaction:
    return _finish_hold(session, hold_id, "release")


def expire_holds(session: Session, *, now: datetime | None = None, limit: int = 100) -> int:
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise InvalidTransaction("زمان اجرای انقضای hold باید timezone-aware باشد")
    statement = (
        select(WalletHold.id)
        .where(WalletHold.status == "active", WalletHold.expires_at <= now)
        .order_by(WalletHold.expires_at.asc(), WalletHold.id.asc())
        .limit(limit)
        .with_for_update(skip_locked=True)
    )
    hold_ids = session.execute(statement).scalars().all()
    for hold_id in hold_ids:
        _finish_hold(session, hold_id, "release", expired=True)
        hold = session.get(WalletHold, hold_id)
        if hold and hold.purpose == "withdrawal":
            from app.models import WithdrawalRequest
            request = session.execute(
                select(WithdrawalRequest).where(WithdrawalRequest.hold_id == hold.id).with_for_update()
            ).scalar_one_or_none()
            if request and request.status in {"requested", "approved"}:
                request.status = "expired"
                request.reviewed_at = now
                request.review_note = "درخواست پس از پایان مهلت رزرو آزاد شد."
    return len(hold_ids)


def reconcile_balances(session: Session) -> list[dict[str, int]]:
    posted = (
        select(WalletPosting.account_id.label("account_id"), func.coalesce(func.sum(WalletPosting.amount_toman), 0).label("posted_total"))
        .group_by(WalletPosting.account_id)
        .subquery()
    )
    rows = session.execute(
        select(
            WalletAccount.id,
            WalletBalance.balance_toman,
            func.coalesce(posted.c.posted_total, 0),
        )
        .outerjoin(WalletBalance, WalletBalance.account_id == WalletAccount.id)
        .outerjoin(posted, posted.c.account_id == WalletAccount.id)
        .order_by(WalletAccount.id.asc())
    ).all()
    return [
        {"account_id": int(account_id), "balance_toman": int(balance or 0),
         "posted_total_toman": int(posted_total), "difference_toman": int((balance or 0) - posted_total)}
        for account_id, balance, posted_total in rows
        if (balance or 0) != posted_total
    ]
