"""Phase 3b: seller ledger built from the orders settlement feed (docs/architecture.md §15).

Money model per paid order (all amounts are allocations of what the customer paid):
- seller sub-order: vendor +items −commission −service_fee (+shipping when the seller delivers);
  platform +commission +service_fee (+shipping when the platform delivers).
- platform's own sub-order: platform +items +shipping.
- order level: platform +(total − Σ sub-order items − Σ sub-order shipping) = VAT − discount + store
  shipping (discounts are borne by the platform; commission is on the pre-discount item price).
- sub-order cancelled/rejected after payment: no seller rows; customer refund = its items + shipping
  + its share of the order-level amount (by items); platform's order-level row drops that share.
- approved return with a refund R (returned items value V, commission on them C):
  customer +R; at fault seller or customer → vendor −min(R, V) +C, platform −C; any part of R above V
  is charged to ``cost_bearer`` (vendor or platform); at fault platform → platform −R.
Invariant: Σ vendor + Σ platform + Σ customer = total paid.

Rows are keyed (``ref_key``) so a rebuild is idempotent. Paid seller rows never change: a later
difference becomes an ``adjustment`` row. Seller rows are pending until delivery + PAYABLE_AFTER_DAYS
with no open return on that sub-order, then payable.
"""
from __future__ import annotations

import json
import logging
import threading
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import func, text
from sqlalchemy.orm import Session

from app.config import settings
from app.internal_auth import internal_headers
from app.models import KeyValue, LedgerEntry

