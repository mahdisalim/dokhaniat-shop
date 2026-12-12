"""Import mutable legacy ledger rows as immutable wallet postings."""
from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.internal_auth import internal_headers
from app.ledger import PostingSpec, post_txn
from app.order_payments import refund_order
from app.models import LedgerSyncCursor, LedgerSyncFailure, LedgerSyncState, WalletTransaction

log = logging.getLogger("wallet.ledger_sync")
PAGE_SIZE = 300
MAX_SYNC_PAGES = 100


def _bounded_ref_id(value: str) -> str:
    value = str(value)
    return value if len(value) <= 128 else f"sha256:{hashlib.sha256(value.encode()).hexdigest()}"


def _dt(value: str | None) -> datetime | None:
    if not value:
        return None
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return result if result.tzinfo else result.replace(tzinfo=timezone.utc)


def _payments_target(row: dict) -> tuple[str, str, str, int] | None:
    party, status = row.get("party"), row.get("status")
    amount = int(row.get("amount_toman") or 0)
    if amount == 0:
        return None
    if party == "customer" and row.get("payment_gateway_code") == "wallet":
        return None
    if party == "vendor":
        vendor_id = str(row.get("vendor_id") or "")
        if not vendor_id:
            return None
        buckets = {"pending": "pending", "payable": "available", "in_payout": "reserved"}
        if status in buckets:
            return "vendor", vendor_id, buckets[status], amount
        if status == "paid":
            return "system", f"payout_clearing:vendor:{vendor_id}", "clearing", amount
    elif party == "customer":
        customer_id = str(row.get("customer_id") or row.get("user_id") or "")
        reference = str(row.get("reference") or "")
        # A customer-selected card refund has left the wallet and must stay in the
        # legacy card queue. A wallet refund remains mirrored after its queue row
        # is atomically marked refunded in Payments.
        if status == "refund_due" and reference.startswith("wallet-card:"):
            return "system", "customer_refund_clearing", "clearing", amount
        if status == "refunded" and reference.startswith("wallet:") and customer_id:
            return "customer", customer_id, "refund", amount
        if (status == "refund_due" and customer_id and settings.feature_wallet
                and (settings.feature_wallet_pay_orders or settings.feature_wallet_customer_topup)):
            return "customer", customer_id, "refund", amount
    return None


def _club_target(row: dict) -> tuple[str, str, str, int] | None:
    if row.get("payout_mode") != "cash":
        return None
    creator_id = str(row.get("creator_user_id") or "")
    amount = int(row.get("amount_toman") or 0)
    if not creator_id or amount == 0:
        return None
    status = row.get("status")
    if row.get("row_type") == "adjustment":
        if status == "accepted" and row.get("commission_status") in {"approved", "payout_requested", "payout_rejected"}:
            return "creator", creator_id, "available", amount
        return None
    if status == "pending":
        return "creator", creator_id, "pending", amount
    if status in {"approved", "payout_requested", "payout_rejected"}:
        return "creator", creator_id, "available", amount
    if status == "paid":
        return "system", f"payout_clearing:creator:{creator_id}", "clearing", amount
    return None


