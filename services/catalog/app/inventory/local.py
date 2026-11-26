"""Local-database inventory backend. Product.stock is on-hand; reserved is held for paid unpaid-acceptance orders."""
from __future__ import annotations

import json
from typing import Sequence

from fastapi import HTTPException
from sqlalchemy import update as sql_update
from sqlalchemy.orm import Session

from app.models import Offer, Product, InventoryLedger, InventoryOrderState, InventoryQuoteState

REASON_RESERVE = "reserve"
REASON_COMMIT = "commit"
REASON_RELEASE = "release"
REASON_RESTOCK = "restock"
REASON_MANUAL = "manual_adjust"
REASON_IMPORT = "import"
REASON_INITIAL = "initial"
REASON_LEGACY = "legacy_adopt"
REASON_QUOTE_HOLD = "quote_hold"
REASON_QUOTE_ADJUST = "quote_adjust"
REASON_QUOTE_RELEASE = "quote_release"
REASON_QUOTE_TRANSFER = "quote_transfer"

MANUAL_REASONS = {REASON_MANUAL, REASON_IMPORT, REASON_INITIAL}


def _items_norm(items: Sequence[dict]) -> list[dict]:
    """Merge duplicate lines. A line is keyed by (product_id, offer_id); offer_id is optional
    (Phase 1: lines sold by a non-platform vendor reserve on that vendor's offer)."""
    out: list[dict] = []
    for raw in items or []:
        pid = int(raw["product_id"])
        qty = int(raw.get("qty") or 0)
        oid = raw.get("offer_id")
        oid = int(oid) if oid not in (None, "", 0) else None
        if qty <= 0:
            raise HTTPException(400, "تعداد رزرو باید بزرگ‌تر از صفر باشد")
        hit = next((it for it in out if it["product_id"] == pid and it.get("offer_id") == oid), None)
        if hit:
            hit["qty"] += qty
        else:
            row = {"product_id": pid, "qty": qty}
            if oid:
                row["offer_id"] = oid
            out.append(row)
    return out


def _split(db: Session, items: list[dict]) -> tuple[list[dict], list[dict]]:
    """(product-level lines, offer-level lines). Mirroring (platform) offers stay on the product."""
    oids = sorted({int(i["offer_id"]) for i in items if i.get("offer_id")})
    offers = {o.id: o for o in db.query(Offer).filter(Offer.id.in_(oids)).all()} if oids else {}
    prod, off = [], []
    for it in items:
        o = offers.get(int(it.get("offer_id") or 0))
        if o is not None and not o.mirrors_product and o.product_id == it["product_id"]:
            off.append(it)
        else:
            prod.append(it)
    return prod, off


def _lock_offers(db: Session, ids: list[int]) -> dict[int, Offer]:
    ids = sorted(set(ids))
    found = db.query(Offer).filter(Offer.id.in_(ids)).with_for_update().all()
    by_id = {o.id: o for o in found}
    missing = [i for i in ids if i not in by_id]
    if missing:
        raise HTTPException(400, f"پیشنهاد فروشنده موجود نیست: {missing}")
    return by_id


def _get_state(db: Session, order_id: int) -> InventoryOrderState | None:
    return db.query(InventoryOrderState).filter(InventoryOrderState.order_id == int(order_id)).first()


def _set_state(db: Session, order_id: int, state: str, items: list[dict] | None = None) -> InventoryOrderState:
    row = _get_state(db, order_id)
    if not row:
        row = InventoryOrderState(order_id=int(order_id), state=state, items_json="[]")
        db.add(row)
        db.flush()
    row.state = state
    if items is not None:
        row.items_json = json.dumps(items, ensure_ascii=False)
    return row


def _state_items(row: InventoryOrderState | None) -> list[dict]:
    if not row or not row.items_json:
        return []
    try:
        data = json.loads(row.items_json)
    except json.JSONDecodeError:
        return []
    return data if isinstance(data, list) else []


def _lock_products(db: Session, ids: list[int]) -> dict[int, Product]:
    # Consistent lock order to avoid deadlocks.
    ids = sorted(set(ids))
    found = (
        db.query(Product)
        .filter(Product.id.in_(ids))
        .with_for_update()
        .all()
    )
    by_id = {p.id: p for p in found}
    missing = [i for i in ids if i not in by_id]
    if missing:
        raise HTTPException(400, f"محصول موجود نیست: {missing}")
    return by_id