log = logging.getLogger("payments.ledger")
LOCK_KEY = 730302
CLOSED_VO = ("cancelled", "rejected")
OPEN_RETURN = ("requested", "approved", "return_in_transit", "received", "refund_pending", "escalated")
REFUND_RETURN = ("refund_pending", "refunded")
VENDOR_LIVE = ("pending", "payable", "void")   # statuses a rebuild may still change
KIND_FA = {
    "sale": "فروش کالا", "commission": "کمیسیون", "service_fee": "کارمزد ثابت خدمات", "shipping": "هزینهٔ ارسال",
    "refund_debit": "کسر بابت مرجوعی", "commission_reversal": "برگشت کمیسیون مرجوعی", "refund_cost": "هزینهٔ اضافهٔ مرجوعی",
    "adjustment": "اصلاحیه", "own_sale": "فروش فروشگاه", "order_adjust": "تخفیف/مالیات/ارسال سفارش", "refund": "بازپرداخت به مشتری",
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _dt(s: str | None) -> datetime | None:
    if not s:
        return None
    d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def line_commission(unit: int, qty: int, bp: int) -> int:
    return (int(unit) * int(qty) * int(bp) + 5000) // 10000


def desired(o: dict) -> dict[str, dict]:
    """ref_key → {party, vendor_id, vendor_order_id, return_id, kind, amount, payable_at}."""
    out: dict[str, dict] = {}
    oid = o["order_id"]

    def add(key, party, kind, amount, vo=None, ret=None, vendor_id=None, payable_at=None):
        if not amount:
            return
        out[f"o{oid}:{key}"] = {"party": party, "kind": kind, "amount": int(amount), "vendor_order_id": vo, "return_id": ret,
                                "vendor_id": vendor_id, "payable_at": payable_at}

    vos = o.get("vendor_orders") or []
    rets = o.get("returns") or []
    items_all = sum(int(v["items_toman"]) for v in vos) or 0
    extra = int(o["total_toman"]) - sum(int(v["items_toman"]) + int(v["shipping_toman"]) for v in vos)
    open_ret = {int(r["vendor_order_id"]) for r in rets if r.get("status") in OPEN_RETURN}
    extra_refunded = 0
    live = [v for v in vos if v["status"] not in CLOSED_VO]
    for v in vos:
        vid, void = int(v["vendor_id"]), int(v["id"])
        items, ship = int(v["items_toman"]), int(v["shipping_toman"])
        if v["status"] in CLOSED_VO:
            share = (extra * items) // items_all if items_all else 0
            extra_refunded += share
            add(f"vo{void}:cancel_refund", "customer", "refund", items + ship + share, vo=void, vendor_id=vid)
            continue
        if v.get("own"):
            add(f"vo{void}:own_sale", "platform", "own_sale", items, vo=void)
            add(f"vo{void}:own_ship", "platform", "shipping", ship, vo=void)
            continue
        d = _dt(v.get("delivered_at"))
        pay_at = d + timedelta(days=int(settings.payable_after_days)) if d and void not in open_ret else None
        c, f = int(v["commission_toman"]), int(v["service_fee_toman"])
        add(f"vo{void}:sale", "vendor", "sale", items, vo=void, vendor_id=vid, payable_at=pay_at)
        add(f"vo{void}:commission", "vendor", "commission", -c, vo=void, vendor_id=vid, payable_at=pay_at)
        add(f"vo{void}:p_commission", "platform", "commission", c, vo=void, vendor_id=vid)
        add(f"vo{void}:service_fee", "vendor", "service_fee", -f, vo=void, vendor_id=vid, payable_at=pay_at)
        add(f"vo{void}:p_service_fee", "platform", "service_fee", f, vo=void, vendor_id=vid)
        if v.get("vendor_delivers"):
            add(f"vo{void}:shipping", "vendor", "shipping", ship, vo=void, vendor_id=vid, payable_at=pay_at)
        else:
            add(f"vo{void}:p_shipping", "platform", "shipping", ship, vo=void, vendor_id=vid)
    add("order_adjust", "platform", "order_adjust", extra - extra_refunded)
    by_vo = {int(v["id"]): v for v in vos}
    for r in rets:
        if r.get("resolution") == "replace" or r.get("status") not in REFUND_RETURN:
            continue
        R = int(r.get("refund_toman") or 0)
        if R <= 0:
            continue
        rid, void = int(r["id"]), int(r["vendor_order_id"])
        v = by_vo.get(void) or {}
        vid = int(v.get("vendor_id") or r.get("vendor_id") or 0)
        add(f"r{rid}:refund", "customer", "refund", R, vo=void, ret=rid, vendor_id=vid)
        if v.get("own") or r.get("at_fault") == "platform":
            add(f"r{rid}:p_refund", "platform", "refund_cost", -R, vo=void, ret=rid, vendor_id=vid)
            continue
        V = sum(int(i["unit_price_toman"]) * int(i["qty"]) for i in r.get("items") or [])
        C = sum(line_commission(i["unit_price_toman"], i["qty"], i.get("commission_rate_bp") or 0) for i in r.get("items") or [])
        d = _dt(v.get("delivered_at"))
        pay_at = d + timedelta(days=int(settings.payable_after_days)) if d and void not in open_ret else None
        add(f"r{rid}:debit", "vendor", "refund_debit", -min(R, V), vo=void, ret=rid, vendor_id=vid, payable_at=pay_at)
        add(f"r{rid}:c_back", "vendor", "commission_reversal", C, vo=void, ret=rid, vendor_id=vid, payable_at=pay_at)
        add(f"r{rid}:p_c_back", "platform", "commission_reversal", -C, vo=void, ret=rid, vendor_id=vid)
        over = R - V
        if over > 0:
            if r.get("cost_bearer") == "vendor":
                add(f"r{rid}:over", "vendor", "refund_cost", -over, vo=void, ret=rid, vendor_id=vid, payable_at=pay_at)
            else:
                add(f"r{rid}:p_over", "platform", "refund_cost", -over, vo=void, ret=rid, vendor_id=vid)
    return out


def _aware(d: datetime | None) -> datetime | None:
    return d.replace(tzinfo=timezone.utc) if d is not None and d.tzinfo is None else d


def _status_for(row: dict, now: datetime) -> str:
    if row["party"] == "vendor":
        return "payable" if row["payable_at"] and row["payable_at"] <= now else "pending"
    if row["party"] == "customer":
        return "refund_due"
    return "booked"


def sync_order(db: Session, o: dict, now: datetime | None = None) -> int:
    """Bring the ledger of one order in line with the feed. Returns rows written."""
    now = now or _now()
    want = desired(o)
    channel = "wholesale" if o.get("channel") == "wholesale" else "retail"
    refunded = {f"o{o['order_id']}:r{r['id']}:refund": r.get("refund_reference") or "" for r in o.get("returns") or [] if r.get("refund_status") == "refunded"}
    have = {e.ref_key: e for e in db.query(LedgerEntry).filter(LedgerEntry.order_id == o["order_id"])}
    n = 0
    for key, row in want.items():
        e = have.get(key)
        if e is None:
            e = LedgerEntry(ref_key=key, order_id=o["order_id"], channel=channel, vendor_order_id=row["vendor_order_id"], return_id=row["return_id"],
                            party=row["party"], vendor_id=row["vendor_id"], kind=row["kind"], amount_toman=row["amount"],
                            status=_status_for(row, now), payable_at=row["payable_at"], note_fa=KIND_FA.get(row["kind"], ""))
            if key in refunded:
                e.status, e.reference = "refunded", refunded[key][:128]
            db.add(e)
            n += 1
            continue
        if e.party == "vendor" and e.status not in VENDOR_LIVE:
            diff = row["amount"] - _settled_amount(db, e)
            if diff:
                _adjust(db, e, diff, now)
                n += 1
            continue
        if e.amount_toman != row["amount"] or _aware(e.payable_at) != row["payable_at"]:
            e.amount_toman, e.payable_at = row["amount"], row["payable_at"]
            n += 1
        if e.party == "vendor":
            st = _status_for(row, now)
            if e.status != st:
                e.status = st
                n += 1
        elif e.party == "customer" and key in refunded and e.status != "refunded":
            e.status, e.reference = "refunded", refunded[key][:128]
            n += 1
    for key, e in have.items():
        if key in want or ":adj" in key:
            continue
        if e.party == "vendor" and e.status not in VENDOR_LIVE:
            diff = -_settled_amount(db, e)
            if diff:
                _adjust(db, e, diff, now)
                n += 1
        elif e.amount_toman != 0 or e.status != "void":
            e.amount_toman, e.status = 0, "void"
            n += 1
    return n


def _settled_amount(db: Session, e: LedgerEntry) -> int:
    adj = db.query(func.coalesce(func.sum(LedgerEntry.amount_toman), 0)).filter(LedgerEntry.ref_key.like(f"{e.ref_key}:adj%")).scalar()
    return int(e.amount_toman) + int(adj or 0)


def _adjust(db: Session, e: LedgerEntry, diff: int, now: datetime) -> None:
    k = db.query(func.count(LedgerEntry.id)).filter(LedgerEntry.ref_key.like(f"{e.ref_key}:adj%")).scalar() or 0
    db.add(LedgerEntry(ref_key=f"{e.ref_key}:adj{k + 1}", order_id=e.order_id, channel=e.channel, vendor_order_id=e.vendor_order_id, return_id=e.return_id,
                       party=e.party, vendor_id=e.vendor_id, kind="adjustment", amount_toman=diff,
                       status="payable", payable_at=now, note_fa=f"اصلاحیهٔ {KIND_FA.get(e.kind, e.kind)} پس از تسویه"))


def promote(db: Session, now: datetime | None = None) -> int:
    """pending → payable once the payable date passed (time-based; no feed change needed)."""
    now = now or _now()
    rows = db.query(LedgerEntry).filter(LedgerEntry.party == "vendor", LedgerEntry.status == "pending",
                                        LedgerEntry.payable_at.isnot(None), LedgerEntry.payable_at <= now).all()
    for e in rows:
        e.status = "payable"
    return len(rows)


def order_balance(db: Session, order_id: int) -> dict:
    rows = db.query(LedgerEntry.party, func.sum(LedgerEntry.amount_toman)).filter(LedgerEntry.order_id == order_id).group_by(LedgerEntry.party).all()
    d = {p: int(s or 0) for p, s in rows}
    return {"vendor": d.get("vendor", 0), "platform": d.get("platform", 0), "customer": d.get("customer", 0),
            "total": sum(d.values())}


# ---------------------------------------------------------------- feed polling (one runner)
def _cursor(db: Session) -> str | None:
    kv = db.get(KeyValue, "settlement_cursor")
    return kv.value if kv and kv.value else None


def _set_cursor(db: Session, v: str | None) -> None:
    kv = db.get(KeyValue, "settlement_cursor") or KeyValue(key="settlement_cursor")
    kv.value = v or ""
    db.merge(kv)


def fetch_feed(after: str | None) -> dict:
    with httpx.Client(timeout=20.0, headers=internal_headers()) as client:
        r = client.get(f"{settings.orders_service_url}/internal/settlement-feed", params={"after": after} if after else {})
    r.raise_for_status()
    return r.json()


def fetch_order(order_id: int) -> dict | None:
    with httpx.Client(timeout=20.0, headers=internal_headers()) as client:
        r = client.get(f"{settings.orders_service_url}/internal/settlement-feed/{order_id}")
    if r.status_code == 404:
        return None
    r.raise_for_status()
    return r.json()


def check_balanced(db: Session, o: dict) -> bool:
    b = order_balance(db, o["order_id"])
    if b["total"] == int(o["total_toman"]):
        return True
    log.error("ledger unbalanced for order %s: %s vs paid %s", o["order_id"], b, o["total_toman"])
    try:
        with httpx.Client(timeout=5.0) as client:
            client.post(f"{settings.orders_service_url}/internal/admin-alert", headers=internal_headers(),
                        json={"kind": "ledger_unbalanced", "title": "ناترازی دفتر حساب",
                              "body": f"جمع تخصیص سفارش #{o['order_id']} ({b['total']}) با مبلغ پرداخت ({o['total_toman']}) برابر نیست.",
                              "entity_type": "order", "entity_id": str(o["order_id"]), "dedupe_minutes": 1440})
    except Exception:
        pass
    return False


def poll_once(db: Session) -> int:
    n = 0
    for _ in range(20):
        data = fetch_feed(_cursor(db))
        for o in data.get("orders") or []:
            sync_order(db, o)
            db.flush()
            check_balanced(db, o)
            n += 1
        _set_cursor(db, data.get("next"))
        db.commit()
        if not data.get("more"):
            break
    promote(db)
    db.commit()
    return n


_stop = threading.Event()


def _tick() -> None:
    from app.db import SessionLocal, engine
    try:
        with engine.connect() as lock_conn:
            pg = engine.dialect.name == "postgresql"
            if pg and not lock_conn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": LOCK_KEY}).scalar():
                return
            db = SessionLocal()
            try:
                poll_once(db)
            finally:
                db.close()
                if pg:
                    lock_conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": LOCK_KEY})
    except Exception:
        log.exception("ledger tick failed")


def loop() -> None:
    if _stop.wait(20):
        return
    while True:
        _tick()
        if _stop.wait(max(10, int(settings.ledger_poll_sec))):
            return


def start() -> None:
    if settings.ledger_auto:
        threading.Thread(target=loop, name="payments-ledger", daemon=True).start()


def stop() -> None:
    _stop.set()
