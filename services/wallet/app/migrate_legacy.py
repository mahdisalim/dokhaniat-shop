"""Dry-run or apply the one-time import of legacy financial rows into Wallet."""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
from collections import defaultdict
from datetime import datetime, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import SessionLocal
from app.ledger import InsufficientBalance, PostingSpec, create_hold, ensure_account, post_txn, write_audit
from app.ledger_sync import _club_target, _payments_target
from app.models import (
    LedgerSyncState,
    PayoutBatch,
    PayoutBatchItem,
    WalletBalance,
    WalletHold,
    WalletAccount,
    WithdrawalRequest,
)

log = logging.getLogger("wallet.migrate_legacy")
PAGE_SIZE = 300
_NEVER_EXPIRES = datetime.max.replace(tzinfo=timezone.utc)


def _get(url: str, params: dict) -> dict:
    if not settings.internal_api_token:
        raise RuntimeError("INTERNAL_API_TOKEN must be configured for the read-only migration scan")
    with httpx.Client(timeout=30, headers={"X-Internal-Token": settings.internal_api_token}) as client:
        response = client.get(url, params=params)
        response.raise_for_status()
        payload = response.json()
    if not isinstance(payload, dict):
        raise RuntimeError(f"Invalid migration export response from {url}")
    return payload


def _payments_entries() -> list[dict]:
    base = settings.payments_service_url.rstrip("/")
    rows: list[dict] = []
    after_updated = None
    after_id = 0
    for _ in range(10000):
        params = {"limit": PAGE_SIZE, "after_id": after_id}
        if after_updated:
            params["after_updated"] = after_updated
        payload = _get(f"{base}/internal/ledger/export", params)
        page = payload.get("entries") or []
        rows.extend(page)
        after_updated = payload.get("next_updated")
        after_id = int(payload.get("next_id") or after_id)
        if not payload.get("more"):
            return rows
    raise RuntimeError("Payments ledger export exceeded the safety page limit")


def _id_pages(url: str, key: str) -> list[dict]:
    rows: list[dict] = []
    after_id = 0
    for _ in range(10000):
        payload = _get(url, {"after_id": after_id, "limit": PAGE_SIZE})
        page = payload.get(key) or []
        rows.extend(page)
        next_id = int(payload.get("next_id") or after_id)
        if not payload.get("more"):
            return rows
        if next_id <= after_id:
            raise RuntimeError(f"{url} returned a non-advancing page cursor")
        after_id = next_id
    raise RuntimeError(f"{url} exceeded the safety page limit")


