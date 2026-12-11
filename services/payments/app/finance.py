"""Phase 3b: seller balances, payout batches (CSV for the bank), refunds — admin + internal API."""
from __future__ import annotations

import csv
from typing import Literal
import io
import json
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import ledger as L
from app.config import settings
from app.db import get_db
from app.internal_auth import internal_headers
from app.models import LedgerEntry, Payment, Payout, PayoutItem
from app.security import get_auth_payload, require_admin

router = APIRouter()
BUCKETS = ("pending", "payable", "in_payout", "paid")
GROUP = {"sale": "sales", "commission": "commission", "service_fee": "service_fees", "shipping": "shipping",
         "refund_debit": "refunds", "commission_reversal": "refunds", "refund_cost": "refunds",
         "club_rebate": "adjustments", "affiliate_vendor_fee": "adjustments", "adjustment": "adjustments"}


def _err(code: int, key: str, fa: str):
    raise HTTPException(code, detail={"code": key, "message_fa": fa})


def _who(a: dict) -> str:
    return str(a.get("name") or a.get("email") or a.get("sub") or "admin")[:128]


def _iso(d):
    if d is None:
        return None
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).isoformat()


Channel = Literal["retail", "wholesale"]


class ClubLedgerEntryIn(BaseModel):
    ref_key: str = Field(min_length=8, max_length=80, pattern=r"^[A-Za-z0-9:_-]+$")
    vendor_id: int = Field(ge=1)
    kind: Literal["club_rebate", "affiliate_vendor_fee"]
    amount_toman: int = Field(gt=0)
    direction: Literal["credit", "debit"] = "credit"
    note_fa: str = Field("", max_length=255)
    channel: Channel = "retail"


class WalletRefundedIn(BaseModel):
    txn_id: int = Field(gt=0)


class WalletCardSelectedIn(BaseModel):
    ref_key: str = Field(min_length=1, max_length=96)
    txn_id: int = Field(gt=0)


class WalletPaymentCardSelectedIn(BaseModel):
    txn_id: int = Field(gt=0)


@router.post("/internal/ledger/club-entries")
def create_club_ledger_entry(body: ClubLedgerEntryIn, db: Session = Depends(get_db)):
    """Idempotent non-order seller credit/debit; bank transfer remains a separate admin action."""
    vendor_ref = f"{body.ref_key}:vendor"
    platform_ref = f"{body.ref_key}:platform"
    existing = db.query(LedgerEntry).filter(LedgerEntry.ref_key.in_((vendor_ref, platform_ref))).all()
    if existing:
        if len(existing) != 2:
            raise HTTPException(409, detail={"code": "club_ledger_pair_incomplete"})
        return {"created": False, "vendor_entry_id": next(e.id for e in existing if e.party == "vendor"),
                "platform_entry_id": next(e.id for e in existing if e.party == "platform")}
    sign = 1 if body.direction == "credit" else -1
    now = datetime.now(timezone.utc)
    vendor = LedgerEntry(ref_key=vendor_ref, order_id=0, channel=body.channel, party="vendor", vendor_id=body.vendor_id,
        kind=body.kind, amount_toman=sign * body.amount_toman, status="payable", payable_at=now,
        note_fa=body.note_fa.strip())
    platform = LedgerEntry(ref_key=platform_ref, order_id=0, channel=body.channel, party="platform", vendor_id=None,
        kind=body.kind, amount_toman=-sign * body.amount_toman, status="paid", payable_at=now,
        note_fa=body.note_fa.strip())
    db.add_all((vendor, platform))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.query(LedgerEntry).filter(LedgerEntry.ref_key.in_((vendor_ref, platform_ref))).all()
        if len(existing) != 2:
            raise HTTPException(409, detail={"code": "club_ledger_conflict"})
        vendor, platform = next(e for e in existing if e.party == "vendor"), next(e for e in existing if e.party == "platform")
        return {"created": False, "vendor_entry_id": vendor.id, "platform_entry_id": platform.id}
    db.refresh(vendor); db.refresh(platform)
    return {"created": True, "vendor_entry_id": vendor.id, "platform_entry_id": platform.id}