def sync_row(
    session: Session,
    *,
    source: str,
    ref_key: str,
    status: str,
    target: tuple[str, str, str, int] | None,
    now: datetime | None = None,
) -> bool:
    """Move one source row to its latest bucket, without editing prior transactions."""
    now = now or datetime.now(timezone.utc)
    state = session.get(LedgerSyncState, ref_key)
    target = target if target and target[3] else None
    new_holder, new_holder_id, new_bucket, new_amount = target or (None, None, None, 0)
    old_target = (state.synced_holder_type, state.synced_holder_id, state.synced_bucket, int(state.synced_amount)) if state else (None, None, None, 0)
    new_target = (new_holder, new_holder_id, new_bucket, new_amount)
    if old_target == new_target:
        if state and state.synced_status != status:
            state.synced_status = status[:24]
            state.updated_at = now
        return False

    deltas: dict[tuple[str, str, str], int] = {}
    old_type, old_id, old_bucket, old_amount = old_target
    if old_type and old_id and old_bucket and old_amount:
        key = (old_type, old_id, old_bucket)
        deltas[key] = deltas.get(key, 0) - old_amount
    if new_holder and new_holder_id and new_bucket and new_amount:
        key = (new_holder, new_holder_id, new_bucket)
        deltas[key] = deltas.get(key, 0) + new_amount
    deltas = {key: value for key, value in deltas.items() if value}
    if deltas:
        specs = [PostingSpec(*key, value) for key, value in sorted(deltas.items())]
        total = sum(spec.amount_toman for spec in specs)
        if total:
            specs.append(PostingSpec("system", f"ledger_mirror:{source}", "mirror", -total))
        version = int(state.sync_version or 0) + 1 if state else 1
        post_txn(
            session,
            "mirror_adjust",
            specs,
            f"mirror:{source}:{hashlib.sha256(ref_key.encode()).hexdigest()}:v{version}",
            ref_type=f"legacy_{source}",
            ref_id=_bounded_ref_id(ref_key),
            holder_type=new_holder,
            holder_id=new_holder_id,
            actor="system:ledger-sync",
            note_fa="همگام‌سازی دفتر قدیمی با کیف پول",
        )
    if state is None:
        state = LedgerSyncState(ref_key=ref_key, source=source, sync_version=0)
        session.add(state)
    state.synced_holder_type = new_holder
    state.synced_holder_id = new_holder_id
    state.synced_bucket = new_bucket
    state.synced_amount = new_amount
    state.synced_status = status[:24]
    state.sync_version = int(state.sync_version or 0) + 1
    state.updated_at = now
    session.flush()
    return bool(deltas)


def _request(url: str, params: dict) -> dict:
    if not settings.internal_api_token:
        raise RuntimeError("INTERNAL_API_TOKEN is required for wallet ledger sync")
    with httpx.Client(timeout=20, headers=internal_headers()) as client:
        response = client.get(url, params=params)
        response.raise_for_status()
        payload = response.json()
    if not isinstance(payload, dict):
        raise RuntimeError("ledger export returned an invalid response")
    return payload


def _post_wallet_refund(entry_id: int, txn_id: int) -> None:
    headers = internal_headers()
    if not headers:
        raise RuntimeError("INTERNAL_API_TOKEN is required for wallet refund sync")
    url = f"{settings.payments_service_url.rstrip('/')}/internal/ledger/entries/{entry_id}/wallet-refunded"
    with httpx.Client(timeout=20, headers=headers) as client:
        response = client.post(url, json={"txn_id": txn_id})
        response.raise_for_status()


def _wallet_refund_txn_id(session: Session, ref_key: str) -> int:
    state = session.get(LedgerSyncState, ref_key)
    if not state or state.synced_holder_type != "customer" or state.synced_bucket != "refund":
        raise RuntimeError("wallet refund transaction is not present in the mirror")
    digest = hashlib.sha256(ref_key.encode()).hexdigest()
    key = f"mirror:payments:{digest}:v{int(state.sync_version or 0)}"
    txn_id = session.scalar(select(WalletTransaction.id).where(WalletTransaction.idempotency_key == key))
    if txn_id is None:
        raise RuntimeError("wallet refund transaction id is missing")
    return int(txn_id)


def _process_payment_row(session: Session, row: dict) -> bool:
    if row.get("party") not in {"vendor", "customer"}:
        return False
    ref = f"payments:{row['ref_key']}"
    status = str(row.get("status") or "")
    if row.get("party") == "customer" and row.get("payment_gateway_code") == "wallet":
        if status in {"refund_due", "refunded"} and not row.get("reference"):
            payment_id = row.get("payment_id")
            customer_id = row.get("customer_id")
            amount_toman = abs(int(row.get("amount_toman") or 0))
            if not payment_id or not customer_id or amount_toman <= 0:
                raise RuntimeError("wallet order refund is missing its payment, customer, or amount")
            refund = refund_order(
                session, holder_id=str(customer_id), payment_id=int(payment_id),
                amount_toman=amount_toman, refund_ref=str(row["ref_key"]),
            )
            row["_wallet_order_refund_txn_id"] = int(refund["transaction_id"])
        # Wallet-funded orders and their refunds are already accounted for by
        # the wallet hold/refund ledger. Keep the source status without mirroring
        # the same amount a second time.
        return sync_row(session, source="payments", ref_key=ref, status=status, target=None)
    return sync_row(session, source="payments", ref_key=ref, status=status, target=_payments_target(row))