def load_plan() -> dict:
    """Fetch every source through read-only service endpoints; do not write to Wallet."""
    payments_base = settings.payments_service_url.rstrip("/")
    club_base = settings.club_service_url.rstrip("/")
    payment_rows = _payments_entries()
    club_rows = _id_pages(f"{club_base}/internal/affiliate/commissions/export", "rows")
    payment_payouts = _id_pages(f"{payments_base}/internal/payouts/open-export", "payouts")
    club_payouts = _id_pages(f"{club_base}/internal/affiliate/payouts/export", "payouts")

    openings: list[dict] = []
    unsupported: list[dict] = []
    for row in payment_rows:
        if row.get("party") != "vendor":
            continue
        ref_key = f"payments:{row.get('ref_key') or row.get('id')}"
        target = _payments_target(row)
        if target:
            openings.append({"source": "payments", "ref_key": ref_key, "status": str(row.get("status") or ""),
                             "target": target})
        elif int(row.get("amount_toman") or 0) != 0 and row.get("status") != "void":
            unsupported.append({"source": "payments", "ref_key": ref_key, "status": row.get("status"),
                                "party": row.get("party"), "amount_toman": int(row.get("amount_toman") or 0)})

    for row in club_rows:
        ref_key = f"club:commission:{row.get('id')}"
        target = _club_target(row)
        if target:
            openings.append({"source": "club", "ref_key": ref_key,
                             "status": f"{row.get('status') or ''}:{row.get('commission_status') or ''}",
                             "target": target})
        for adjustment in row.get("adjustments") or []:
            adjusted = {**row, **adjustment, "row_type": "adjustment"}
            target = _club_target(adjusted)
            if target:
                openings.append({"source": "club", "ref_key": f"club:adjustment:{adjustment.get('id')}",
                                 "status": f"{adjustment.get('status') or ''}:{row.get('status') or ''}",
                                 "target": target})

    balances: dict[tuple[str, str, str], int] = defaultdict(int)
    for item in openings:
        holder_type, holder_id, bucket, amount = item["target"]
        balances[(holder_type, str(holder_id), bucket)] += int(amount)
    payment_item_count = sum(len(batch.get("items") or []) for batch in payment_payouts)
    opening_entries = []
    for item in openings:
        holder_type, holder_id, bucket, amount = item["target"]
        opening_entries.append({
            "source": item["source"],
            "ref_key": item["ref_key"],
            "status": item["status"],
            "holder_type": holder_type,
            "holder_id": str(holder_id),
            "bucket": bucket,
            "amount_toman": int(amount),
        })
    report = {
        "mode": "dry-run",
        "payments": {"ledger_rows_read": len(payment_rows), "opening_rows": sum(x["source"] == "payments" for x in openings),
                     "open_batches": len(payment_payouts), "open_items": payment_item_count},
        "club": {"commission_rows_read": len(club_rows), "opening_rows": sum(x["source"] == "club" for x in openings),
                 "open_cash_payouts": len(club_payouts),
                 "open_cash_total_toman": sum(int(x.get("amount_toman") or 0) for x in club_payouts)},
        "opening_entries": opening_entries,
        "open_payout_batches": {
            "payments": [{
                "id": batch.get("id"),
                "status": batch.get("status"),
                "items": [{"id": item.get("id"), "vendor_id": str(item.get("vendor_id") or ""),
                           "amount_toman": int(item.get("amount_toman") or 0)}
                          for item in batch.get("items") or []],
            } for batch in payment_payouts],
            "club": [{"id": row.get("id"), "cash_batch_id": row.get("cash_batch_id"),
                      "creator_user_id": str(row.get("creator_user_id") or ""),
                      "status": row.get("status"), "amount_toman": int(row.get("amount_toman") or 0)}
                     for row in club_payouts],
        },
        "opening_balances": [{"holder_type": k[0], "holder_id": k[1], "bucket": k[2], "amount_toman": v}
                             for k, v in sorted(balances.items())],
        "warnings": unsupported,
    }
    return {"report": report, "opening_rows": openings, "payments_payouts": payment_payouts,
            "club_payouts": club_payouts}


def _opening_state(session: Session, item: dict) -> bool:
    """Post one deterministic opening transaction and its source snapshot."""
    if session.get(LedgerSyncState, item["ref_key"]):
        return False
    holder_type, holder_id, bucket, amount = item["target"]
    amount = int(amount)
    if amount == 0:
        return False
    source_digest = hashlib.sha256(item["ref_key"].encode()).hexdigest()
    version_key = f"opening:{holder_type}:{source_digest}"
    post_txn(session, "opening_balance", [
        PostingSpec(holder_type, holder_id, bucket, amount),
        PostingSpec("system", "legacy_opening", "adjustments", -amount),
    ], version_key, ref_type=f"legacy_{item['source']}",
        ref_id=item["ref_key"] if len(item["ref_key"]) <= 128 else f"sha256:{source_digest}",
        holder_type=holder_type if holder_type != "system" else None,
        holder_id=holder_id if holder_type != "system" else None,
        actor="system:legacy-migration", note_fa="انتقال ماندهٔ دفتر قدیمی به کیف پول")
    session.add(LedgerSyncState(
        ref_key=item["ref_key"], source=item["source"],
        synced_holder_type=holder_type, synced_holder_id=str(holder_id), synced_bucket=bucket,
        synced_amount=amount, synced_status=str(item["status"] or "")[:24], sync_version=1,
        updated_at=datetime.now(timezone.utc),
    ))
    write_audit(session, actor_type="system", actor_id="legacy-migration", action="ledger.opening_imported",
                entity="wallet_transaction", entity_id=version_key,
                after={"source": item["source"], "ref_key": item["ref_key"], "holder_type": holder_type,
                       "holder_id": str(holder_id), "bucket": bucket, "amount_toman": amount})
    session.flush()
    return True