@router.post("/internal/ledger/entries/{eid}/wallet-refunded")
def mark_wallet_refund_done(eid: int, body: WalletRefundedIn, db: Session = Depends(get_db)):
    """Make Wallet the sole owner of a customer refund already credited there."""
    row = (db.query(LedgerEntry).filter(LedgerEntry.id == eid, LedgerEntry.party == "customer")
           .with_for_update().first())
    if row is None:
        _err(404, "not_found", "ردیف بازپرداخت پیدا نشد.")
    reference = f"wallet:{body.txn_id}"
    if row.status == "refunded" and row.reference == reference:
        return {"id": row.id, "status": row.status, "reference": row.reference}
    if row.status != "refund_due":
        _err(409, "not_due", "این بازپرداخت در صف کیف پول نیست.")
    row.status, row.reference = "refunded", reference
    db.commit()
    return {"id": row.id, "status": row.status, "reference": row.reference}


@router.post("/internal/ledger/entries/wallet-card-selected")
def mark_wallet_card_selected(body: WalletCardSelectedIn, db: Session = Depends(get_db)):
    """Reopen the original card-refund queue after the customer returns wallet credit to card."""
    row = (db.query(LedgerEntry).filter(
        LedgerEntry.ref_key == body.ref_key, LedgerEntry.party == "customer",
    ).with_for_update().first())
    if row is None:
        _err(404, "not_found", "ردیف بازپرداخت پیدا نشد.")
    if row.return_id:
        _err(409, "via_returns", "بازپرداخت مرجوعی از صفحهٔ مرجوعی‌ها ثبت می‌شود.")
    wallet_reference = f"wallet:{int(body.txn_id)}"
    card_reference = f"wallet-card:{int(body.txn_id)}"
    if row.status == "refund_due" and row.reference == card_reference:
        return {"id": row.id, "status": row.status, "reference": row.reference}
    if row.status != "refunded" or row.reference != wallet_reference:
        _err(409, "wallet_refund_changed", "وضعیت بازپرداخت تغییر کرده است؛ صفحه را تازه‌سازی کنید.")
    row.status, row.reference = "refund_due", card_reference
    db.commit()
    return {"id": row.id, "status": row.status, "reference": row.reference}


@router.post("/internal/refunds/payments/{pid}/wallet-card-selected")
def mark_wallet_payment_card_selected(pid: int, body: WalletPaymentCardSelectedIn,
                                      db: Session = Depends(get_db)):
    payment = (db.query(Payment).filter(
        Payment.id == pid, Payment.purpose.in_(("order", "wallet_topup")),
        Payment.gateway_code != "wallet",
    ).with_for_update().first())
    if payment is None:
        _err(404, "not_found", "پرداخت برای بازپرداخت پیدا نشد.")
    wallet_reference = f"wallet:{int(body.txn_id)}"
    card_reference = f"wallet-card:{int(body.txn_id)}"
    if payment.status == "paid_needs_refund" and payment.note == card_reference:
        return {"id": int(payment.id), "status": payment.status, "reference": payment.note}
    if payment.status != "refunded" or payment.note != wallet_reference:
        _err(409, "wallet_refund_changed", "وضعیت بازپرداخت تغییر کرده است؛ صفحه را تازه‌سازی کنید.")
    payment.status, payment.note = "paid_needs_refund", card_reference
    db.commit()
    return {"id": int(payment.id), "status": payment.status, "reference": payment.note}


def entry_out(e: LedgerEntry) -> dict:
    return {"id": e.id, "channel": e.channel, "order_id": e.order_id, "vendor_order_id": e.vendor_order_id, "return_id": e.return_id, "party": e.party,
            "vendor_id": e.vendor_id, "kind": e.kind, "kind_fa": L.KIND_FA.get(e.kind, e.kind), "amount_toman": int(e.amount_toman),
            "status": e.status, "payable_at": _iso(e.payable_at), "payout_id": e.payout_id, "reference": e.reference,
            "note_fa": e.note_fa, "created_at": _iso(e.created_at)}