def _after_payment_sync(session: Session, row: dict) -> None:
    if row.get("party") == "customer" and row.get("payment_gateway_code") == "wallet":
        txn_id = row.get("_wallet_order_refund_txn_id")
        if txn_id:
            _post_wallet_refund(int(row["id"]), int(txn_id))
        return
    target = _payments_target(row)
    if (row.get("party") == "customer" and row.get("status") == "refund_due" and target
            and target[0] == "customer" and target[2] == "refund"):
        ref = f"payments:{row['ref_key']}"
        _post_wallet_refund(int(row["id"]), _wallet_refund_txn_id(session, ref))


def _process_club_payload(session: Session, payload: dict) -> bool:
    if payload.get("event_type") == "adjustment":
        row, adjustment = payload["row"], payload["adjustment"]
        ref = f"club:adjustment:{adjustment.get('id')}"
        merged = {**row, **adjustment, "row_type": "adjustment"}
        status = f"{adjustment.get('status') or ''}:{row.get('status') or ''}"
        return sync_row(session, source="club", ref_key=ref, status=status, target=_club_target(merged))
    row = payload
    ref = f"club:{row.get('row_type')}:{row.get('id')}"
    status = f"{row.get('status') or ''}:{row.get('commission_status') or ''}"
    return sync_row(session, source="club", ref_key=ref, status=status, target=_club_target(row))


def _record_failure(session: Session, *, source: str, ref_key: str, payload: dict, error: Exception) -> None:
    now = datetime.now(timezone.utc)
    failure = session.get(LedgerSyncFailure, ref_key)
    message = f"{type(error).__name__}: {error}"[:2000]
    if failure is None:
        session.add(LedgerSyncFailure(
            ref_key=ref_key, source=source, payload_json=payload, last_error=message,
            attempts=1, last_attempt_at=now,
        ))
    else:
        failure.source = source
        failure.payload_json = payload
        failure.last_error = message
        failure.attempts = int(failure.attempts or 0) + 1
        failure.last_attempt_at = now
        failure.resolved_at = None
    session.flush()


def _attempt_sync_row(
    session: Session, *, source: str, ref_key: str, payload: dict, processor, after_commit=None,
) -> tuple[bool, bool]:
    try:
        with session.begin_nested():
            written = bool(processor(session, payload))
        # Commit wallet state before notifying Payments. The notification is
        # idempotent, and a lost response must retry with the same txn id.
        session.commit()
        if after_commit:
            after_commit(session, payload)
        failure = session.get(LedgerSyncFailure, ref_key)
        if failure and failure.resolved_at is None:
            failure.resolved_at = datetime.now(timezone.utc)
        session.commit()
        return written, False
    except Exception as exc:
        # The nested transaction has rolled back this source row only. Persist a
        # retry record and keep the rest of the page moving.
        _record_failure(session, source=source, ref_key=ref_key, payload=payload, error=exc)
        session.commit()
        log.warning("ledger sync quarantined one %s row (%s): %s", source, ref_key, type(exc).__name__)
        return False, True


def _retry_sync_failures(session: Session, *, source: str, processor, after_commit=None) -> tuple[set[str], int]:
    failures = (session.query(LedgerSyncFailure)
                .filter(LedgerSyncFailure.source == source, LedgerSyncFailure.resolved_at.is_(None))
                .order_by(LedgerSyncFailure.last_attempt_at.asc()).limit(PAGE_SIZE).all())
    failed_refs: set[str] = set()
    written = 0
    for failure in failures:
        ref_key = failure.ref_key
        payload = dict(failure.payload_json or {})
        changed, failed = _attempt_sync_row(
            session, source=source, ref_key=ref_key, payload=payload, processor=processor, after_commit=after_commit,
        )
        written += int(changed)
        if failed:
            failed_refs.add(ref_key)
    return failed_refs, written


def _refresh_quarantined_payload(session: Session, *, ref_key: str, payload: dict) -> None:
    failure = session.get(LedgerSyncFailure, ref_key)
    if failure is None or failure.resolved_at is not None:
        return
    # Keep the latest source state for the next retry without counting this
    # refresh as another failed attempt.
    failure.payload_json = dict(payload)
    session.add(failure)


