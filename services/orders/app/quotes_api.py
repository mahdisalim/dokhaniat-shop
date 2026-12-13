"""Admin and customer quote + discount-code APIs."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any, Literal
import uuid

from app.roles import is_super_admin
from app.vendor_split import split_order

import httpx
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from app.config import settings
from app.db import get_db
from app.models import Address, ConsultationRequest, DiscountCode, Order, OrderItem, OrderStatusHistory, Quote, QuoteLine
from app.addressing import snapshot_fields
from app.notify import notify_new_order, notify_quote_customer_action, notify_quote_sent
from app.catalog_client import fetch_product, require_product, available_of, fetch_products
from app.quote_inventory import (
    apply_hold, enrich_quote_out, release_hold, stock_warnings, sync_quote_hold, transfer_hold_to_order,
)
from app.quotes import (
    VALIDITY_PRESETS_HOURS,
    apply_code_to_quote,
    assert_accept_ok,
    assign_quote_number,
    clear_code_on_quote,
    compute_validity,
    copy_lines_for_revise,
    expire_if_needed,
    fa_error,
    get_quote,
    normalize_code,
    now_utc,
    public_quote,
    quote_totals,
    redeem_code,
    require_consult_user,
    require_customer_visible,
    validate_discount_code,
)
from app.security import get_auth_payload, require_admin
from app.listing import filter_dates, page, csv_response, iso_tehran

router = APIRouter(tags=["quotes"])


def _uid(payload: dict) -> int:
    return int(payload["sub"])


def _admin_id(admin: dict) -> int | None:
    try:
        return int(admin["sub"]) if admin.get("sub") else None
    except (TypeError, ValueError):
        return None


def _fetch_product(pid: int) -> dict:
    p = fetch_product(pid)
    if not p:
        raise fa_error("محصول پیدا نشد", "product_not_found", 400)
    return p


def _consult(db: Session, cid: int) -> ConsultationRequest | None:
    return db.query(ConsultationRequest).filter(ConsultationRequest.id == cid).first()


def _out(db: Session, quote: Quote, *, detail: bool = True, admin: bool = True) -> dict:
    data = public_quote(quote, _consult(db, quote.consultation_id))
    if not detail:
        data["reserve_inventory"] = bool(getattr(quote, "reserve_inventory", False))
        return data
    return enrich_quote_out(data, quote, admin=admin)


# ---------- schemas ----------
class DiscountCodeIn(BaseModel):
    code: str
    kind: str = "percent"  # percent|fixed
    value: int = 0
    min_order_toman: int | None = None
    max_cap_toman: int | None = None
    valid_from: datetime | None = None
    valid_until: datetime | None = None
    usage_limit_total: int | None = None
    usage_limit_per_user: int | None = None
    restrict_user_id: int | None = None
    active: bool = True
    note: str = ""


class DiscountCodePatch(BaseModel):
    kind: str | None = None
    value: int | None = None
    min_order_toman: int | None = None
    max_cap_toman: int | None = None
    valid_from: datetime | None = None
    valid_until: datetime | None = None
    usage_limit_total: int | None = None
    usage_limit_per_user: int | None = None
    restrict_user_id: int | None = None
    active: bool | None = None
    note: str | None = None


class QuoteCreateIn(BaseModel):
    consultation_id: int
    reserve_inventory: bool = False


class QuoteLineIn(BaseModel):
    id: int | None = None
    kind: str = "product"
    product_id: int | None = None
    sku: str = ""
    name_fa: str = ""
    unit_price_toman: int | None = None
    qty: int = Field(default=1, ge=1, le=10000)
    discount_kind: str = "none"
    discount_value: int = 0
    note: str = ""
    sort_order: int | None = None


class QuotePatchIn(BaseModel):
    lines: list[QuoteLineIn] | None = None
    manual_discount_kind: str | None = None
    manual_discount_value: int | None = None
    manual_discount_reason: str | None = None
    reserve_inventory: bool | None = None


class SendIn(BaseModel):
    validity: str  # 24h|48h|3d|7d|custom
    custom_until: str | None = None
    reserve_inventory: bool | None = None


class CodeIn(BaseModel):
    code: str


class NoteIn(BaseModel):
    note: str = ""


def _code_out(row: DiscountCode) -> dict:
    return {
        "id": row.id,
        "code": row.code,
        "kind": row.kind,
        "value": int(row.value or 0),
        "min_order_toman": row.min_order_toman,
        "max_cap_toman": row.max_cap_toman,
        "valid_from": row.valid_from.isoformat() if row.valid_from else None,
        "valid_until": row.valid_until.isoformat() if row.valid_until else None,
        "usage_limit_total": row.usage_limit_total,
        "usage_limit_per_user": row.usage_limit_per_user,
        "restrict_user_id": row.restrict_user_id,
        "active": bool(row.active),
        "note": row.note or "",
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


# ---------- discount codes (admin CRUD) ----------
@router.get("/admin/discount-codes")
def admin_list_codes(db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    rows = db.query(DiscountCode).order_by(DiscountCode.id.desc()).limit(500).all()
    return [_code_out(r) for r in rows]


@router.post("/admin/discount-codes")
def admin_create_code(body: DiscountCodeIn, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    code = normalize_code(body.code)
    if not code or len(code) > 32:
        raise fa_error("کد تخفیف نامعتبر است", "discount_invalid")
    if body.kind not in ("percent", "fixed"):
        raise fa_error("نوع تخفیف نامعتبر است", "discount_kind")
    if body.value < 0:
        raise fa_error("مقدار تخفیف نامعتبر است", "discount_value")
    if db.query(DiscountCode).filter(DiscountCode.code == code).first():
        raise fa_error("این کد از قبل وجود دارد", "discount_duplicate", 409)
    row = DiscountCode(
        code=code,
        kind=body.kind,
        value=int(body.value or 0),
        min_order_toman=body.min_order_toman,
        max_cap_toman=body.max_cap_toman,
        valid_from=body.valid_from,
        valid_until=body.valid_until,
        usage_limit_total=body.usage_limit_total,
        usage_limit_per_user=body.usage_limit_per_user,
        restrict_user_id=body.restrict_user_id,
        active=bool(body.active),
        note=body.note or "",
        created_by_admin_id=_admin_id(admin),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _code_out(row)


@router.patch("/admin/discount-codes/{code_id}")
def admin_patch_code(code_id: int, body: DiscountCodePatch, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    row = db.query(DiscountCode).filter(DiscountCode.id == code_id).first()
    if not row:
        raise HTTPException(404)
    data = body.model_dump(exclude_unset=True)
    if "kind" in data and data["kind"] not in ("percent", "fixed", None):
        raise fa_error("نوع تخفیف نامعتبر است", "discount_kind")
    for k, v in data.items():
        setattr(row, k, v)
    db.commit()
    db.refresh(row)
    return _code_out(row)


@router.delete("/admin/discount-codes/{code_id}")
def admin_delete_code(code_id: int, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    row = db.query(DiscountCode).filter(DiscountCode.id == code_id).first()
    if not row:
        raise HTTPException(404)
    db.delete(row)
    db.commit()
    return {"ok": True, "id": code_id}


@router.post("/discount-codes/validate")
def validate_code_endpoint(body: CodeIn, amount_toman: int = 0, channel: Literal["retail", "wholesale"] = "retail",
                           db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload)):
    row, amt = validate_discount_code(db, body.code, amount_after_manual=amount_toman,
                                      user_id=_uid(payload), channel=channel)
    return {"ok": True, "code": row.code, "discount_toman": amt, "kind": row.kind, "value": int(row.value or 0)}


# ---------- admin quotes ----------
def _admin_quotes_query(db: Session, consultation_id, status, user_id, date_from, date_to, q_text=None):
    q = db.query(Quote)
    q = filter_dates(q, Quote.created_at, date_from, date_to)
    if consultation_id:
        q = q.filter(Quote.consultation_id == consultation_id)
    if user_id:
        q = q.filter(Quote.user_id == user_id)
    if status:
        q = q.filter(Quote.status == status)
    if q_text and q_text.strip():
        t = q_text.strip()
        like = Quote.quote_number.ilike(f"%{t}%")
        q = q.filter(or_(like, Quote.id == int(t)) if t.isdigit() else like)
    return q


@router.get("/admin/quotes")
def admin_list_quotes(
    response: Response,
    consultation_id: int | None = None,
    status: str | None = None,
    user_id: int | None = None,
    q: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    before_id: int | None = None,
    limit: int | None = None,
    db: Session = Depends(get_db),
    _: dict = Depends(require_admin),
):
    """#36: date filters + cursor paging (X-Total-Count / X-Next-Cursor headers)."""
    query = _admin_quotes_query(db, consultation_id, status, user_id, date_from, date_to, q).options(joinedload(Quote.lines))
    rows = page(query, Quote.id, before_id=before_id, limit=limit, default_limit=300, response=response)
    return [_out(db, r, detail=False) for r in rows]