def balances(db: Session, vendor_id: int | None = None, channel: Channel | None = None) -> dict[int, dict]:
    q = db.query(LedgerEntry.vendor_id, LedgerEntry.status, func.sum(LedgerEntry.amount_toman)).filter(LedgerEntry.party == "vendor")
    if vendor_id is not None:
        q = q.filter(LedgerEntry.vendor_id == vendor_id)
    if channel:
        q = q.filter(LedgerEntry.channel == channel)
    out: dict[int, dict] = {}
    for vid, st, s in q.group_by(LedgerEntry.vendor_id, LedgerEntry.status).all():
        if st in BUCKETS:
            out.setdefault(int(vid), {b: 0 for b in BUCKETS})[st] = int(s or 0)
    return out


def breakdown(rows: list[LedgerEntry]) -> dict:
    b = {"sales": 0, "commission": 0, "service_fees": 0, "shipping": 0, "refunds": 0, "adjustments": 0}
    for e in rows:
        b[GROUP.get(e.kind, "adjustments")] += int(e.amount_toman)
    return b


# ---------------------------------------------------------------- seller view (vendor service proxies this)
@router.get("/internal/finance/balances")
def internal_vendor_balances(db: Session = Depends(get_db)):
    """Read-only per-vendor buckets for Wallet's operational reconciliation."""
    current = balances(db)
    return {"vendors": [
        {"vendor_id": vendor_id, "balances": values}
        for vendor_id, values in sorted(current.items())
    ]}


@router.get("/internal/vendors/{vendor_id}/finance")
def vendor_finance(vendor_id: int, limit: int = Query(100, ge=1, le=500),
                   channel: Channel | None = None, db: Session = Depends(get_db)):
    b = balances(db, vendor_id, channel).get(vendor_id, {k: 0 for k in BUCKETS})
    entries = db.query(LedgerEntry).filter(LedgerEntry.party == "vendor", LedgerEntry.vendor_id == vendor_id,
                                          LedgerEntry.status != "void")
    if channel:
        entries = entries.filter(LedgerEntry.channel == channel)
    rows = entries.order_by(LedgerEntry.id.desc()).limit(limit).all()
    items = db.query(PayoutItem).filter(PayoutItem.vendor_id == vendor_id, PayoutItem.status != "cancelled").order_by(PayoutItem.id.desc()).limit(30).all()
    allrows = entries.all()
    return {"vendor_id": vendor_id, "balances": b, "totals": breakdown(allrows), "entries": [entry_out(e) for e in rows],
            "payouts": [{"id": i.payout_id, "amount_toman": int(i.amount_toman), "status": i.status, "bank_reference": i.bank_reference,
                         "paid_at": _iso(i.paid_at), "created_at": _iso(i.created_at), "breakdown": json.loads(i.breakdown_json or "{}")} for i in items],
            "rules": {"payable_after_days": settings.payable_after_days, "min_payout_toman": settings.min_payout_toman,
                      "note_fa": f"مبلغ هر سفارش {settings.payable_after_days} روز پس از تحویل (پایان مهلت مرجوعی) قابل تسویه می‌شود. کمیسیون فقط روی مبلغ کالاست؛ کارمزد خدمات مبلغی ثابت به ازای هر سفارش است."}}