def sync_payments(session: Session) -> int:
    failed_refs, written = _retry_sync_failures(
        session, source="payments", processor=_process_payment_row, after_commit=_after_payment_sync,
    )
    cursor = session.get(LedgerSyncCursor, "payments")
    after_updated = cursor.updated_at if cursor and cursor.updated_at else None
    high_updated = after_updated
    if high_updated and high_updated.tzinfo is None:
        high_updated = high_updated.replace(tzinfo=timezone.utc)
    high_id = cursor.row_id if cursor else 0
    after_id = cursor.row_id if cursor else 0
    if after_updated:
        if after_updated.tzinfo is None:
            after_updated = after_updated.replace(tzinfo=timezone.utc)
        after_updated = after_updated - timedelta(seconds=max(0, settings.ledger_sync_overlap_sec))
        after_id = 0
    for _ in range(MAX_SYNC_PAGES):
        params = {"limit": PAGE_SIZE, "after_id": after_id}
        if after_updated:
            params["after_updated"] = after_updated.isoformat()
        payload = _request(f"{settings.payments_service_url.rstrip('/')}/internal/ledger/export", params)
        rows = payload.get("entries") or []
        for row in rows:
            party = row.get("party")
            if party not in {"vendor", "customer"}:
                continue
            if party == "vendor" and not settings.feature_wallet_vendor:
                continue
            ref = f"payments:{row['ref_key']}"
            if ref in failed_refs:
                _refresh_quarantined_payload(session, ref_key=ref, payload=row)
                continue
            changed, failed = _attempt_sync_row(
                session, source="payments", ref_key=ref, payload=row, processor=_process_payment_row,
                after_commit=_after_payment_sync,
            )
            written += int(changed)
            if failed:
                failed_refs.add(ref)
        next_updated = _dt(payload.get("next_updated"))
        next_id = int(payload.get("next_id") or 0)
        if not payload.get("more") and high_updated:
            if next_updated is None or next_updated < high_updated:
                next_updated, next_id = high_updated, high_id
            elif next_updated == high_updated:
                next_id = max(next_id, high_id)
        cursor = cursor or LedgerSyncCursor(source="payments")
        cursor.updated_at, cursor.row_id = next_updated, next_id
        session.add(cursor)
        session.commit()
        after_updated, after_id = next_updated.isoformat() if next_updated else None, next_id
        if not payload.get("more"):
            break
    return written


def sync_club(session: Session) -> int:
    failed_refs, written = _retry_sync_failures(session, source="club", processor=_process_club_payload)
    cursor = session.get(LedgerSyncCursor, "club")
    after_id = cursor.row_id if cursor else 0
    for _ in range(MAX_SYNC_PAGES):
        payload = _request(
            f"{settings.club_service_url.rstrip('/')}/internal/affiliate/commissions/export",
            {"after_id": after_id, "limit": PAGE_SIZE},
        )
        rows = payload.get("rows") or []
        for row in rows:
            ref = f"club:{row.get('row_type')}:{row.get('id')}"
            if ref in failed_refs:
                _refresh_quarantined_payload(session, ref_key=ref, payload=row)
            else:
                changed, failed = _attempt_sync_row(
                    session, source="club", ref_key=ref, payload=row, processor=_process_club_payload,
                )
                written += int(changed)
                if failed:
                    failed_refs.add(ref)
            for adjustment in row.get("adjustments") or []:
                adjustment_ref = f"club:adjustment:{adjustment.get('id')}"
                adjustment_payload = {"event_type": "adjustment", "row": row, "adjustment": adjustment}
                if adjustment_ref in failed_refs:
                    _refresh_quarantined_payload(session, ref_key=adjustment_ref, payload=adjustment_payload)
                    continue
                changed, failed = _attempt_sync_row(
                    session, source="club", ref_key=adjustment_ref, payload=adjustment_payload,
                    processor=_process_club_payload,
                )
                written += int(changed)
                if failed:
                    failed_refs.add(adjustment_ref)
        next_id = int(payload.get("next_id") or 0)
        if payload.get("more") and next_id <= after_id:
            raise RuntimeError("Club commission export returned a non-advancing page cursor")
        after_id = next_id
        cursor = cursor or LedgerSyncCursor(source="club")
        cursor.row_id = after_id
        session.add(cursor)
        session.commit()
        if not payload.get("more"):
            # Club rows do not expose a stable updated_at cursor. Scan in bounded
            # slices, then start a fresh sweep so changes to older rows are seen.
            cursor.row_id = 0
            session.add(cursor)
            session.commit()
            break
    return written


def sync_all(session: Session) -> dict[str, int]:
    return {"payments": sync_payments(session), "club": sync_club(session)}