@router.get("/admin/quotes/export.csv")
def admin_export_quotes(
    status: str | None = None,
    user_id: int | None = None,
    q: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    db: Session = Depends(get_db),
    _: dict = Depends(require_admin),
):
    """#37: CSV of quotes (Excel-friendly) for accounting."""
    from app.quotes import STATUS_FA as QSTATUS_FA
    rows = _admin_quotes_query(db, None, status, user_id, date_from, date_to, q).options(joinedload(Quote.lines)).order_by(Quote.id.desc()).limit(20000).all()
    header = ["شماره پیش‌فاکتور", "نسخه", "تاریخ ثبت", "تاریخ ارسال", "اعتبار تا", "کاربر", "مشاوره", "وضعیت",
              "جمع اقلام (تومان)", "تخفیف دستی (تومان)", "کد تخفیف (تومان)", "مبلغ کل (تومان)", "رزرو موجودی", "سفارش تبدیل‌شده"]
    def gen():
        for r in rows:
            t = quote_totals(r)
            yield [r.quote_number, r.version, iso_tehran(r.created_at), iso_tehran(r.sent_at), iso_tehran(r.valid_until),
                   r.user_id, r.consultation_id, QSTATUS_FA.get(r.status, r.status), t["subtotal_toman"],
                   t["manual_discount_toman"], t["discount_code_toman"], t["total_toman"],
                   "بله" if r.reserve_inventory else "خیر", r.converted_order_id or ""]
    return csv_response("quotes.csv", header, gen())