def _avail(p: Product) -> int:
    return int(p.stock or 0) - int(p.reserved or 0)


def _ledger(db: Session, product_id: int, d_on: int, d_res: int, reason: str, order_id: int | None, actor_user_id: int | None, note: str, quote_id: int | None = None) -> None:
    db.add(InventoryLedger(
        product_id=product_id,
        delta_on_hand=int(d_on),
        delta_reserved=int(d_res),
        reason=reason,
        order_id=order_id,
        quote_id=quote_id,
        actor_user_id=actor_user_id,
        note=note or "",
    ))


class LocalDbInventory:
    def reserve(self, db: Session, order_id: int, items: Sequence[dict]) -> dict:
        items = _items_norm(items)
        row = _get_state(db, order_id)
        if row and row.state in ("reserved", "committed"):
            return {"ok": True, "state": row.state, "idempotent": True}
        if row and row.state in ("released", "restocked"):
            raise HTTPException(409, "برای این سفارش قبلاً رزرو آزاد یا موجودی برگشت داده شده است")
        p_items, o_items = _split(db, items)
        products = _lock_products(db, [i["product_id"] for i in items])
        offers = _lock_offers(db, [i["offer_id"] for i in o_items]) if o_items else {}
        for it in items:
            p = products[it["product_id"]]
            if not p.is_active:
                raise HTTPException(400, f"محصول {p.id} در دسترس نیست")
        for it in o_items:
            if not offers[it["offer_id"]].is_active:
                raise HTTPException(400, f"پیشنهاد {it['offer_id']} فعال نیست")
        short = []
        for it in p_items:
            p = products[it["product_id"]]
            qty = it["qty"]
            # Conditional update is the atomic guard (FOR UPDATE is the Postgres assist).
            result = db.execute(
                sql_update(Product)
                .where(Product.id == p.id, (Product.stock - Product.reserved) >= qty)
                .values(reserved=Product.reserved + qty)
            )
            if result.rowcount != 1:
                short.append({"product_id": p.id, "available": max(0, _avail(p)), "qty": qty})
                break
            db.refresh(p)
            _ledger(db, p.id, 0, qty, REASON_RESERVE, int(order_id), None, "")
        if not short:
            for it in o_items:
                o = offers[it["offer_id"]]
                qty = it["qty"]
                result = db.execute(
                    sql_update(Offer)
                    .where(Offer.id == o.id, (Offer.stock - Offer.reserved) >= qty)
                    .values(reserved=Offer.reserved + qty)
                )
                if result.rowcount != 1:
                    short.append({"product_id": o.product_id, "offer_id": o.id,
                                  "available": max(0, int(o.stock or 0) - int(o.reserved or 0)), "qty": qty})
                    break
                db.refresh(o)
                _ledger(db, o.product_id, 0, 0, REASON_RESERVE, int(order_id), None, f"offer:{o.id} reserved+{qty}")
        if short:
            db.rollback()
            raise HTTPException(status_code=409, detail={
                "code": "insufficient_stock",
                "message": "موجودی قابل فروش برای این سفارش کافی نیست",
                "items": short,
            })
        _set_state(db, order_id, "reserved", items)
        db.commit()
        return {"ok": True, "state": "reserved", "idempotent": False}

    def _apply(self, db: Session, order_id: int, items: list[dict], *, d_on: int, d_res: int, reason: str, check_reserved: bool = False) -> None:
        """Apply sign * qty to on-hand / reserved for every line, product- or offer-level."""
        p_items, o_items = _split(db, items)
        products = _lock_products(db, [i["product_id"] for i in p_items]) if p_items else {}
        offers = _lock_offers(db, [i["offer_id"] for i in o_items]) if o_items else {}
        for it in p_items:
            p, qty = products[it["product_id"]], it["qty"]
            if check_reserved and int(p.reserved or 0) < qty:
                raise HTTPException(409, f"رزرو محصول {p.id} با سفارش همخوانی ندارد")
            p.stock = int(p.stock or 0) + d_on * qty
            p.reserved = max(0, int(p.reserved or 0) + d_res * qty)
            _ledger(db, p.id, d_on * qty, d_res * qty, reason, int(order_id), None, "")
        for it in o_items:
            o, qty = offers[it["offer_id"]], it["qty"]
            if check_reserved and int(o.reserved or 0) < qty:
                raise HTTPException(409, f"رزرو پیشنهاد {o.id} با سفارش همخوانی ندارد")
            o.stock = int(o.stock or 0) + d_on * qty
            o.reserved = max(0, int(o.reserved or 0) + d_res * qty)
            _ledger(db, o.product_id, 0, 0, reason, int(order_id), None, f"offer:{o.id} on_hand{d_on * qty:+d} reserved{d_res * qty:+d}")

    def commit(self, db: Session, order_id: int) -> dict:
        row = _get_state(db, order_id)
        if row and row.state == "committed":
            return {"ok": True, "state": "committed", "idempotent": True}
        if not row or row.state != "reserved":
            raise HTTPException(409, "رزروی برای تأیید این سفارش وجود ندارد")
        self._apply(db, order_id, _state_items(row), d_on=-1, d_res=-1, reason=REASON_COMMIT, check_reserved=True)
        _set_state(db, order_id, "committed")
        db.commit()
        return {"ok": True, "state": "committed", "idempotent": False}

    def release(self, db: Session, order_id: int) -> dict:
        row = _get_state(db, order_id)
        if not row or row.state in ("none", "released"):
            if row:
                return {"ok": True, "state": "released", "idempotent": True}
            _set_state(db, order_id, "released", [])
            db.commit()
            return {"ok": True, "state": "released", "idempotent": True}
        if row.state == "restocked":
            return {"ok": True, "state": "restocked", "idempotent": True}
        if row.state == "committed":
            raise HTTPException(409, "پس از پذیرش باید موجودی با restock برگردد، نه release")
        self._apply(db, order_id, _state_items(row), d_on=0, d_res=-1, reason=REASON_RELEASE)
        _set_state(db, order_id, "released")
        db.commit()
        return {"ok": True, "state": "released", "idempotent": False}

    def restock(self, db: Session, order_id: int) -> dict:
        row = _get_state(db, order_id)
        if row and row.state == "restocked":
            return {"ok": True, "state": "restocked", "idempotent": True}
        if not row or row.state != "committed":
            # cancelling a reserved (not yet accepted) order should use release
            if row and row.state == "reserved":
                return self.release(db, order_id)
            if not row or row.state in ("none", "released"):
                return {"ok": True, "state": (row.state if row else "released"), "idempotent": True}
            raise HTTPException(409, "برگشت موجودی فقط پس از پذیرش رزرو ممکن است")
        self._apply(db, order_id, _state_items(row), d_on=1, d_res=0, reason=REASON_RESTOCK)
        _set_state(db, order_id, "restocked")
        db.commit()
        return {"ok": True, "state": "restocked", "idempotent": False}

    def adopt_legacy_reserve(self, db: Session, order_id: int, items: Sequence[dict]) -> dict:
        """Paid-but-not-accepted orders under the old decrement-at-payment logic.

        Old path already subtracted qty from Product.stock (on-hand) at payment, so
        available as shown in the catalog is already reduced. To move to reserve
        accounting without a second decrement we restore on-hand and hold the same
        qty as reserved: on_hand += qty, reserved += qty. Available is unchanged.
        Idempotent per order_id.
        """
        items = _items_norm(items)
        row = _get_state(db, order_id)
        if row and row.state in ("reserved", "committed", "released", "restocked"):
            return {"ok": True, "state": row.state, "idempotent": True}
        products = _lock_products(db, [i["product_id"] for i in items])
        for it in items:
            p = products[it["product_id"]]
            qty = it["qty"]
            p.stock = int(p.stock or 0) + qty
            p.reserved = int(p.reserved or 0) + qty
            _ledger(
                db, p.id, qty, qty, REASON_LEGACY, int(order_id), None,
                "تبدیل رزرو سفارش پرداخت‌شدهٔ قدیمی؛ موجودی قابل فروش تغییر نکرد",
            )
        _set_state(db, order_id, "reserved", items)
        db.commit()
        return {"ok": True, "state": "reserved", "idempotent": False}

    def set_on_hand(
        self,
        db: Session,
        product_id: int,
        target: int,
        *,
        reason: str,
        actor_user_id: int | None = None,
        note: str = "",
    ) -> dict:
        if reason not in MANUAL_REASONS:
            raise HTTPException(400, "دلیل تنظیم موجودی نامعتبر است")
        if reason == REASON_MANUAL and not (note or "").strip():
            raise HTTPException(400, "برای اصلاح دستی موجودی، ثبت دلیل الزامی است")
        if int(target) < 0:
            raise HTTPException(400, "موجودی انبار نمی‌تواند منفی باشد")
        products = _lock_products(db, [int(product_id)])
        p = products[int(product_id)]
        current = int(p.stock or 0)
        reserved = int(p.reserved or 0)
        if int(target) < reserved:
            raise HTTPException(409, "موجودی انبار نمی‌تواند از مقدار رزروشده کمتر باشد")
        delta = int(target) - current
        if delta == 0:
            return {"ok": True, "on_hand": current, "reserved": reserved, "stock": current - reserved, "idempotent": True}
        p.stock = int(target)
        _ledger(db, p.id, delta, 0, reason, None, actor_user_id, note)
        db.commit()
        db.refresh(p)
        return {"ok": True, "on_hand": int(p.stock), "reserved": int(p.reserved or 0), "stock": _avail(p), "idempotent": False}

    def record_initial(self, db: Session, product_id: int, on_hand: int, *, note: str = "") -> None:
        _ledger(db, int(product_id), int(on_hand), 0, REASON_INITIAL, None, None, note or "موجودی اولیه")

    def ledger(self, db: Session, product_id: int, limit: int = 100) -> list[dict]:
        rows = (
            db.query(InventoryLedger)
            .filter(InventoryLedger.product_id == int(product_id))
            .order_by(InventoryLedger.id.desc())
            .limit(limit)
            .all()
        )
        return [
            {
                "id": r.id,
                "product_id": r.product_id,
                "delta_on_hand": r.delta_on_hand,
                "delta_reserved": r.delta_reserved,
                "reason": r.reason,
                "order_id": r.order_id,
                "quote_id": getattr(r, "quote_id", None),
                "actor_user_id": r.actor_user_id,
                "note": r.note,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]

    def quote_state(self, db: Session, quote_id: int) -> dict:
        row = _get_qstate(db, quote_id)
        return {"ok": True, "state": row.state if row else "none", "items": _qstate_items(row)}

    def quote_hold(self, db: Session, quote_id: int, items: Sequence[dict]) -> dict:
        items = _items_norm(items)
        row = _get_qstate(db, quote_id)
        if row and row.state == "transferred":
            raise HTTPException(409, "رزرو این پیش‌فاکتور به سفارش منتقل شده است")
        if row and row.state == "held":
            return self.quote_adjust(db, quote_id, items)
        products = _lock_products(db, [i["product_id"] for i in items])
        short = []
        for it in items:
            p = products[it["product_id"]]
            if not p.is_active:
                raise HTTPException(400, f"محصول {p.id} در دسترس نیست")
            qty = it["qty"]
            result = db.execute(
                sql_update(Product)
                .where(Product.id == p.id, (Product.stock - Product.reserved) >= qty)
                .values(reserved=Product.reserved + qty)
            )
            if result.rowcount != 1:
                short.append({"product_id": p.id, "available": max(0, _avail(p)), "qty": qty})
                break
            db.refresh(p)
            _ledger(db, p.id, 0, qty, REASON_QUOTE_HOLD, None, None, f"رزرو پیش‌فاکتور {quote_id}", quote_id=int(quote_id))
        if short:
            _insufficient_quote(db, short)
        _set_qstate(db, quote_id, "held", items)
        db.commit()
        return {"ok": True, "state": "held", "idempotent": False, "items": items}

    def quote_adjust(self, db: Session, quote_id: int, items: Sequence[dict]) -> dict:
        items = _items_norm(items) if items else []
        row = _get_qstate(db, quote_id)
        if not row or row.state != "held":
            if not items:
                return {"ok": True, "state": row.state if row else "none", "idempotent": True, "items": []}
            return self.quote_hold(db, quote_id, items)
        old = {int(it["product_id"]): int(it["qty"]) for it in _qstate_items(row)}
        new = {int(it["product_id"]): int(it["qty"]) for it in items}
        ids = sorted(set(old) | set(new))
        if not ids:
            _set_qstate(db, quote_id, "released", [])
            db.commit()
            return {"ok": True, "state": "released", "idempotent": False, "items": []}
        products = _lock_products(db, ids)
        short = []
        for pid in ids:
            delta = new.get(pid, 0) - old.get(pid, 0)
            if delta == 0:
                continue
            p = products[pid]
            if delta > 0:
                result = db.execute(
                    sql_update(Product)
                    .where(Product.id == p.id, (Product.stock - Product.reserved) >= delta)
                    .values(reserved=Product.reserved + delta)
                )
                if result.rowcount != 1:
                    short.append({"product_id": p.id, "available": max(0, _avail(p)), "qty": new.get(pid, 0)})
                    break
                db.refresh(p)
                _ledger(db, p.id, 0, delta, REASON_QUOTE_ADJUST, None, None, f"تعدیل رزرو پیش‌فاکتور {quote_id}", quote_id=int(quote_id))
            else:
                qty = -delta
                p.reserved = max(0, int(p.reserved or 0) - qty)
                _ledger(db, p.id, 0, -qty, REASON_QUOTE_ADJUST, None, None, f"تعدیل رزرو پیش‌فاکتور {quote_id}", quote_id=int(quote_id))
        if short:
            _insufficient_quote(db, short)
        if not items:
            _set_qstate(db, quote_id, "released", [])
            db.commit()
            return {"ok": True, "state": "released", "idempotent": False, "items": []}
        _set_qstate(db, quote_id, "held", items)
        db.commit()
        return {"ok": True, "state": "held", "idempotent": False, "items": items}

    def quote_release(self, db: Session, quote_id: int) -> dict:
        row = _get_qstate(db, quote_id)
        if not row or row.state in ("none", "released"):
            if row:
                return {"ok": True, "state": "released", "idempotent": True, "items": []}
            _set_qstate(db, quote_id, "released", [])
            db.commit()
            return {"ok": True, "state": "released", "idempotent": True, "items": []}
        if row.state == "transferred":
            return {"ok": True, "state": "transferred", "idempotent": True, "items": _qstate_items(row)}
        items = _qstate_items(row)
        if items:
            products = _lock_products(db, [i["product_id"] for i in items])
            for it in items:
                p = products[it["product_id"]]
                qty = it["qty"]
                p.reserved = max(0, int(p.reserved or 0) - qty)
                _ledger(db, p.id, 0, -qty, REASON_QUOTE_RELEASE, None, None, f"آزادسازی رزرو پیش‌فاکتور {quote_id}", quote_id=int(quote_id))
        _set_qstate(db, quote_id, "released")
        db.commit()
        return {"ok": True, "state": "released", "idempotent": False, "items": []}

    def quote_transfer_to_order(self, db: Session, quote_id: int, order_id: int) -> dict:
        row = _get_qstate(db, quote_id)
        if not row or row.state != "held":
            return {
                "ok": True,
                "held": False,
                "state": row.state if row else "none",
                "items": _qstate_items(row) if row else [],
            }
        items = _qstate_items(row)
        ostate = _get_state(db, order_id)
        if ostate and ostate.state in ("reserved", "committed"):
            _set_qstate(db, quote_id, "transferred")
            db.commit()
            return {"ok": True, "held": True, "state": "transferred", "idempotent": True, "items": items}
        for it in items:
            _ledger(
                db, it["product_id"], 0, 0, REASON_QUOTE_TRANSFER, int(order_id), None,
                f"انتقال رزرو پیش‌فاکتور {quote_id} به سفارش {order_id}",
                quote_id=int(quote_id),
            )
        _set_state(db, order_id, "reserved", items)
        _set_qstate(db, quote_id, "transferred")
        db.commit()
        return {"ok": True, "held": True, "state": "transferred", "idempotent": False, "items": items}


def _get_qstate(db: Session, quote_id: int) -> InventoryQuoteState | None:
    return db.query(InventoryQuoteState).filter(InventoryQuoteState.quote_id == int(quote_id)).first()


def _set_qstate(db: Session, quote_id: int, state: str, items: list[dict] | None = None) -> InventoryQuoteState:
    row = _get_qstate(db, quote_id)
    if not row:
        row = InventoryQuoteState(quote_id=int(quote_id), state=state, items_json="[]")
        db.add(row)
        db.flush()
    row.state = state
    if items is not None:
        row.items_json = json.dumps(items, ensure_ascii=False)
    return row


def _qstate_items(row: InventoryQuoteState | None) -> list[dict]:
    if not row or not row.items_json:
        return []
    try:
        data = json.loads(row.items_json)
    except json.JSONDecodeError:
        return []
    return data if isinstance(data, list) else []


def _insufficient_quote(db: Session, short: list[dict]):
    db.rollback()
    raise HTTPException(status_code=409, detail={
        "code": "insufficient_stock",
        "message": "موجودی کافی برای رزرو این پیش‌فاکتور نیست",
        "message_fa": "موجودی کافی برای رزرو این پیش‌فاکتور نیست",
        "items": short,
    })
