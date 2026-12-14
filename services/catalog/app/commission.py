"""Phase 3a: platform commission on the category tree + restricted-sale rules (docs/architecture.md §14).

Commission is charged on the item price only (never on shipping). The admin sets a percentage on
any node of the category tree for a sales channel (``retail`` now; ``wholesale`` in Phase 2c):
global default, a category, or a subcategory. A product's rate = its subcategory's rate, else its
category's, else the global default, else 0. The orders service snapshots the effective rate on
every line / sub-order at checkout, so later edits never change past orders.

All numbers are admin data; the seed is global 0% (dev default) until the owner decides.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.wholesale import enabled as wholesale_enabled, require_enabled
from app.db import get_db
from app.models import Category, CommissionRule, Product, Subcategory, Vendor
from app.security import require_admin

router = APIRouter()
MAX_RATE_BP = 10000
CHANNELS = ("retail", "wholesale")
NOTE_FA = "کمیسیون فقط روی مبلغ کالا محاسبه می‌شود، نه هزینهٔ ارسال."
FA_DIGITS = str.maketrans("0123456789,", "۰۱۲۳۴۵۶۷۸۹٬")


def fa(n: int) -> str:
    return f"{int(n):,}".translate(FA_DIGITS)


def _err(code: int, msg: str, c: str):
    raise HTTPException(code, detail={"message_fa": msg, "code": c})


def _channel(ch: str) -> str:
    if ch not in CHANNELS:
        _err(422, "کانال فروش نامعتبر است", "bad_channel")
    return ch


class NodeRateIn(BaseModel):
    channel: str = "retail"
    category_id: int | None = None
    subcategory_id: int | None = None
    rate_bp: int | None = Field(None, ge=0, le=MAX_RATE_BP)  # None = remove → inherit from parent
    note_fa: str = Field("", max_length=255)


class SaleRulesIn(BaseModel):
    max_qty_per_order_wholesale: int | None = Field(None, ge=1, le=100000)
    restricted: bool = False
    max_qty_per_order: int | None = Field(None, ge=1, le=100000)


class Rates:
    """Resolved view of the tree for one channel."""

    def __init__(self, db: Session, channel: str = "retail"):
        rows = db.query(CommissionRule).filter(CommissionRule.channel == channel).all()
        self.default = next((r for r in rows if not r.category_id and not r.subcategory_id), None)
        self.cat = {r.category_id: r for r in rows if r.category_id and not r.subcategory_id}
        self.sub = {r.subcategory_id: r for r in rows if r.subcategory_id}

    def resolve(self, category_id, subcategory_id) -> tuple[int, int | None, str]:
        """(rate_bp, rule_id, source) with source subcategory | category | default | none."""
        if subcategory_id and subcategory_id in self.sub:
            r = self.sub[subcategory_id]
            return int(r.rate_bp), r.id, "subcategory"
        if category_id and category_id in self.cat:
            r = self.cat[category_id]
            return int(r.rate_bp), r.id, "category"
        if self.default:
            return int(self.default.rate_bp), self.default.id, "default"
        return 0, None, "none"


def tree(db: Session, channel: str, admin: bool) -> dict:
    rates = Rates(db, channel)
    cats = db.query(Category).order_by(Category.sort_order, Category.id).all()
    d_bp = int(rates.default.rate_bp) if rates.default else 0
    out = []
    for c in cats:
        if not admin and not c.is_active:
            continue
        own = rates.cat.get(c.id)
        c_eff, _, c_src = rates.resolve(c.id, None)
        subs = []
        for s in sorted(c.subcategories or [], key=lambda x: (x.sort_order, x.id)):
            if not admin and not s.is_active:
                continue
            sown = rates.sub.get(s.id)
            eff, _, src = rates.resolve(c.id, s.id)
            subs.append({"id": s.id, "name_fa": s.name_fa, "rate_bp": int(sown.rate_bp) if sown else None,
                         "effective_bp": eff, "source": src, **({"is_active": s.is_active} if admin else {})})
        out.append({"id": c.id, "name_fa": c.name_fa, "rate_bp": int(own.rate_bp) if own else None, "effective_bp": c_eff,
                    "source": c_src, "subcategories": subs,
                    **({"is_active": c.is_active, "restricted": bool(c.restricted), "max_qty_per_order": c.max_qty_per_order, "max_qty_per_order_wholesale": c.max_qty_per_order_wholesale} if admin else {})})
    return {"channel": channel, "wholesale_enabled": wholesale_enabled(), "default_bp": d_bp, "has_default": rates.default is not None, "categories": out,
            "note_fa": NOTE_FA, "max_rate_bp": MAX_RATE_BP}


def _who(admin: dict) -> str:
    return str(admin.get("name") or admin.get("email") or admin.get("sub") or "")[:128]


@router.get("/admin/commission-tree")
def admin_commission_tree(channel: str = "retail", db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    return tree(db, _channel(channel), admin=True)


@router.put("/admin/commission-rates")
def admin_set_rate(body: NodeRateIn, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    ch = _channel(body.channel)
    if ch == "wholesale":
        require_enabled()
    cat, sub = body.category_id, body.subcategory_id
    if sub:
        s = db.query(Subcategory).filter(Subcategory.id == sub).first()
        if not s:
            _err(422, "زیردسته پیدا نشد", "bad_subcategory")
        cat = s.category_id
    elif cat and not db.query(Category.id).filter(Category.id == cat).first():
        _err(422, "دسته پیدا نشد", "bad_category")
    q = db.query(CommissionRule).filter(CommissionRule.channel == ch,
                                        CommissionRule.category_id.is_(None) if cat is None else CommissionRule.category_id == cat,
                                        CommissionRule.subcategory_id.is_(None) if sub is None else CommissionRule.subcategory_id == sub)
    row = q.first()
    if body.rate_bp is None:
        if row:
            db.delete(row)  # past orders keep their own snapshot
    else:
        if not row:
            row = CommissionRule(channel=ch, category_id=cat, subcategory_id=sub)
            db.add(row)
        row.rate_bp = int(body.rate_bp)
        row.note_fa = body.note_fa.strip()
        row.updated_by = _who(admin)
    db.commit()
    return tree(db, ch, admin=True)


@router.get("/internal/commission-tree")
def internal_commission_tree(channel: str = "retail", db: Session = Depends(get_db)):
    """For the vendor service (seller panel shows the % at each category step)."""
    return tree(db, _channel(channel), admin=False)


@router.patch("/admin/categories/{cat_id}/sale-rules")
def admin_category_sale_rules(cat_id: int, body: SaleRulesIn, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    c = db.query(Category).filter(Category.id == cat_id).first()
    if not c:
        _err(404, "دسته پیدا نشد", "not_found")
    if "restricted" in body.model_fields_set:
        c.restricted = bool(body.restricted)
    if "max_qty_per_order" in body.model_fields_set:
        c.max_qty_per_order = body.max_qty_per_order
    if "max_qty_per_order_wholesale" in body.model_fields_set:
        require_enabled()
        c.max_qty_per_order_wholesale = body.max_qty_per_order_wholesale
    db.commit()
    return {"id": c.id, "restricted": c.restricted, "max_qty_per_order": c.max_qty_per_order,
            "max_qty_per_order_wholesale": c.max_qty_per_order_wholesale}


# ------------------------------------------------------------------ resolution at checkout (internal, for orders)
class RulesLine(BaseModel):
    product_id: int
    vendor_id: int
    qty: int = Field(1, ge=0)


class RulesIn(BaseModel):
    channel: str = "retail"
    lines: list[RulesLine] = Field(default_factory=list, max_length=200)


@router.post("/internal/checkout-rules")
def internal_checkout_rules(body: RulesIn, db: Session = Depends(get_db)):
    ch = _channel(body.channel)
    pids = sorted({ln.product_id for ln in body.lines})
    prods = {p.id: p for p in db.query(Product).filter(Product.id.in_(pids))} if pids else {}
    sub_ids = {p.subcategory_id for p in prods.values() if p.subcategory_id}
    subs = {s.id: s for s in db.query(Subcategory).filter(Subcategory.id.in_(sub_ids))} if sub_ids else {}
    cat_ids = {s.category_id for s in subs.values()}
    cats = {c.id: c for c in db.query(Category).filter(Category.id.in_(cat_ids))} if cat_ids else {}
    vendor_ids = {line.vendor_id for line in body.lines}
    platform_store_ids = {vendor_id for (vendor_id,) in db.query(Vendor.id).filter(
        Vendor.id.in_(vendor_ids), Vendor.is_platform_store.is_(True),
    )}
    from app.rating_membership import active_members
    members = active_members(db,vendor_ids)
    owners = {vendor_id: owner_id for vendor_id, owner_id in db.query(Vendor.id, Vendor.owner_user_id).filter(
        Vendor.owner_user_realm == "seller",
        Vendor.id.in_(vendor_ids), Vendor.owner_user_id.is_not(None),
    )}
    rates = Rates(db, ch)
    lines, per_cat = [], {}
    for ln in body.lines:
        p = prods.get(ln.product_id)
        sub = subs.get(p.subcategory_id) if p and p.subcategory_id else None
        cat = cats.get(sub.category_id) if sub else None
        bp, rid, src = rates.resolve(cat.id if cat else None, sub.id if sub else None)
        lines.append({"product_id": ln.product_id, "vendor_id": ln.vendor_id, "category_id": cat.id if cat else None,
                      "subcategory_id": sub.id if sub else None, "rule_id": rid, "rate_bp": bp, "scope": src,
                      "channel": ch, "restricted": bool(cat and cat.restricted),
                      "is_platform_store": ln.vendor_id in platform_store_ids, "owner_user_id": owners.get(ln.vendor_id),
                      "owner_user_realm": "seller", "rating_members":members.get(ln.vendor_id, [])})
        if cat:
            per_cat[cat.id] = per_cat.get(cat.id, 0) + int(ln.qty or 0)
    violations = []
    for cid, qty in per_cat.items():
        c = cats[cid]
        cap = c.max_qty_per_order_wholesale if ch == "wholesale" else c.max_qty_per_order
        if cap and qty > cap:
            violations.append({"category_id": cid, "name_fa": c.name_fa, "max_qty": cap, "qty": qty,
                               "message_fa": f"حداکثر {fa(cap)} عدد از «{c.name_fa}» در هر سفارش مجاز است (در سبد شما {fa(qty)} عدد)."})
    return {"lines": lines, "violations": violations, "restricted": any(ln["restricted"] for ln in lines)}