def _withdrawal_idempotency(source_ref: str) -> str:
    return f"legacy:{hashlib.sha256(source_ref.encode()).hexdigest()}"


def _new_legacy_hold(session: Session, *, source_ref: str, holder_type: str, holder_id: str,
                     amount: int, from_reserved: bool, requested_by: str) -> WithdrawalRequest:
    key = _withdrawal_idempotency(source_ref)
    existing = session.execute(select(WithdrawalRequest).where(
        WithdrawalRequest.idempotency_key == key
    ).with_for_update()).scalar_one_or_none()
    if existing:
        return existing
    if amount <= 0:
        raise RuntimeError(f"Legacy payout {source_ref} has a non-positive amount")
    available_account = ensure_account(session, holder_type, holder_id, "available")
    if from_reserved:
        reserved = session.execute(select(WalletBalance.balance_toman).join(
            WalletAccount, WalletAccount.id == WalletBalance.account_id
        ).where(WalletAccount.holder_type == holder_type, WalletAccount.holder_id == holder_id,
                WalletAccount.bucket == "reserved")).scalar_one_or_none() or 0
        if int(reserved) < amount:
            raise RuntimeError(f"Legacy payout {source_ref} exceeds the mirrored reserved balance")
        hold_key = f"legacy-hold:{hashlib.sha256(source_ref.encode()).hexdigest()}"
        request_hash = hashlib.sha256(source_ref.encode()).hexdigest()
        hold = WalletHold(
            holder_type=holder_type, holder_id=holder_id, purpose="withdrawal", ref_id=source_ref,
            amount_toman=amount,
            allocation_json=[{"account_id": available_account.id, "bucket": "available", "amount_toman": amount, "lot_id": None}],
            status="active", expires_at=_NEVER_EXPIRES, idempotency_key=hold_key,
            request_hash=request_hash,
        )
        session.add(hold)
        session.flush()
    else:
        hold = create_hold(session, holder_type=holder_type, holder_id=holder_id, purpose="withdrawal",
                           amount_toman=amount, idempotency_key=f"legacy-hold:{source_ref}"[:200],
                           expires_at=_NEVER_EXPIRES, ref_id=source_ref,
                           actor="system:legacy-migration")
    row = WithdrawalRequest(
        holder_type=holder_type, holder_id=holder_id, amount_toman=amount,
        status="requested", hold_id=hold.id, iban_snapshot_masked="",
        requested_by=requested_by[:128], review_note="درخواست از سامانهٔ تسویهٔ قبلی منتقل شد.",
        idempotency_key=key,
    )
    session.add(row)
    session.flush()
    write_audit(session, actor_type="system", actor_id="legacy-migration", action="withdrawal.migrated",
                entity="withdrawal", entity_id=row.id,
                after={"source_ref": source_ref, "holder_type": holder_type, "holder_id": holder_id,
                       "amount_toman": amount, "from_reserved": from_reserved})
    return row


