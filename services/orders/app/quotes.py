"""Quote pricing, validity lock, and discount-code validation."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy.orm import Session, joinedload

from app.models import (
    ConsultationRequest,
    DiscountCode,
    DiscountRedemption,
    Quote,
    QuoteLine,
)
from app.branding import QUOTE_CODE_PREFIX

STATUS_FA = {
    "draft": "پیش‌نویس",
    "sent": "ارسال‌شده",
    "accepted": "تأییدشده",
    "changes_requested": "درخواست تغییر",
    "expired": "منقضی",
    "superseded": "نسخهٔ قدیمی",
    "rejected": "رد شده",
    "cancelled": "لغو شده",
}

VALIDITY_PRESETS_HOURS = {"24h": 24, "48h": 48, "3d": 72, "7d": 168}

ERR = {
    "invalid": "کد تخفیف نامعتبر است",
    "inactive": "این کد غیرفعال است",
    "not_started": "این کد هنوز فعال نشده است",
    "expired": "این کد منقضی شده است",
    "min_order": "حداقل مبلغ سفارش برای این کد رعایت نشده است",
    "limit_total": "سقف استفاده از این کد تمام شده است",
    "limit_user": "شما قبلاً از این کد به حد مجاز استفاده کرده‌اید",
    "wrong_user": "این کد مخصوص حساب دیگری است",
}


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def fa_error(message_fa: str, code: str, status: int = 400) -> HTTPException:
    return HTTPException(status, detail={"message_fa": message_fa, "code": code})


def apply_disc(base: int, kind: str | None, value: int | None) -> int:
    base = max(0, int(base or 0))
    value = max(0, int(value or 0))
    kind = (kind or "none").strip()
    if kind == "percent":
        disc = (base * min(value, 100)) // 100
    elif kind in ("amount", "fixed"):
        disc = value
    else:
        disc = 0
    return min(base, max(0, disc))


def line_gross(line: QuoteLine | dict) -> int:
    if isinstance(line, dict):
        price = int(line.get("unit_price_toman") or 0)
        qty = int(line.get("qty") or 0)
    else:
        price = int(line.unit_price_toman or 0)
        qty = int(line.qty or 0)
    return max(0, price) * max(0, qty)


def line_discount(line: QuoteLine | dict) -> int:
    g = line_gross(line)
    if isinstance(line, dict):
        return apply_disc(g, line.get("discount_kind"), line.get("discount_value"))
    return apply_disc(g, line.discount_kind, line.discount_value)


def line_net(line: QuoteLine | dict) -> int:
    return line_gross(line) - line_discount(line)


def expire_if_needed(quote: Quote) -> str:
    until = _aware(quote.valid_until)
    if quote.status in ("sent", "changes_requested") and until and until <= now_utc():
        quote.status = "expired"
    return quote.status


def quote_totals(quote: Quote, lines: list[QuoteLine] | None = None, *, recompute_code: bool = False) -> dict:
    rows = list(lines if lines is not None else (quote.lines or []))
    rows.sort(key=lambda x: (int(x.sort_order or 0), int(x.id or 0)))
    out_lines = []
    subtotal = 0
    for ln in rows:
        g = line_gross(ln)
        d = line_discount(ln)
        net = g - d
        subtotal += net
        out_lines.append({
            "id": ln.id,
            "kind": ln.kind,
            "product_id": ln.product_id,
            "sku": ln.sku,
            "name_fa": ln.name_fa,
            "unit_price_toman": int(ln.unit_price_toman or 0),
            "qty": int(ln.qty or 0),
            "discount_kind": ln.discount_kind or "none",
            "discount_value": int(ln.discount_value or 0),
            "discount_toman": d,
            "line_total_toman": net,
            "note": ln.note or "",
            "sort_order": int(ln.sort_order or 0),
        })
    manual = apply_disc(subtotal, quote.manual_discount_kind, quote.manual_discount_value)
    after_manual = subtotal - manual
    locked = expire_if_needed(quote) not in ("draft",) or quote.status != "draft"
    # After send, discounts are locked on the row. In draft, recompute if asked.
    if quote.status == "draft" and recompute_code:
        code_amt = 0
    else:
        code_amt = min(after_manual, max(0, int(quote.discount_code_amount or 0)))
    total = after_manual - code_amt
    return {
        "subtotal_toman": subtotal,
        "manual_discount_toman": manual,
        "discount_code_toman": code_amt,
        "total_toman": max(0, total),
        "lines": out_lines,
    }


def normalize_code(raw: str) -> str:
    return (raw or "").strip().upper().replace(" ", "")


def _code_usage(db: Session, code_id: int, user_id: int | None = None) -> tuple[int, int]:
    q = db.query(DiscountRedemption).filter(DiscountRedemption.code_id == code_id)
    total = q.count()
    user_n = 0
    if user_id is not None:
        user_n = q.filter(DiscountRedemption.user_id == user_id).count()
    return total, user_n


def validate_discount_code(
    db: Session,
    code_str: str,
    *,
    amount_after_manual: int,
    user_id: int | None,
    channel: str = "retail",
) -> tuple[DiscountCode, int]:
    """Return (code, computed_toman) or raise Persian HTTPException."""
    raw = normalize_code(code_str)
    if not raw:
        raise fa_error(ERR["invalid"], "discount_invalid")
    row = db.query(DiscountCode).filter(DiscountCode.code == raw).first()
    if not row:
        raise fa_error(ERR["invalid"], "discount_invalid")
    if not row.active:
        raise fa_error(ERR["inactive"], "discount_inactive")
    scope = getattr(row, "club_channel_scope", "all") or "all"
    if scope not in ("all", channel):
        channel_fa = "عمده" if scope == "wholesale" else "خرده"
        raise fa_error(f"این کد فقط برای سفارش {channel_fa} است", "discount_channel_mismatch")
    now = now_utc()
    vf, vu = _aware(row.valid_from), _aware(row.valid_until)
    if vf and now < vf:
        raise fa_error(ERR["not_started"], "discount_not_started")
    if vu and now > vu:
        raise fa_error(ERR["expired"], "discount_expired")
    if row.restrict_user_id is not None:
        if user_id is None or int(user_id) != int(row.restrict_user_id):
            raise fa_error(ERR["wrong_user"], "discount_wrong_user")
    base = max(0, int(amount_after_manual or 0))
    if row.min_order_toman is not None and base < int(row.min_order_toman):
        raise fa_error(ERR["min_order"], "discount_min_order")
    total_used, user_used = _code_usage(db, row.id, user_id)
    if row.usage_limit_total is not None and total_used >= int(row.usage_limit_total):
        raise fa_error(ERR["limit_total"], "discount_limit_total")
    if user_id is not None and row.usage_limit_per_user is not None and user_used >= int(row.usage_limit_per_user):
        raise fa_error(ERR["limit_user"], "discount_limit_user")
    if row.kind == "percent":
        amt = apply_disc(base, "percent", int(row.value or 0))
        if row.max_cap_toman is not None:
            amt = min(amt, max(0, int(row.max_cap_toman)))
    elif row.kind in ("fixed", "amount"):
        amt = apply_disc(base, "fixed", int(row.value or 0))
    else:
        raise fa_error(ERR["invalid"], "discount_invalid")
    amt = min(base, max(0, amt))
    return row, amt


def apply_code_to_quote(db: Session, quote: Quote, code_str: str) -> dict:
    expire_if_needed(quote)
    if quote.status not in ("draft", "sent", "changes_requested"):
        raise fa_error("در این وضعیت نمی‌توان کد تخفیف اعمال کرد", "quote_code_locked")
    totals = quote_totals(quote)
    row, amt = validate_discount_code(
        db, code_str, amount_after_manual=totals["subtotal_toman"] - totals["manual_discount_toman"],
        user_id=quote.user_id,
    )
    quote.discount_code_id = row.id
    quote.discount_code_str = row.code
    quote.discount_code_amount = amt
    return quote_totals(quote)


def clear_code_on_quote(quote: Quote) -> None:
    expire_if_needed(quote)
    if quote.status not in ("draft", "sent", "changes_requested"):
        raise fa_error("در این وضعیت نمی‌توان کد تخفیف را برداشت", "quote_code_locked")
    quote.discount_code_id = None
    quote.discount_code_str = ""
    quote.discount_code_amount = 0


def redeem_code(db: Session, *, code_id: int | None, user_id: int, order_id: int, quote_id: int | None) -> None:
    if not code_id:
        return
    db.add(DiscountRedemption(code_id=code_id, user_id=user_id, order_id=order_id, quote_id=quote_id))


def compute_validity(preset: str, custom_until: str | None) -> datetime:
    preset = (preset or "").strip()
    if preset == "custom":
        if not custom_until:
            raise fa_error("تاریخ اعتبار سفارشی لازم است", "validity_required")
        raw = custom_until.replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(raw)
        except ValueError:
            raise fa_error("تاریخ اعتبار نامعتبر است", "validity_invalid")
        dt = _aware(dt)
        if dt <= now_utc():
            raise fa_error("تاریخ اعتبار باید در آینده باشد", "validity_past")
        return dt
    if preset not in VALIDITY_PRESETS_HOURS:
        raise fa_error("مدت اعتبار نامعتبر است", "validity_invalid")
    return now_utc() + timedelta(hours=VALIDITY_PRESETS_HOURS[preset])


def get_quote(db: Session, quote_id: int) -> Quote:
    row = (
        db.query(Quote)
        .options(joinedload(Quote.lines))
        .filter(Quote.id == quote_id)
        .first()
    )
    if not row:
        raise HTTPException(404, detail={"message_fa": "پیش‌فاکتور پیدا نشد", "code": "not_found"})
    expire_if_needed(row)
    return row


def require_customer_visible(quote: Quote, user_id: int, is_admin: bool = False) -> None:
    if is_admin:
        return
    if int(quote.user_id) != int(user_id):
        raise HTTPException(404, detail={"message_fa": "پیش‌فاکتور پیدا نشد", "code": "not_found"})
    if quote.status == "draft":
        raise HTTPException(404, detail={"message_fa": "پیش‌فاکتور پیدا نشد", "code": "not_found"})


def require_consult_user(db: Session, consultation_id: int) -> ConsultationRequest:
    row = db.query(ConsultationRequest).filter(ConsultationRequest.id == consultation_id).first()
    if not row:
        raise fa_error("درخواست مشاوره پیدا نشد", "consult_not_found", 404)
    if not row.user_id:
        raise fa_error(
            "ابتدا مشتری را به این درخواست مشاوره وصل کنید. پیش‌فاکتور جدید بدون حساب کاربری ساخته نمی‌شود.",
            "consult_needs_user",
            400,
        )
    return row


def assign_quote_number(quote: Quote) -> None:
    if not quote.quote_number:
        quote.quote_number = f"{QUOTE_CODE_PREFIX}-{int(quote.id):06d}"


def public_quote(quote: Quote, consult: ConsultationRequest | None = None) -> dict:
    expire_if_needed(quote)
    totals = quote_totals(quote)
    until = _aware(quote.valid_until)
    now = now_utc()
    remaining = None
    if until and quote.status in ("sent", "changes_requested"):
        remaining = max(0, int((until - now).total_seconds()))
    return {
        "id": quote.id,
        "quote_number": quote.quote_number,
        "version": quote.version,
        "consultation_id": quote.consultation_id,
        "user_id": quote.user_id,
        "status": quote.status,
        "status_fa": STATUS_FA.get(quote.status, quote.status),
        "built_by_admin_id": quote.built_by_admin_id,
        "sent_by_admin_id": quote.sent_by_admin_id,
        "sent_at": quote.sent_at.isoformat() if quote.sent_at else None,
        "valid_until": until.isoformat() if until else None,
        "accepted_at": quote.accepted_at.isoformat() if quote.accepted_at else None,
        "seconds_remaining": remaining,
        "manual_discount_kind": quote.manual_discount_kind,
        "manual_discount_value": int(quote.manual_discount_value or 0),
        "manual_discount_reason": quote.manual_discount_reason or "",
        "discount_code": quote.discount_code_str or None,
        "discount_code_amount": int(quote.discount_code_amount or 0),
        "change_request_note": quote.change_request_note or "",
        "renewal_requested_at": quote.renewal_requested_at.isoformat() if quote.renewal_requested_at else None,
        "converted_order_id": quote.converted_order_id,
        "reserve_inventory": bool(getattr(quote, "reserve_inventory", False)),
        "created_at": quote.created_at.isoformat() if quote.created_at else None,
        "updated_at": quote.updated_at.isoformat() if quote.updated_at else None,
        **totals,
        "consultation": {
            "id": consult.id,
            "contact_name": consult.contact_name,
            "phone": consult.phone,
            "email": consult.email,
            "note_fa": consult.note_fa,
            "project_type": consult.project_type,
            "status": consult.status,
            "user_id": consult.user_id,
        } if consult else None,
    }


def copy_lines_for_revise(src: Quote, dest: Quote, *, refresh_prices: dict[int, dict] | None) -> None:
    """refresh_prices: product_id -> catalog dict with price_toman, sku, name_fa."""
    dest.lines = []
    for ln in sorted(src.lines or [], key=lambda x: (x.sort_order, x.id or 0)):
        price = int(ln.unit_price_toman or 0)
        sku, name = ln.sku, ln.name_fa
        if ln.kind == "product" and ln.product_id and refresh_prices and ln.product_id in refresh_prices:
            p = refresh_prices[ln.product_id]
            price = int(p.get("price_toman") or price)
            sku = p.get("sku") or sku
            name = p.get("name_fa") or name
        dest.lines.append(
            QuoteLine(
                kind=ln.kind,
                product_id=ln.product_id,
                sku=sku or "",
                name_fa=name or "",
                unit_price_toman=price,
                qty=int(ln.qty or 1),
                discount_kind=ln.discount_kind or "none",
                discount_value=int(ln.discount_value or 0),
                note=ln.note or "",
                sort_order=int(ln.sort_order or 0),
            )
        )


def assert_accept_ok(quote: Quote) -> None:
    expire_if_needed(quote)
    if quote.status == "expired":
        raise fa_error("اعتبار این پیش‌فاکتور به پایان رسیده است. درخواست تمدید دهید.", "quote_expired", 410)
    if quote.status != "sent":
        raise fa_error("این پیش‌فاکتور قابل تأیید نیست", "quote_not_acceptable")
    if quote.converted_order_id:
        raise fa_error("این پیش‌فاکتور قبلاً به سفارش تبدیل شده است", "quote_already_converted")