# ---------------------------------------------------------------- admin: overview, entries, order allocation
@router.get("/admin/finance/summary")
def admin_summary(channel: Channel | None = None, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    b = balances(db, channel=channel)
    names = {vid: name for vid, name in db.query(PayoutItem.vendor_id, PayoutItem.vendor_name_fa) if name}
    missing_names = [vid for vid in b if vid not in names]
    if missing_names:
        names.update({vid: str(account.get("shop_name_fa") or "") for vid, account in vendor_accounts(missing_names).items()})
    platform = db.query(func.coalesce(func.sum(LedgerEntry.amount_toman), 0)).filter(LedgerEntry.party == "platform")
    refunds = db.query(func.coalesce(func.sum(LedgerEntry.amount_toman), 0), func.count(LedgerEntry.id)).filter(
        LedgerEntry.party == "customer", LedgerEntry.status == "refund_due")
    if channel:
        platform = platform.filter(LedgerEntry.channel == channel)
        refunds = refunds.filter(LedgerEntry.channel == channel)
    plat = int(platform.scalar() or 0)
    due = refunds.one()
    return {"vendors": [{"vendor_id": k, "vendor_name_fa": names.get(k, ""), **v} for k, v in sorted(b.items())],
            "platform_total_toman": plat, "refunds_due_toman": int(due[0] or 0), "refunds_due_count": int(due[1] or 0),
            "rules": {"payable_after_days": settings.payable_after_days, "min_payout_toman": settings.min_payout_toman}}


@router.get("/admin/finance/entries")
def admin_entries(vendor_id: int | None = None, order_id: int | None = None, party: str | None = None, status: str | None = None,
                  channel: Channel | None = None, limit: int = Query(200, ge=1, le=1000), db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    q = db.query(LedgerEntry)
    if vendor_id is not None:
        q = q.filter(LedgerEntry.vendor_id == vendor_id)
    if order_id is not None:
        q = q.filter(LedgerEntry.order_id == order_id)
    if party:
        q = q.filter(LedgerEntry.party == party)
    if status:
        q = q.filter(LedgerEntry.status == status)
    if channel:
        q = q.filter(LedgerEntry.channel == channel)
    return {"entries": [entry_out(e) for e in q.order_by(LedgerEntry.id.desc()).limit(limit).all()]}


@router.get("/admin/finance/orders/{order_id}")
def admin_order_allocation(order_id: int, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    rows = db.query(LedgerEntry).filter(LedgerEntry.order_id == order_id).order_by(LedgerEntry.id).all()
    paid = db.query(Payment.verified_amount_toman, Payment.amount_toman).filter(Payment.order_id == order_id, Payment.status == "paid").first()
    b = L.order_balance(db, order_id)
    amount = int((paid[0] or paid[1]) if paid else 0)
    return {"order_id": order_id, "entries": [entry_out(e) for e in rows], "balance": b, "paid_toman": amount,
            "balanced": bool(rows) and b["total"] == amount}


@router.post("/admin/finance/sync")
def admin_sync(order_id: int | None = None, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    try:
        if order_id:
            o = L.fetch_order(order_id)
            if not o:
                _err(404, "not_paid", "این سفارش پرداخت‌نشده یا پیدا نشد.")
            n = L.sync_order(db, o)
            db.flush()
            ok = L.check_balanced(db, o)
            L.promote(db)
            db.commit()
            return {"orders": 1, "rows": n, "balanced": ok}
        return {"orders": L.poll_once(db)}
    except httpx.HTTPError:
        _err(502, "orders_unavailable", "ارتباط با سرویس سفارش برقرار نشد.")


# ---------------------------------------------------------------- payouts
class PayoutIn(BaseModel):
    note: str = Field("", max_length=255)
    vendor_ids: list[int] | None = None


class PaidIn(BaseModel):
    bank_reference: str = Field(..., min_length=3, max_length=128)


def payout_out(db: Session, p: Payout, with_items: bool = True) -> dict:
    d = {"id": p.id, "status": p.status, "total_toman": int(p.total_toman), "items_count": p.items_count, "created_by": p.created_by,
         "note": p.note, "exported_at": _iso(p.exported_at), "created_at": _iso(p.created_at)}
    if with_items:
        d["items"] = [{"id": i.id, "vendor_id": i.vendor_id, "vendor_name_fa": i.vendor_name_fa, "amount_toman": int(i.amount_toman),
                       "status": i.status, "bank_reference": i.bank_reference, "paid_at": _iso(i.paid_at),
                       "breakdown": json.loads(i.breakdown_json or "{}")} for i in db.query(PayoutItem).filter(PayoutItem.payout_id == p.id).order_by(PayoutItem.id)]
    return d


def vendor_accounts(ids: list[int]) -> dict[int, dict]:
    """IBAN + holder + shop name from the vendor stack (decrypted there; never stored here)."""
    if not settings.vendor_service_url or not ids:
        return {}
    try:
        with httpx.Client(timeout=10.0, headers=internal_headers()) as client:
            r = client.get(f"{settings.vendor_service_url.rstrip('/')}/internal/payout-accounts", params={"catalog_vendor_ids": ",".join(map(str, ids))})
        if r.status_code != 200:
            return {}
        return {int(k): v for k, v in (r.json().get("accounts") or {}).items()}
    except httpx.HTTPError:
        return {}


@router.get("/admin/payouts")
def admin_payouts(db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    rows = db.query(Payout).order_by(Payout.id.desc()).limit(50).all()
    return {"payouts": [payout_out(db, p, with_items=False) for p in rows]}


@router.get("/admin/payouts/{pid}")
def admin_payout(pid: int, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    p = db.get(Payout, pid) or _err(404, "not_found", "دستهٔ واریز پیدا نشد.")
    return payout_out(db, p)


@router.post("/admin/payouts")
def admin_create_payout(body: PayoutIn, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    """Every seller with a payable balance > 0 and ≥ MIN_PAYOUT_TOMAN; their payable rows move into the batch."""
    q = db.query(LedgerEntry).filter(LedgerEntry.party == "vendor", LedgerEntry.status == "payable").with_for_update()
    if body.vendor_ids:
        q = q.filter(LedgerEntry.vendor_id.in_(body.vendor_ids))
    by_v: dict[int, list[LedgerEntry]] = {}
    for e in q.all():
        by_v.setdefault(int(e.vendor_id), []).append(e)
    def _ok(rows):
        amt = sum(int(e.amount_toman) for e in rows)
        return amt > 0 and amt >= int(settings.min_payout_toman)
    chosen = {v: rows for v, rows in by_v.items() if _ok(rows)}
    if not chosen:
        _err(409, "nothing_payable", "فروشنده‌ای با موجودی قابل تسویه نیست.")
    accts = vendor_accounts(list(chosen))
    p = Payout(created_by=_who(admin), note=body.note.strip())
    db.add(p)
    db.flush()
    total = 0
    for vid, rows in sorted(chosen.items()):
        amt = sum(int(e.amount_toman) for e in rows)
        db.add(PayoutItem(payout_id=p.id, vendor_id=vid, vendor_name_fa=str((accts.get(vid) or {}).get("shop_name_fa") or "")[:255],
                          amount_toman=amt, breakdown_json=json.dumps(breakdown(rows), ensure_ascii=False)))
        for e in rows:
            e.status, e.payout_id = "in_payout", p.id
        total += amt
    p.total_toman, p.items_count = total, len(chosen)
    db.commit()
    return payout_out(db, p)


def _csv_cell(v) -> str:
    s = str(v if v is not None else "")
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


@router.get("/admin/payouts/{pid}/csv")
def admin_payout_csv(pid: int, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    p = db.get(Payout, pid) or _err(404, "not_found", "دستهٔ واریز پیدا نشد.")
    items = db.query(PayoutItem).filter(PayoutItem.payout_id == pid, PayoutItem.status != "cancelled").order_by(PayoutItem.id).all()
    accts = vendor_accounts([i.vendor_id for i in items])
    channels: dict[int, set[str]] = {}
    for vendor_id, channel in db.query(LedgerEntry.vendor_id, LedgerEntry.channel).filter(
        LedgerEntry.payout_id == pid, LedgerEntry.party == "vendor",
    ).distinct():
        channels.setdefault(vendor_id, set()).add(channel)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["ردیف", "شناسه فروشنده", "فروشگاه", "صاحب حساب", "شبا", "مبلغ (تومان)", "مبلغ (ریال)", "فروش کالا", "کمیسیون",
                "کارمزد ثابت خدمات", "هزینهٔ ارسال", "مرجوعی", "اصلاحیه", "شمارهٔ پیگیری بانک", "کانال فروش"])
    for n, i in enumerate(items, 1):
        a, b = accts.get(i.vendor_id) or {}, json.loads(i.breakdown_json or "{}")
        w.writerow([n, i.vendor_id, _csv_cell(i.vendor_name_fa or a.get("shop_name_fa", "")), _csv_cell(a.get("holder_name", "")), _csv_cell(a.get("iban", "")),
                    int(i.amount_toman), int(i.amount_toman) * 10, b.get("sales", 0), b.get("commission", 0), b.get("service_fees", 0),
                    b.get("shipping", 0), b.get("refunds", 0), b.get("adjustments", 0), _csv_cell(i.bank_reference),
                    "+".join(sorted(channels.get(i.vendor_id) or {"retail"}))])
    p.exported_at = datetime.now(timezone.utc)
    db.commit()
    return Response("\ufeff" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="payout-{pid}.csv"', "Cache-Control": "no-store"})


@router.post("/admin/payouts/{pid}/items/{item_id}/paid")
def admin_item_paid(pid: int, item_id: int, body: PaidIn, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    i = db.query(PayoutItem).filter(PayoutItem.id == item_id, PayoutItem.payout_id == pid).with_for_update().first() or _err(404, "not_found", "ردیف واریز پیدا نشد.")
    if i.status != "pending":
        _err(409, "not_pending", "این ردیف قبلاً ثبت یا لغو شده است.")
    now = datetime.now(timezone.utc)
    i.status, i.bank_reference, i.paid_at = "paid", body.bank_reference.strip(), now
    for e in db.query(LedgerEntry).filter(LedgerEntry.payout_id == pid, LedgerEntry.vendor_id == i.vendor_id, LedgerEntry.status == "in_payout"):
        e.status, e.reference = "paid", i.bank_reference
    db.flush()
    p = db.get(Payout, pid)
    if not db.query(PayoutItem.id).filter(PayoutItem.payout_id == pid, PayoutItem.status == "pending").first():
        p.status = "paid"
    db.commit()
    return payout_out(db, p)


@router.post("/admin/payouts/{pid}/cancel")
def admin_payout_cancel(pid: int, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    p = db.get(Payout, pid) or _err(404, "not_found", "دستهٔ واریز پیدا نشد.")
    if p.status != "draft":
        _err(409, "not_draft", "فقط دستهٔ پرداخت‌نشده لغو می‌شود.")
    pending = db.query(PayoutItem).filter(PayoutItem.payout_id == pid, PayoutItem.status == "pending").all()
    for i in pending:
        i.status = "cancelled"
        for e in db.query(LedgerEntry).filter(LedgerEntry.payout_id == pid, LedgerEntry.vendor_id == i.vendor_id, LedgerEntry.status == "in_payout"):
            e.status, e.payout_id = "payable", None
    paid_any = db.query(PayoutItem.id).filter(PayoutItem.payout_id == pid, PayoutItem.status == "paid").first()
    p.status = "paid" if paid_any else "cancelled"
    db.commit()
    return payout_out(db, p)


# ---------------------------------------------------------------- customer refunds (cancel after payment / late or duplicate payments)
class RefundDoneIn(BaseModel):
    reference: str = Field(..., min_length=3, max_length=128)


def _customer_id(payload: dict) -> int:
    try:
        return int(payload.get("sub"))
    except (TypeError, ValueError):
        raise HTTPException(401, "Invalid customer identity")


def _wallet_txn_id(note: str | None) -> int | None:
    value = str(note or "")
    if not value.startswith("wallet:"):
        return None
    try:
        return int(value.split(":", 1)[1])
    except ValueError:
        return None


@router.get("/me/refunds")
def customer_refunds(db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload)):
    customer_id = _customer_id(payload)
    order_ids = [int(value) for (value,) in db.query(Payment.order_id).filter(
        Payment.user_id == customer_id, Payment.purpose == "order", Payment.order_id > 0,
    ).distinct().all()]
    card_order_ids = set()
    if order_ids:
        card_order_ids = {int(value) for (value,) in db.query(Payment.order_id).filter(
            Payment.user_id == customer_id, Payment.purpose == "order",
            Payment.order_id.in_(order_ids), Payment.gateway_code != "wallet",
            Payment.status.in_(("paid", "paid_needs_refund", "refunded")),
        ).distinct().all()}
    entries = []
    if order_ids:
        rows = (db.query(LedgerEntry).filter(
            LedgerEntry.order_id.in_(order_ids), LedgerEntry.party == "customer",
            LedgerEntry.return_id.is_(None),
            ((LedgerEntry.status == "refunded") & LedgerEntry.reference.like("wallet:%")) |
            ((LedgerEntry.status == "refund_due") & LedgerEntry.reference.like("wallet-card:%")),
        ).order_by(LedgerEntry.id.desc()).limit(100).all())
        for row in rows:
            card_pending = row.reference.startswith("wallet-card:")
            raw_txn_id = row.reference.split(":", 1)[1] if ":" in row.reference else ""
            try:
                txn_id = int(raw_txn_id)
            except ValueError:
                continue
            entries.append({
                "entry_id": int(row.id),
                "order_id": int(row.order_id),
                "transaction_id": txn_id,
                "amount_toman": abs(int(row.amount_toman or 0)),
                "destination": "card_pending" if card_pending else "wallet",
                "can_return_to_card": int(row.order_id) in card_order_ids,
                "status": row.status,
                "created_at": _iso(row.updated_at or row.created_at),
            })

    payments = (db.query(Payment).filter(
        Payment.user_id == customer_id,
        Payment.purpose.in_(("order", "wallet_topup")),
        Payment.gateway_code != "wallet",
        or_(
            Payment.status == "paid_needs_refund",
            ((Payment.status == "refunded") & Payment.note.like("wallet:%")),
        ),
    ).order_by(Payment.id.desc()).limit(100).all())
    return {
        "ledger": entries,
        "payments": [{
            "id": int(row.id),
            "order_id": int(row.order_id),
            "purpose": row.purpose,
            "amount_toman": int(row.verified_amount_toman or row.amount_toman),
            "status": row.status,
            "destination": "wallet" if row.status == "refunded" and (row.note or "").startswith("wallet:") else "card_pending",
            "transaction_id": _wallet_txn_id(row.note),
            "created_at": _iso(row.created_at),
        } for row in payments],
    }


@router.post("/me/refunds/payments/{pid}/wallet")
def customer_refund_payment_to_wallet(pid: int, db: Session = Depends(get_db),
                                       payload: dict = Depends(get_auth_payload)):
    customer_id = _customer_id(payload)
    payment = (db.query(Payment).filter(
        Payment.id == pid, Payment.user_id == customer_id,
        Payment.purpose.in_(("order", "wallet_topup")), Payment.gateway_code != "wallet",
    ).with_for_update().first())
    if payment is None:
        _err(404, "not_found", "پرداخت برای حساب شما پیدا نشد.")
    if payment.status == "refunded" and (payment.note or "").startswith("wallet:"):
        try:
            txn_id = int(payment.note.split(":", 1)[1])
        except ValueError:
            _err(409, "wallet_refund_invalid", "اطلاعات بازپرداخت کیف پول معتبر نیست.")
        return {"id": int(payment.id), "status": payment.status, "transaction_id": txn_id,
                "amount_toman": int(payment.verified_amount_toman or payment.amount_toman)}
    if payment.status != "paid_needs_refund":
        _err(409, "not_due", "این پرداخت در انتظار بازپرداخت نیست.")
    enabled_for_payment = (
        payment.purpose == "order" and settings.feature_wallet_pay_orders
    ) or (
        payment.purpose == "wallet_topup" and settings.feature_wallet_customer_topup
    )
    if not settings.feature_wallet or not enabled_for_payment:
        _err(503, "wallet_refund_unavailable", "بازپرداخت به کیف پول فعلاً فعال نیست.")
    amount = int(payment.verified_amount_toman or payment.amount_toman or 0)
    if amount <= 0:
        _err(409, "invalid_refund_amount", "مبلغ بازپرداخت معتبر نیست.")
    base = (settings.wallet_service_url or "").strip().rstrip("/")
    if not base or not internal_headers():
        _err(503, "wallet_unavailable", "بازپرداخت کیف پول فعلاً در دسترس نیست.")
    try:
        with httpx.Client(timeout=20, headers=internal_headers()) as client:
            response = client.post(
                f"{base}/internal/holders/customer/{customer_id}/payment-refunds/{int(payment.id)}",
                json={"amount_toman": amount},
            )
    except Exception:
        _err(503, "wallet_unavailable", "بازپرداخت کیف پول فعلاً در دسترس نیست؛ دوباره تلاش کنید.")
    if response.status_code != 200:
        try:
            detail = response.json().get("detail")
        except Exception:
            detail = None
        if 400 <= response.status_code < 500 and detail:
            raise HTTPException(response.status_code, detail=detail)
        _err(503, "wallet_unavailable", "بازپرداخت کیف پول فعلاً در دسترس نیست؛ دوباره تلاش کنید.")
    txn_id = int(response.json().get("transaction_id") or 0)
    if txn_id <= 0:
        _err(503, "wallet_unavailable", "شناسهٔ بازپرداخت کیف پول دریافت نشد؛ دوباره تلاش کنید.")
    payment.status, payment.note = "refunded", f"wallet:{txn_id}"
    db.commit()
    return {"id": int(payment.id), "status": payment.status, "transaction_id": txn_id,
            "amount_toman": amount}


@router.get("/admin/refunds")
def admin_refunds(db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    due = db.query(LedgerEntry).filter(LedgerEntry.party == "customer").order_by(LedgerEntry.status.desc(), LedgerEntry.id.desc()).limit(200).all()
    pays = db.query(Payment).filter(Payment.status.in_(("paid_needs_refund", "refunded"))).order_by(Payment.id.desc()).limit(100).all()
    return {"ledger": [entry_out(e) for e in due],
            "payments": [{"id": p.id, "order_id": p.order_id, "amount_toman": int(p.verified_amount_toman or p.amount_toman), "status": p.status,
                          "note": p.note, "created_at": _iso(p.created_at)} for p in pays]}


@router.post("/admin/refunds/entries/{eid}/done")
def admin_refund_entry_done(eid: int, body: RefundDoneIn, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    e = db.query(LedgerEntry).filter(LedgerEntry.id == eid, LedgerEntry.party == "customer").with_for_update().first() or _err(404, "not_found", "ردیف پیدا نشد.")
    if e.return_id:
        _err(409, "via_returns", "بازپرداخت مرجوعی از صفحهٔ مرجوعی‌ها ثبت می‌شود.")
    if (e.reference or "").startswith("wallet:"):
        _err(409, "wallet_refunded", "این مبلغ به کیف پول برگشته است و بازپرداخت کارت دوباره مجاز نیست.")
    if e.status != "refund_due":
        _err(409, "not_due", "این بازپرداخت قبلاً ثبت شده است.")
    e.status, e.reference = "refunded", body.reference.strip()
    db.commit()
    return entry_out(e)


def _finalize_wallet_card_refund(payment: Payment) -> None:
    try:
        txn_id = int((payment.note or "").split(":", 1)[1])
    except (IndexError, ValueError):
        _err(409, "wallet_card_refund_invalid", "اطلاعات درخواست بازپرداخت کارت معتبر نیست.")
    base = (settings.wallet_service_url or "").strip().rstrip("/")
    if not base or not internal_headers():
        _err(503, "wallet_unavailable", "تسویهٔ بازپرداخت کارت کیف پول فعلاً در دسترس نیست.")
    try:
        with httpx.Client(timeout=20, headers=internal_headers()) as client:
            response = client.post(
                f"{base}/internal/holders/customer/{int(payment.user_id)}/payment-refunds/{int(payment.id)}/card-paid",
                json={"txn_id": txn_id},
            )
    except Exception:
        _err(503, "wallet_unavailable", "تسویهٔ بازپرداخت کارت کیف پول فعلاً در دسترس نیست؛ دوباره تلاش کنید.")
    if response.status_code != 200:
        try:
            detail = response.json().get("detail")
        except Exception:
            detail = None
        if 400 <= response.status_code < 500 and detail:
            raise HTTPException(response.status_code, detail=detail)
        _err(503, "wallet_unavailable", "تسویهٔ بازپرداخت کارت کیف پول فعلاً در دسترس نیست؛ دوباره تلاش کنید.")


@router.post("/admin/refunds/payments/{pid}/done")
def admin_refund_payment_done(pid: int, body: RefundDoneIn, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    p = db.query(Payment).filter(Payment.id == pid).with_for_update().first() or _err(404, "not_found", "پرداخت پیدا نشد.")
    if (p.note or "").startswith("wallet:"):
        _err(409, "wallet_refunded", "این مبلغ به کیف پول برگشته است و بازپرداخت کارت دوباره مجاز نیست.")
    if p.status == "paid_needs_refund" and (p.note or "").startswith("wallet-card:"):
        _finalize_wallet_card_refund(p)
    if p.status != "paid_needs_refund":
        _err(409, "not_due", "این پرداخت در انتظار بازپرداخت نیست.")
    p.status, p.note = "refunded", f"بازپرداخت شد · {body.reference.strip()}"[:255]
    db.commit()
    return {"id": p.id, "status": p.status}