@router.post("/admin/quotes")
def admin_create_quote(body: QuoteCreateIn, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    consult = require_consult_user(db, body.consultation_id)
    # Reuse an existing draft of the latest version family if present.
    existing = (
        db.query(Quote)
        .options(joinedload(Quote.lines))
        .filter(Quote.consultation_id == consult.id, Quote.status == "draft")
        .order_by(Quote.id.desc())
        .first()
    )
    if existing:
        return _out(db, existing)
    quote = Quote(
        consultation_id=consult.id,
        user_id=int(consult.user_id),
        status="draft",
        version=1,
        built_by_admin_id=_admin_id(admin),
        reserve_inventory=bool(body.reserve_inventory),
    )
    db.add(quote)
    db.flush()
    assign_quote_number(quote)
    # Seed product lines from the consultation package snapshot if present.
    import json
    snap = {}
    try:
        snap = json.loads(consult.package_snapshot_json or "{}") or {}
    except Exception:
        snap = {}
    items = snap.get("items") or snap.get("editable_items") or []
    for i, it in enumerate(items):
        pid = int(it.get("product_id") or 0)
        if not pid:
            continue
        try:
            product = _fetch_product(pid)
            sku, name, price = product["sku"], product["name_fa"], int(product["price_toman"])
        except HTTPException:
            sku = str(it.get("sku") or "")
            name = str(it.get("name_fa") or sku)
            price = int(it.get("unit_price_toman") or 0)
        db.add(QuoteLine(
            quote_id=quote.id,
            kind="product",
            product_id=pid,
            sku=sku,
            name_fa=name,
            unit_price_toman=price,
            qty=max(1, int(it.get("qty") or 1)),
            sort_order=i,
        ))
    db.commit()
    return _out(db, get_quote(db, quote.id))


@router.get("/admin/quotes/{quote_id}")
def admin_get_quote(quote_id: int, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    return _out(db, get_quote(db, quote_id))


def _replace_lines(db: Session, quote: Quote, lines: list[QuoteLineIn]) -> None:
    # drop all and recreate to keep autosave simple and ordered
    for ln in list(quote.lines or []):
        db.delete(ln)
    db.flush()
    for i, raw in enumerate(lines):
        kind = raw.kind if raw.kind in ("product", "service") else "product"
        pid = raw.product_id
        sku, name, price = raw.sku or "", raw.name_fa or "", raw.unit_price_toman
        if kind == "service":
            pid = None
            if not (name or "").strip():
                name = "هزینه خدمات"
            price = int(price or 0)
            if price < 0:
                raise fa_error("مبلغ خدمات نامعتبر است", "service_price")
        else:
            if not pid:
                raise fa_error("شناسه محصول لازم است", "product_required")
            if price is None:
                product = _fetch_product(int(pid))
                sku, name, price = product["sku"], product["name_fa"], int(product["price_toman"])
            else:
                price = int(price)
        dkind = raw.discount_kind if raw.discount_kind in ("none", "percent", "amount") else "none"
        db.add(QuoteLine(
            quote_id=quote.id,
            kind=kind,
            product_id=int(pid) if pid else None,
            sku=sku or "",
            name_fa=name or "",
            unit_price_toman=max(0, int(price or 0)),
            qty=max(1, int(raw.qty or 1)),
            discount_kind=dkind,
            discount_value=max(0, int(raw.discount_value or 0)),
            note=raw.note or "",
            sort_order=raw.sort_order if raw.sort_order is not None else i,
        ))
    db.flush()
    # reload
    quote.lines = db.query(QuoteLine).filter(QuoteLine.quote_id == quote.id).order_by(QuoteLine.sort_order, QuoteLine.id).all()


@router.patch("/admin/quotes/{quote_id}")
def admin_patch_quote(quote_id: int, body: QuotePatchIn, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    quote = get_quote(db, quote_id)
    other_locked = any(v is not None for v in (body.lines, body.manual_discount_kind, body.manual_discount_value, body.manual_discount_reason))
    if quote.status != "draft" and other_locked:
        raise fa_error("پس از ارسال، اقلام و تخفیف‌های دستی قفل هستند. برای تغییر نسخه جدید بسازید.", "quote_locked")
    if quote.status != "draft" and body.reserve_inventory is None:
        raise fa_error("پس از ارسال، اقلام و تخفیف‌های دستی قفل هستند. برای تغییر نسخه جدید بسازید.", "quote_locked")
    if body.lines is not None:
        _replace_lines(db, quote, body.lines)
    if body.manual_discount_kind is not None:
        kind = body.manual_discount_kind
        if kind not in ("none", "percent", "amount"):
            raise fa_error("نوع تخفیف دستی نامعتبر است", "manual_kind")
        if kind != "none" and not (body.manual_discount_reason or quote.manual_discount_reason or "").strip():
            raise fa_error("دلیل تخفیف دستی لازم است", "manual_reason")
        quote.manual_discount_kind = kind
        quote.manual_discount_admin_id = _admin_id(admin)
    if body.manual_discount_value is not None:
        quote.manual_discount_value = max(0, int(body.manual_discount_value or 0))
        quote.manual_discount_admin_id = _admin_id(admin)
    if body.manual_discount_reason is not None:
        quote.manual_discount_reason = body.manual_discount_reason
    # If a code is applied, re-validate against the new subtotal and refresh the locked amount.
    if quote.discount_code_str:
        try:
            apply_code_to_quote(db, quote, quote.discount_code_str)
        except HTTPException:
            clear_code_on_quote(quote)
    if body.reserve_inventory is not None:
        want = bool(body.reserve_inventory)
        quote.reserve_inventory = want
        if want and quote.status in ("sent", "changes_requested", "accepted"):
            apply_hold(quote)
        elif not want:
            release_hold(quote)
    quote.updated_at = now_utc()
    db.commit()
    return _out(db, get_quote(db, quote.id))


@router.post("/admin/quotes/{quote_id}/apply-code")
def admin_apply_code(quote_id: int, body: CodeIn, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    quote = get_quote(db, quote_id)
    apply_code_to_quote(db, quote, body.code)
    db.commit()
    return _out(db, get_quote(db, quote.id))


@router.post("/admin/quotes/{quote_id}/clear-code")
def admin_clear_code(quote_id: int, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    quote = get_quote(db, quote_id)
    clear_code_on_quote(quote)
    db.commit()
    return _out(db, get_quote(db, quote.id))


@router.post("/admin/quotes/{quote_id}/send")
def admin_send_quote(quote_id: int, body: SendIn, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    quote = get_quote(db, quote_id)
    if quote.status != "draft":
        raise fa_error("فقط پیش‌نویس قابل ارسال است", "quote_not_draft")
    if not quote.lines:
        raise fa_error("پیش‌فاکتور خالی را نمی‌توان ارسال کرد", "quote_empty")
    if body.reserve_inventory is not None:
        quote.reserve_inventory = bool(body.reserve_inventory)
    quote.valid_until = compute_validity(body.validity, body.custom_until)
    quote.status = "sent"
    quote.sent_at = now_utc()
    quote.sent_by_admin_id = _admin_id(admin)
    if not quote.built_by_admin_id:
        quote.built_by_admin_id = quote.sent_by_admin_id
    # Lock current code amount (already snapshotted).
    totals = quote_totals(quote)
    quote.discount_code_amount = totals["discount_code_toman"]
    # Supersede earlier sent/expired versions of the same number once this one is sent.
    siblings = (
        db.query(Quote)
        .filter(Quote.quote_number == quote.quote_number, Quote.id != quote.id, Quote.status.in_(("sent", "changes_requested", "expired")))
        .all()
    )
    for s in siblings:
        s.status = "superseded"
        try:
            release_hold(s)
        except Exception:
            pass
    if quote.reserve_inventory:
        apply_hold(quote)
    consult = _consult(db, quote.consultation_id)
    notify_quote_sent(db, quote, consult)
    db.commit()
    return _out(db, get_quote(db, quote.id))


@router.post("/admin/quotes/{quote_id}/revise")
def admin_revise_quote(quote_id: int, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    src = get_quote(db, quote_id)
    if src.status not in ("sent", "changes_requested", "expired", "accepted"):
        if src.status == "draft":
            return _out(db, src)
        raise fa_error("این نسخه قابل تجدیدنظر نیست", "quote_not_revisable")
    existing_draft = (
        db.query(Quote)
        .options(joinedload(Quote.lines))
        .filter(Quote.quote_number == src.quote_number, Quote.status == "draft")
        .first()
    )
    if existing_draft:
        return _out(db, existing_draft)
    max_v = db.query(Quote).filter(Quote.quote_number == src.quote_number).all()
    next_v = max(q.version for q in max_v) + 1
    dest = Quote(
        quote_number=src.quote_number,
        version=next_v,
        consultation_id=src.consultation_id,
        user_id=src.user_id,
        status="draft",
        built_by_admin_id=_admin_id(admin),
        reserve_inventory=bool(getattr(src, "reserve_inventory", False)),
        manual_discount_kind=src.manual_discount_kind,
        manual_discount_value=src.manual_discount_value,
        manual_discount_reason=src.manual_discount_reason,
        manual_discount_admin_id=src.manual_discount_admin_id,
    )
    db.add(dest)
    db.flush()
    prices: dict[int, dict] = {}
    for ln in src.lines or []:
        if ln.kind == "product" and ln.product_id:
            try:
                prices[int(ln.product_id)] = _fetch_product(int(ln.product_id))
            except HTTPException:
                pass
    copy_lines_for_revise(src, dest, refresh_prices=prices)
    dest.renewal_requested_at = None
    db.commit()
    return _out(db, get_quote(db, dest.id))



@router.post("/admin/quotes/{quote_id}/reject")
def admin_reject_quote(quote_id: int, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    quote = get_quote(db, quote_id)
    if quote.status not in ("sent", "changes_requested", "expired", "draft"):
        raise fa_error("این پیش‌فاکتور قابل رد شدن نیست", "quote_not_rejectable")
    quote.status = "rejected"
    try:
        release_hold(quote)
    except Exception:
        pass
    db.commit()
    return _out(db, get_quote(db, quote.id))


# ---------- customer quotes ----------
@router.get("/quotes/mine")
def my_quotes(db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload)):
    uid = _uid(payload)
    rows = (
        db.query(Quote)
        .options(joinedload(Quote.lines))
        .filter(Quote.user_id == uid, Quote.status != "draft")
        .order_by(Quote.id.desc())
        .limit(200)
        .all()
    )
    out = []
    badge = 0
    for r in rows:
        expire_if_needed(r)
        item = _out(db, r, detail=True, admin=False)
        out.append(item)
        if r.status == "sent":
            badge += 1
    return {"items": out, "badge": badge}


@router.get("/quotes/{quote_id}")
def get_my_quote(quote_id: int, db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload)):
    quote = get_quote(db, quote_id)
    require_customer_visible(quote, _uid(payload), is_super_admin(payload.get("role")))
    return _out(db, quote, admin=False)


@router.post("/quotes/{quote_id}/apply-code")
def customer_apply_code(quote_id: int, body: CodeIn, db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload)):
    quote = get_quote(db, quote_id)
    require_customer_visible(quote, _uid(payload))
    apply_code_to_quote(db, quote, body.code)
    db.commit()
    return _out(db, get_quote(db, quote.id), admin=False)


@router.post("/quotes/{quote_id}/clear-code")
def customer_clear_code(quote_id: int, db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload)):
    quote = get_quote(db, quote_id)
    require_customer_visible(quote, _uid(payload))
    clear_code_on_quote(quote)
    db.commit()
    return _out(db, get_quote(db, quote.id), admin=False)


@router.post("/quotes/{quote_id}/request-changes")
def request_changes(quote_id: int, body: NoteIn, db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload)):
    quote = get_quote(db, quote_id)
    require_customer_visible(quote, _uid(payload))
    expire_if_needed(quote)
    if quote.status == "expired":
        raise fa_error("اعتبار این پیش‌فاکتور به پایان رسیده است. درخواست تمدید دهید.", "quote_expired", 410)
    if quote.status != "sent":
        raise fa_error("در این وضعیت نمی‌توان درخواست تغییر ثبت کرد", "quote_no_changes")
    note = (body.note or "").strip()
    if not note:
        raise fa_error("لطفاً توضیح درخواست تغییر را بنویسید", "note_required")
    quote.status = "changes_requested"
    quote.change_request_note = note
    notify_quote_customer_action(
        db, quote, "quote_changes_requested",
        f"درخواست تغییر پیش‌فاکتور {quote.quote_number}",
        note,
    )
    db.commit()
    return _out(db, get_quote(db, quote.id), admin=False)


@router.post("/quotes/{quote_id}/request-renewal")
def request_renewal(quote_id: int, db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload)):
    quote = get_quote(db, quote_id)
    require_customer_visible(quote, _uid(payload))
    expire_if_needed(quote)
    if quote.status != "expired":
        raise fa_error("فقط پیش‌فاکتور منقضی‌شده قابل تمدید است", "quote_not_expired")
    quote.renewal_requested_at = now_utc()
    notify_quote_customer_action(
        db, quote, "quote_renewal_requested",
        f"درخواست تمدید پیش‌فاکتور {quote.quote_number}",
        "مشتری درخواست صدور نسخه با قیمت‌های به‌روز را دارد.",
    )
    db.commit()
    return _out(db, get_quote(db, quote.id), admin=False)


def checkout_from_quote(db: Session, quote: Quote, *, address: Address, shipping_method: str, warranty_note: str = "", buyer: dict | None = None, affiliate_code: str | None = None) -> Order:
    """Create a pending order from locked quote prices. Caller commits."""
    assert_accept_ok(quote)
    from app.catalog_client import fetch_products
    from app.cart_reconcile import MSG_CALL
    pids = [int(ln.product_id) for ln in (quote.lines or []) if ln.product_id]
    catalog = fetch_products(pids) if pids else {}
    for ln in quote.lines or []:
        prod = catalog.get(int(ln.product_id or 0))
        if prod and prod.get("price_on_request") and int(ln.unit_price_toman or 0) <= 0:
            raise fa_error("این پیش‌فاکتور هنوز برای کالای «تماس بگیرید» قیمت‌گذاری نشده است.", "price_on_request")
    warns = stock_warnings(quote)
    if warns and not (getattr(quote, "reserve_inventory", False)):
        w = warns[0]
        n = int(w.get("available") or 0)
        raise fa_error(f"فقط {n} عدد موجود است", "insufficient_stock")
    totals = quote_totals(quote)
    if totals["total_toman"] < 0:
        raise fa_error("مبلغ نهایی نامعتبر است", "negative_total")
    # #23: shipping fee + VAT on top of the locked quote total (off by default)
    from app import commerce
    cfg = commerce.load(db)
    buyer_info = commerce.clean_buyer(cfg, commerce.BuyerInfo.model_validate(buyer) if buyer else None)
    disc = int(totals["manual_discount_toman"] + totals["discount_code_toman"])
    base_breakdown = commerce.compute(cfg, int(totals["subtotal_toman"]), disc, shipping_method)
    from app import club_client
    club_token = uuid.uuid4().hex
    lines = list(quote.lines or [])
    club_quote = club_client.quote(user_id=int(quote.user_id), channel="retail", checkout_token=club_token,
        subtotal_toman=int(totals["subtotal_toman"]), platform_shipping_toman=base_breakdown["platform_shipping_toman"],
        groups=[{"vendor_id": settings.platform_vendor_id, "subtotal_toman": int(totals["subtotal_toman"]),
                 "chosen_mode": "platform_warehouse", "shipping_fee_toman": 0}],
        items=[{"product_id": int(line.product_id or 0), "offer_id": getattr(line, "offer_id", None),
                "qty": int(line.qty or 1)} for line in lines if line.product_id])
    reservations = club_quote.get("reservations") or []
    if reservations and not club_client.reserve(checkout_token=club_token, user_id=int(quote.user_id), reservations=reservations):
        club_quote["platform_shipping_discount_toman"] = 0
        club_quote["reservations"] = []
        if isinstance(club_quote.get("snapshot"), dict):
            club_quote["snapshot"]["platform_shipping_discount_toman"] = 0
    snapshot = club_quote.get("snapshot") or {}
    if isinstance(snapshot, dict):
        snapshot["checkout_token"] = club_token
    discount_total, discount_reason = commerce.resolve_checkout_discount(
        cfg, code_toman=int(totals["discount_code_toman"]),
        member_toman=int(club_quote.get("member_discount_toman") or 0),
        manual_toman=int(totals["manual_discount_toman"]))
    applied_code_id = None if discount_reason == "member_discount_selected" else quote.discount_code_id
    if isinstance(snapshot, dict) and discount_reason:
        snapshot["discount_selection_reason"] = discount_reason
    breakdown = commerce.compute(cfg, int(totals["subtotal_toman"]),
        discount_total, shipping_method,
        platform_shipping_discount_toman=int(club_quote.get("platform_shipping_discount_toman") or 0))
    order = Order(
        user_id=int(quote.user_id),
        status="pending",
        total_toman=int(breakdown["total_toman"]),
        **snapshot_fields(address),
        warranty_note=warranty_note or "",
        shipping_method=shipping_method or "standard",
        quote_id=quote.id,
        affiliate_code=(affiliate_code or "").strip().upper()[:32] or None,
        consultation_id=quote.consultation_id,
        discount_code_id=applied_code_id,
        discount_toman=int(breakdown["discount_toman"]),
        club_shipping_discount_toman=int(breakdown.get("platform_shipping_discount_toman") or 0),
        club_snapshot_json=json.dumps(snapshot, ensure_ascii=False),
    )
    commerce.apply_to_order(order, breakdown, buyer_info)
    db.add(order)
    db.flush()
    for ln in sorted(quote.lines or [], key=lambda x: (x.sort_order, x.id or 0)):
        db.add(OrderItem(
            order_id=order.id,
            product_id=int(ln.product_id or 0),
            sku=ln.sku or "",
            name_fa=ln.name_fa or "",
            unit_price_toman=int(ln.unit_price_toman or 0),
            qty=int(ln.qty or 1),
        ))
    split_order(db, order)  # marketplace Phase 0: quote lines go to the platform vendor
    db.add(OrderStatusHistory(
        order_id=order.id, from_status="", to_status="pending",
        note=f"ثبت سفارش از پیش‌فاکتور {quote.quote_number}", actor_name="مشتری",
    ))
    redeem_code(
        db,
        code_id=applied_code_id,
        user_id=int(quote.user_id),
        order_id=order.id,
        quote_id=quote.id,
    )
    quote.status = "accepted"
    quote.accepted_at = now_utc()
    quote.converted_order_id = order.id
    consult = _consult(db, quote.consultation_id)
    if consult and not consult.converted_order_id:
        consult.converted_order_id = order.id
    notify_quote_customer_action(
        db, quote, "quote_accepted",
        f"تأیید پیش‌فاکتور {quote.quote_number}",
        f"سفارش #{order.id} ثبت شد و در انتظار پذیرش است.",
    )
    return order
