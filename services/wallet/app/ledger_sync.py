"""Import mutable legacy ledger rows as immutable wallet postings."""
from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.internal_auth import internal_headers
from app.ledger import PostingSpec, post_txn
from app.order_payments import refund_order
from app.models import LedgerSyncCursor, LedgerSyncState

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
        if status == "refund_due" and customer_id:
            return "customer", customer_id, "refund", amount
        # A manually completed card refund must remove the wallet refund due.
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


def sync_payments(session: Session) -> int:
    cursor = session.get(LedgerSyncCursor, "payments")
    after_updated = cursor.updated_at.isoformat() if cursor and cursor.updated_at else None
    after_id = cursor.row_id if cursor else 0
    written = 0
    for _ in range(MAX_SYNC_PAGES):
        params = {"limit": PAGE_SIZE, "after_id": after_id}
        if after_updated:
            params["after_updated"] = after_updated
        payload = _request(f"{settings.payments_service_url.rstrip('/')}/internal/ledger/export", params)
        rows = payload.get("entries") or []
        for row in rows:
            party = row.get("party")
            if party not in {"vendor", "customer"}:
                continue
            if party == "vendor" and not settings.feature_wallet_vendor:
                continue
            ref = f"payments:{row['ref_key']}"
            status = str(row.get("status") or "")
            if party == "customer" and row.get("payment_gateway_code") == "wallet":
                if status in {"refund_due", "refunded"} and not row.get("reference"):
                    payment_id = row.get("payment_id")
                    customer_id = row.get("customer_id")
                    if payment_id and customer_id:
                        refund_order(
                            session, holder_id=str(customer_id), payment_id=int(payment_id),
                            amount_toman=abs(int(row.get("amount_toman") or 0)), refund_ref=str(row["ref_key"]),
                        )
                elif row.get("reference"):
                    sync_row(session, source="payments", ref_key=ref, status=status, target=None)
                continue
            written += int(sync_row(session, source="payments", ref_key=ref, status=status, target=_payments_target(row)))
        next_updated = _dt(payload.get("next_updated"))
        next_id = int(payload.get("next_id") or 0)
        cursor = cursor or LedgerSyncCursor(source="payments")
        cursor.updated_at, cursor.row_id = next_updated, next_id
        session.add(cursor)
        session.commit()
        after_updated, after_id = next_updated.isoformat() if next_updated else None, next_id
        if not payload.get("more"):
            break
    return written


def sync_club(session: Session) -> int:
    cursor = session.get(LedgerSyncCursor, "club")
    after_id = cursor.row_id if cursor else 0
    written = 0
    for _ in range(MAX_SYNC_PAGES):
        payload = _request(
            f"{settings.club_service_url.rstrip('/')}/internal/affiliate/commissions/export",
            {"after_id": after_id, "limit": PAGE_SIZE},
        )
        rows = payload.get("rows") or []
        for row in rows:
            ref = f"club:{row.get('row_type')}:{row.get('id')}"
            written += int(sync_row(
                session,
                source="club",
                ref_key=ref,
                status=f"{row.get('status') or ''}:{row.get('commission_status') or ''}",
                target=_club_target(row),
            ))
            for adjustment in row.get("adjustments") or []:
                adjustment_ref = f"club:adjustment:{adjustment.get('id')}"
                adjustment_row = {**row, **adjustment, "row_type": "adjustment"}
                written += int(sync_row(
                    session,
                    source="club",
                    ref_key=adjustment_ref,
                    status=f"{adjustment.get('status') or ''}:{row.get('status') or ''}",
                    target=_club_target(adjustment_row),
                ))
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