def apply_plan(plan: dict) -> dict:
    """Apply opening rows and translate open old payouts, idempotently."""
    opening_rows = sorted(plan["opening_rows"], key=lambda x: (
        x["target"][0], str(x["target"][1]), x["target"][2], int(x["target"][3]) < 0,
        x["ref_key"],
    ))
    written = 0
    batch_count = 0
    withdrawal_count = 0
    payout_item_count = 0
    with SessionLocal.begin() as session:
        for item in opening_rows:
            written += int(_opening_state(session, item))

        for old_batch in plan["payments_payouts"]:
            old_items = old_batch.get("items") or []
            if not old_items:
                continue
            source_ref = f"payments:payout:{old_batch.get('id')}"
            batch = session.execute(select(PayoutBatch).where(PayoutBatch.source_ref == source_ref)
                                    .with_for_update()).scalar_one_or_none()
            if batch is None:
                batch = PayoutBatch(source_ref=source_ref, adapter="csv_manual", status="draft",
                                    created_by=f"legacy:payments:{old_batch.get('created_by') or 'admin'}",
                                    approved_by=None, total_toman=0, items_count=0)
                session.add(batch)
                session.flush()
                batch_count += 1
            for item in old_items:
                vendor_id = str(item.get("vendor_id") or "")
                amount = int(item.get("amount_toman") or 0)
                if not vendor_id or amount <= 0:
                    raise RuntimeError(f"Legacy Payments payout {source_ref} contains an invalid item")
                request_ref = f"{source_ref}:vendor:{vendor_id}"
                request_key = _withdrawal_idempotency(request_ref)
                existing_request = session.execute(select(WithdrawalRequest).where(
                    WithdrawalRequest.idempotency_key == request_key
                )).scalar_one_or_none()
                request = _new_legacy_hold(session, source_ref=request_ref, holder_type="vendor", holder_id=vendor_id,
                                           amount=amount, from_reserved=True, requested_by=f"legacy:{source_ref}")
                withdrawal_count += int(existing_request is None)
                request.status = "batched"
                existing_item = session.execute(select(PayoutBatchItem).where(
                    PayoutBatchItem.withdrawal_id == request.id
                )).scalar_one_or_none()
                if not existing_item:
                    session.add(PayoutBatchItem(batch_id=batch.id, withdrawal_id=request.id,
                                                amount_toman=amount, status="pending"))
                    batch.total_toman += amount
                    batch.items_count += 1
                    payout_item_count += 1

        exported_club: dict[str, list[dict]] = defaultdict(list)
        for payout in plan["club_payouts"]:
            holder_id = str(payout.get("creator_user_id") or "")
            amount = int(payout.get("amount_toman") or 0)
            status = str(payout.get("status") or "requested")
            if not holder_id or amount <= 0:
                raise RuntimeError(f"Legacy Club cash payout {payout.get('id')} has invalid holder or amount")
            source_ref = f"club:affiliate-payout:{payout.get('id')}"
            request_key = _withdrawal_idempotency(source_ref)
            existing_request = session.execute(select(WithdrawalRequest).where(
                WithdrawalRequest.idempotency_key == request_key
            )).scalar_one_or_none()
            request = _new_legacy_hold(session, source_ref=source_ref, holder_type="creator", holder_id=holder_id,
                                       amount=amount, from_reserved=False, requested_by=f"legacy:club:{payout.get('id')}")
            withdrawal_count += int(existing_request is None)
            if status in {"approved", "exported"}:
                request.status = "approved" if status == "approved" else "batched"
                request.reviewed_by = "legacy:club"
                request.reviewed_at = datetime.now(timezone.utc)
            if status == "exported":
                exported_club[str(payout.get("cash_batch_id") or payout.get("id"))].append(
                    {"payout": payout, "withdrawal": request})

        for old_batch_ref, rows in exported_club.items():
            source_ref = f"club:cash-batch:{old_batch_ref}"
            batch = session.execute(select(PayoutBatch).where(PayoutBatch.source_ref == source_ref)
                                    .with_for_update()).scalar_one_or_none()
            if batch is None:
                batch = PayoutBatch(source_ref=source_ref, adapter="csv_manual", status="exported",
                                    created_by="legacy:club-cash-batch", approved_by="legacy:club-cash-batch",
                                    exported_at=datetime.now(timezone.utc), total_toman=0, items_count=0)
                session.add(batch)
                session.flush()
                batch_count += 1
            for item in rows:
                request = item["withdrawal"]
                existing_item = session.execute(select(PayoutBatchItem).where(
                    PayoutBatchItem.withdrawal_id == request.id
                )).scalar_one_or_none()
                if not existing_item:
                    amount = int(request.amount_toman)
                    session.add(PayoutBatchItem(batch_id=batch.id, withdrawal_id=request.id,
                                                amount_toman=amount, status="pending"))
                    batch.total_toman += amount
                    batch.items_count += 1
                    payout_item_count += 1

    return {"opening_transactions_written": written, "batches_created": batch_count,
            "withdrawal_requests_created": withdrawal_count, "payout_items_created": payout_item_count}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Migrate the old Payments and Club financial ledgers into Wallet")
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--dry-run", action="store_true", help="read sources and print the migration report without writing")
    modes.add_argument("--apply", action="store_true", help="write deterministic opening entries and migrate open payouts")
    args = parser.parse_args(argv)
    plan = load_plan()
    if args.dry_run:
        print(json.dumps(plan["report"], ensure_ascii=False, indent=2))
        return 0
    outcome = apply_plan(plan)
    print(json.dumps({"mode": "apply", "report": plan["report"], "result": outcome}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
