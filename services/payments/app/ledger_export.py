"""Read-only cursor feed for the wallet's immutable ledger mirror."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session

from app.db import get_db
from app.config import settings
from app.models import LedgerEntry, Payment, Payout, PayoutItem

router = APIRouter()


@router.get("/internal/ledger/export")
def export_ledger(
    after_updated: datetime | None = None,
    after_id: int = Query(0, ge=0),
    limit: int = Query(300, ge=1, le=500),
    db: Session = Depends(get_db),
):
    changed_at = func.coalesce(LedgerEntry.updated_at, LedgerEntry.created_at)
    lag_sec = max(0, int(settings.ledger_export_lag_sec))
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=lag_sec)
    query = db.query(LedgerEntry).filter(changed_at <= cutoff).order_by(changed_at.asc(), LedgerEntry.id.asc())
    if after_updated is not None:
        after_updated = after_updated if after_updated.tzinfo else after_updated.replace(tzinfo=timezone.utc)
        query = query.filter(or_(changed_at > after_updated, and_(changed_at == after_updated, LedgerEntry.id > after_id)))
    elif after_id:
        query = query.filter(LedgerEntry.id > after_id)
    rows = query.limit(limit + 1).all()
    more = len(rows) > limit
    rows = rows[:limit]
    entries = []
    for row in rows:
        customer_id = None
        customer_payment = None
        if row.party == "customer" and row.order_id:
            customer_payment = (db.query(Payment).filter(
                Payment.order_id == row.order_id, Payment.purpose == "order",
                Payment.status.in_(("paid", "paid_order_sync_failed", "wallet_order_sync_pending")),
            ).order_by(Payment.id.desc()).first())
            if customer_payment is None:
                customer_payment = (db.query(Payment).filter(
                    Payment.order_id == row.order_id, Payment.purpose == "order",
                ).order_by(Payment.id.desc()).first())
            customer_id = customer_payment.user_id if customer_payment else None
        changed = row.updated_at or row.created_at
        if changed and changed.tzinfo is None:
            changed = changed.replace(tzinfo=timezone.utc)
        entries.append({
            "id": row.id,
            "ref_key": row.ref_key,
            "party": row.party,
            "customer_id": customer_id,
            "payment_id": int(customer_payment.id) if customer_payment else None,
            "payment_gateway_code": customer_payment.gateway_code if customer_payment else None,
            "reference": row.reference or "",
            "vendor_id": row.vendor_id,
            "kind": row.kind,
            "amount_toman": int(row.amount_toman or 0),
            "status": row.status,
            "reference": row.reference,
            "order_id": row.order_id,
            "vendor_order_id": row.vendor_order_id,
            "return_id": row.return_id,
            "channel": row.channel,
            "changed_at": changed.isoformat() if changed else None,
        })
    last = rows[-1] if rows else None
    last_changed = (last.updated_at or last.created_at) if last else after_updated
    if last_changed and last_changed.tzinfo is None:
        last_changed = last_changed.replace(tzinfo=timezone.utc)
    return {
        "entries": entries,
        "next_updated": last_changed.isoformat() if last_changed else None,
        "next_id": last.id if last else after_id,
        "more": more,
    }


@router.get("/internal/payouts/open-export")
def export_open_payouts(
    after_id: int = Query(0, ge=0),
    limit: int = Query(300, ge=1, le=500),
    db: Session = Depends(get_db),
):
    """Read-only export of pending rows in legacy draft payout batches."""
    batches = (db.query(Payout).filter(Payout.id > after_id, Payout.status == "draft")
               .order_by(Payout.id.asc()).limit(limit + 1).all())
    more = len(batches) > limit
    batches = batches[:limit]
    payouts = []
    for batch in batches:
        items = (db.query(PayoutItem).filter(PayoutItem.payout_id == batch.id, PayoutItem.status == "pending")
                 .order_by(PayoutItem.id.asc()).all())
        payouts.append({
            "id": batch.id,
            "status": batch.status,
            "created_by": batch.created_by,
            "created_at": batch.created_at.isoformat() if batch.created_at else None,
            "items": [{
                "id": item.id,
                "vendor_id": str(item.vendor_id),
                "vendor_name_fa": item.vendor_name_fa,
                "amount_toman": int(item.amount_toman or 0),
                "breakdown": json.loads(item.breakdown_json or "{}"),
                "created_at": item.created_at.isoformat() if item.created_at else None,
            } for item in items],
        })
    return {"payouts": payouts, "next_id": batches[-1].id if batches else after_id, "more": more}
