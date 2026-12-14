"""Guest cart, saved packages, consultations."""
from __future__ import annotations
import json
import logging
import secrets
import string
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Response
from app import ratelimit
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, joinedload

from app.config import settings
from app.catalog_client import fetch_product, available_of, fetch_hookah_ready_set
from app.cart_reconcile import acknowledge_items, cart_payload, reconcile_items, stock_error
from app.schemas import CartQtyIn
from app.db import get_db
from app.models import (
    Cart, CartItem, GuestCart, GuestCartItem, SavedPackage, ConsultationRequest,
)
from app.security import get_auth_payload, require_admin, optional_auth
from app.wholesale_cart import get_cart
from app.guest.consult_types import public_types, validate_details, describe, label_for
import re as _re

_EMAIL_RE = _re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]{2,}$")

router = APIRouter(tags=["guest-packages-consult"])

MAX_LINES = 20
MAX_QTY = 100
GUEST_TTL_DAYS = 7


class GuestItemIn(BaseModel):
    product_id: int
    qty: int = 1
    offer_id: int | None = None


class PackageSaveIn(BaseModel):
    answers: dict = Field(default_factory=dict)
    packages: list = Field(default_factory=list)
    selected_tier: str = "standard"
    editable_items: list = Field(default_factory=list)
    total_toman: int = 0


class ConsultIn(BaseModel):
    contact_name: str = Field("", max_length=128)
    phone: str = Field(max_length=32)
    email: str = Field("", max_length=255)
    note_fa: str = Field("", max_length=2000)
    package_snapshot: dict = Field(default_factory=dict)
    preferred_visit_jalali: str | None = Field(None, max_length=32)
    honeypot: str = ""  # must stay empty
    # Round 6
    project_type: str | None = None  # default: smart_home when package attached, else general
    section_slug: str = Field("", max_length=128)
    details: dict = Field(default_factory=dict)


class ConsultAdminPatch(BaseModel):
    status: str | None = None
    assigned_admin_id: int | None = None
    convert_to_order: bool = False
    shipping_address: str = ""
    attach_user_id: int | None = None  # optional: bind existing customer
    lead_only: bool = False  # keep as lead without order; mark done


def _now():
    return datetime.now(timezone.utc)


def _share_code(n: int = 10) -> str:
    alphabet = string.ascii_lowercase + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(n))


def _guest_token(
    x_guest_token: str | None = Header(default=None, alias="X-Guest-Token"),
) -> str | None:
    return x_guest_token


def _get_or_create_guest(db: Session, token: str | None) -> GuestCart:
    if token:
        cart = (
            db.query(GuestCart)
            .options(joinedload(GuestCart.items))
            .filter(GuestCart.guest_token == token)
            .first()
        )
        if cart:
            cart.updated_at = _now()
            cart.expires_at = _now() + timedelta(days=GUEST_TTL_DAYS)
            db.commit()
            return cart
    ratelimit.hit("guest_cart", "ip", ratelimit.current_ip())  # #4
    token = str(uuid4())
    cart = GuestCart(
        guest_token=token,
        expires_at=_now() + timedelta(days=GUEST_TTL_DAYS),
    )
    db.add(cart)
    db.commit()
    db.refresh(cart)
    return (
        db.query(GuestCart)
        .options(joinedload(GuestCart.items))
        .filter(GuestCart.id == cart.id)
        .first()
    )


def _guest_out(cart: GuestCart, changes=None) -> dict:
    data = cart_payload(cart, changes or [])
    data["guest_token"] = cart.guest_token
    data["expires_at"] = cart.expires_at.isoformat() if cart.expires_at else None
    for i, raw in zip(data["items"], cart.items):
        i["line_toman"] = int(raw.unit_price_toman or 0) * int(raw.qty or 0)
    return data


def _reconcile_guest(db, cart, *, commit=True):
    keep = list(cart.items or [])  # strong refs: per-line facts (_available, vendor) survive the re-query
    changes = reconcile_items(keep)
    if commit:
        db.commit()
        cart = db.query(GuestCart).options(joinedload(GuestCart.items)).filter(GuestCart.id == cart.id).first()
        cart._keep = keep
    return cart, changes


def _fetch_product(product_id: int) -> dict:
    p = fetch_product(product_id)
    if not p:
        raise HTTPException(400, detail={"message_fa": "محصول پیدا نشد", "code": "product_not_found"})
    return p


def _is_call(product: dict) -> bool:
    return bool(product.get("price_on_request"))


@router.post("/guest/cart")
def create_or_get_guest_cart(
    db: Session = Depends(get_db),
    x_guest_token: str | None = Header(default=None, alias="X-Guest-Token"),
):
    return _guest_out(_get_or_create_guest(db, x_guest_token))


@router.get("/guest/cart")
def get_guest_cart(
    db: Session = Depends(get_db),
    x_guest_token: str | None = Header(default=None, alias="X-Guest-Token"),
):
    if not x_guest_token:
        raise HTTPException(400, "شناسهٔ سبد مهمان ارسال نشده است")
    cart = (
        db.query(GuestCart)
        .options(joinedload(GuestCart.items))
        .filter(GuestCart.guest_token == x_guest_token)
        .first()
    )
    if not cart:
        raise HTTPException(404, "سبد خرید مهمان پیدا نشد یا منقضی شده است")
    cart, changes = _reconcile_guest(db, cart)
    return _guest_out(cart, changes)



@router.post("/guest/cart/ack")
def ack_guest_cart(
    db: Session = Depends(get_db),
    x_guest_token: str | None = Header(default=None, alias="X-Guest-Token"),
):
    if not x_guest_token:
        raise HTTPException(400, "شناسهٔ سبد مهمان ارسال نشده است")
    cart = (
        db.query(GuestCart)
        .options(joinedload(GuestCart.items))
        .filter(GuestCart.guest_token == x_guest_token)
        .first()
    )
    if not cart:
        raise HTTPException(404, "سبد خرید مهمان پیدا نشد یا منقضی شده است")
    cart, _ = _reconcile_guest(db, cart, commit=False)
    acknowledge_items(list(cart.items or []))
    db.commit()
    cart = _get_or_create_guest(db, x_guest_token)
    return _guest_out(cart, [])


@router.patch("/guest/cart/items/{product_id}")
def guest_update_item(
    product_id: int,
    body: CartQtyIn,
    db: Session = Depends(get_db),
    x_guest_token: str | None = Header(default=None, alias="X-Guest-Token"),
):
    if not x_guest_token:
        raise HTTPException(400, "شناسهٔ سبد مهمان ارسال نشده است")
    cart = (
        db.query(GuestCart)
        .options(joinedload(GuestCart.items))
        .filter(GuestCart.guest_token == x_guest_token)
        .first()
    )
    if not cart:
        raise HTTPException(404)
    existing = next((i for i in cart.items if i.product_id == product_id), None)
    if not existing:
        raise HTTPException(404, detail={"message_fa": "این کالا در سبد نیست", "code": "not_in_cart"})
    product = _fetch_product(product_id)
    avail = available_of(product)
    if avail < int(body.qty or 1):
        raise stock_error(avail)
    existing.qty = int(body.qty or 1)
    existing.unavailable = False
    db.commit()
    cart, changes = _reconcile_guest(db, _get_or_create_guest(db, x_guest_token))
    return _guest_out(cart, changes)


@router.post("/guest/cart/items")
def guest_add_item(
    body: GuestItemIn,
    db: Session = Depends(get_db),
    x_guest_token: str | None = Header(default=None, alias="X-Guest-Token"),
):
    if body.qty < 1:
        raise HTTPException(400, "qty must be >= 1")
    cart = _get_or_create_guest(db, x_guest_token)
    if len(cart.items) >= MAX_LINES and not any(i.product_id == body.product_id for i in cart.items):
        raise HTTPException(400, f"max {MAX_LINES} lines")
    from app.offers import line_product
    product = line_product(body.product_id, body.offer_id)
    if not product:
        raise HTTPException(400, detail={"message_fa": "محصول پیدا نشد", "code": "product_not_found"})
    if product.get("offer_missing"):
        raise HTTPException(400, detail={"message_fa": "این پیشنهاد فروشنده در دسترس نیست", "code": "offer_not_found"})
    from app.offers import reject_non_retail
    reject_non_retail(product)
    from app.cart_reconcile import reject_if_call_for_price
    reject_if_call_for_price(product)
    existing = next((i for i in cart.items if i.product_id == body.product_id), None)
    same_offer = existing is not None and (existing.offer_id or None) == (body.offer_id or None)
    new_qty = (existing.qty if same_offer else 0) + body.qty
    total_qty = sum(i.qty for i in cart.items if i.product_id != body.product_id) + new_qty
    if total_qty > MAX_QTY:
        raise HTTPException(400, f"max total qty {MAX_QTY}")
    avail = available_of(product)
    if avail < new_qty:
        raise stock_error(avail)
    price = int(product["price_toman"])
    if existing:
        if not same_offer:
            existing.offer_id = body.offer_id or None
            existing.seen_price_toman = price
            existing.notice_json = ""
        existing.qty = new_qty
        existing.unit_price_toman = price
        existing.name_fa = product["name_fa"]
        existing.sku = product["sku"]
        existing.unavailable = False
        if existing.seen_price_toman is None:
            existing.seen_price_toman = price
    else:
        db.add(
            GuestCartItem(
                guest_cart_id=cart.id,
                product_id=product["id"],
                sku=product["sku"],
                name_fa=product["name_fa"],
                unit_price_toman=price,
                qty=body.qty,
                seen_price_toman=price,
                offer_id=body.offer_id or None,
            )
        )
    db.commit()
    cart, changes = _reconcile_guest(db, _get_or_create_guest(db, cart.guest_token))
    return _guest_out(cart, changes)


@router.post("/guest/hookah-ready-sets/{share_code}/cart")
def guest_add_hookah_ready_set(
    share_code: str,
    db: Session = Depends(get_db),
    x_guest_token: str | None = Header(default=None, alias="X-Guest-Token"),
):
    """Add each published set line through the usual guest retail-cart validation."""
    if not settings.feature_hookah_ready_sets:
        raise HTTPException(status_code=404, detail="Hookah ready sets are disabled")
    ready_set = fetch_hookah_ready_set(share_code)
    if not ready_set:
        raise HTTPException(status_code=404, detail="ست پیدا نشد")
    slots = ready_set.get("slots") if isinstance(ready_set, dict) else None
    if not isinstance(slots, list) or not slots:
        raise HTTPException(status_code=409, detail="ست قلم قابل افزودن ندارد")
    if len(slots) > MAX_LINES:
        raise HTTPException(status_code=409, detail="تعداد اقلام ست بیش از حد مجاز است")
    cart = _get_or_create_guest(db, x_guest_token)
    guest_token = cart.guest_token
    latest_cart = None
    results = []
    for item in slots:
        if not isinstance(item, dict):
            results.append({"slot": "", "ok": False, "detail": "قلم نامعتبر است"})
            continue
        try:
            body = GuestItemIn(
                product_id=int(item["product_id"]),
                offer_id=int(item["offer_id"]) if item.get("offer_id") is not None else None,
                qty=int(item["qty"]),
            )
            slot = str(item.get("slot") or "")[:64]
        except (KeyError, TypeError, ValueError):
            results.append({"slot": str(item.get("slot") or "")[:64], "ok": False, "detail": "اطلاعات قلم نامعتبر است"})
            continue
        try:
            latest_cart = guest_add_item(body, db, guest_token)
            guest_token = latest_cart.get("guest_token") or guest_token
            results.append({"slot": slot, "product_id": body.product_id, "offer_id": body.offer_id, "qty": body.qty, "ok": True})
        except HTTPException as exc:
            db.rollback()
            results.append({
                "slot": slot, "product_id": body.product_id, "offer_id": body.offer_id,
                "qty": body.qty, "ok": False, "status_code": exc.status_code, "detail": exc.detail,
            })
        except Exception:
            db.rollback()
            logging.getLogger("orders.guest").exception(
                "hookah ready-set guest cart line failed", extra={"product_id": body.product_id, "slot": slot}
            )
            results.append({
                "slot": slot, "product_id": body.product_id, "offer_id": body.offer_id,
                "qty": body.qty, "ok": False, "status_code": 500,
                "detail": {"code": "cart_item_failed", "message_fa": "افزودن این قلم به سبد انجام نشد."},
            })
    return {"share_code": ready_set.get("share_code", share_code), "guest_token": guest_token,
            "results": results, "cart": latest_cart,
            "added_count": sum(1 for row in results if row.get("ok")),
            "failed_count": sum(1 for row in results if not row.get("ok"))}


@router.delete("/guest/cart/items/{product_id}")
def guest_remove_item(
    product_id: int,
    db: Session = Depends(get_db),
    x_guest_token: str | None = Header(default=None, alias="X-Guest-Token"),
):
    if not x_guest_token:
        raise HTTPException(400, "شناسهٔ سبد مهمان ارسال نشده است")
    cart = (
        db.query(GuestCart)
        .options(joinedload(GuestCart.items))
        .filter(GuestCart.guest_token == x_guest_token)
        .first()
    )
    if not cart:
        raise HTTPException(404)
    for item in list(cart.items):
        if item.product_id == product_id:
            db.delete(item)
    db.commit()
    cart, changes = _reconcile_guest(db, _get_or_create_guest(db, x_guest_token))
    return _guest_out(cart, changes)


@router.post("/cart/merge-guest")
def merge_guest_cart(
    db: Session = Depends(get_db),
    payload: dict = Depends(get_auth_payload),
    x_guest_token: str | None = Header(default=None, alias="X-Guest-Token"),
):
    if not x_guest_token:
        raise HTTPException(400, "شناسهٔ سبد مهمان ارسال نشده است")
    gcart = (
        db.query(GuestCart)
        .options(joinedload(GuestCart.items))
        .filter(GuestCart.guest_token == x_guest_token)
        .first()
    )
    if not gcart:
        raise HTTPException(404, "سبد خرید مهمان پیدا نشد یا منقضی شده است")
    uid = int(payload["sub"])
    cart = get_cart(db, uid, lock=True)
    for gi in gcart.items:
        existing = next((i for i in cart.items if i.product_id == gi.product_id), None)
        if existing:
            if (existing.offer_id or None) != (gi.offer_id or None):
                existing.offer_id = gi.offer_id
                existing.qty = gi.qty
            else:
                existing.qty += gi.qty
            existing.unit_price_toman = gi.unit_price_toman
        else:
            db.add(
                CartItem(
                    cart_id=cart.id,
                    offer_id=gi.offer_id,
                    product_id=gi.product_id,
                    sku=gi.sku,
                    name_fa=gi.name_fa,
                    unit_price_toman=gi.unit_price_toman,
                    qty=gi.qty,
                    seen_price_toman=gi.unit_price_toman,
                    notice_json=getattr(gi, "notice_json", "") or "",
                    unavailable=bool(getattr(gi, "unavailable", False)),
                )
            )
    # invalidate guest
    db.delete(gcart)
    db.commit()
    cart = db.query(Cart).options(joinedload(Cart.items)).filter(
        Cart.user_realm == "customer", Cart.user_id == uid, Cart.channel == "retail"
    ).first()
    items = [
        {
            "product_id": i.product_id,
            "sku": i.sku,
            "name_fa": i.name_fa,
            "unit_price_toman": i.unit_price_toman,
            "qty": i.qty,
        }
        for i in cart.items
    ]
    return {
        "merged": True,
        "items": items,
        "total_toman": sum(i["unit_price_toman"] * i["qty"] for i in items),
    }


@router.post("/packages")
def save_package(
    body: PackageSaveIn,
    db: Session = Depends(get_db),
    x_guest_token: str | None = Header(default=None, alias="X-Guest-Token"),
    payload: dict | None = Depends(optional_auth),
):
    code = _share_code()
    while db.query(SavedPackage).filter(SavedPackage.share_code == code).first():
        code = _share_code()
    row = SavedPackage(
        share_code=code,
        user_id=int(payload["sub"]) if payload and payload.get("sub") else None,
        guest_token=x_guest_token,
        answers_json=json.dumps(body.answers, ensure_ascii=False),
        packages_json=json.dumps(body.packages, ensure_ascii=False),
        selected_tier=body.selected_tier,
        editable_items_json=json.dumps(body.editable_items, ensure_ascii=False),
        total_toman=body.total_toman,
        expires_at=_now() + timedelta(days=30),
    )
    db.add(row)
    db.commit()
    return {
        "share_code": code,
        "share_path": f"/builder/p/{code}",
        "total_toman": body.total_toman,
        "selected_tier": body.selected_tier,
    }


@router.get("/packages/{share_code}")
def get_package(share_code: str, db: Session = Depends(get_db)):
    row = db.query(SavedPackage).filter(SavedPackage.share_code == share_code).first()
    if not row:
        raise HTTPException(404)
    return {
        "share_code": row.share_code,
        "share_path": f"/builder/p/{row.share_code}",
        "answers": json.loads(row.answers_json or "{}"),
        "packages": json.loads(row.packages_json or "[]"),
        "selected_tier": row.selected_tier,
        "editable_items": json.loads(row.editable_items_json or "[]"),
        "total_toman": row.total_toman,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


@router.post("/packages/{share_code}/to-cart")
def package_to_cart(
    share_code: str,
    db: Session = Depends(get_db),
    x_guest_token: str | None = Header(default=None, alias="X-Guest-Token"),
    payload: dict | None = Depends(optional_auth),
):
    row = db.query(SavedPackage).filter(SavedPackage.share_code == share_code).first()
    if not row:
        raise HTTPException(404)
    items = json.loads(row.editable_items_json or "[]")
    if not items:
        # fall back to selected tier package items
        pkgs = json.loads(row.packages_json or "[]")
        chosen = next((p for p in pkgs if p.get("tier") == row.selected_tier), None) or (pkgs[0] if pkgs else None)
        items = (chosen or {}).get("items") or []

    added = []
    if payload and payload.get("sub"):
        uid = int(payload["sub"])
        cart = get_cart(db, uid, lock=True)
        for it in items:
            pid = int(it.get("product_id") or 0)
            if not pid:
                continue
            product = _fetch_product(pid)  # live price
            if _is_call(product):
                continue
            qty = int(it.get("qty") or 1)
            existing = next((i for i in cart.items if i.product_id == pid), None)
            if existing:
                existing.qty += qty
                existing.unit_price_toman = product["price_toman"]
            else:
                db.add(
                    CartItem(
                        cart_id=cart.id,
                        product_id=product["id"],
                        sku=product["sku"],
                        name_fa=product["name_fa"],
                        unit_price_toman=product["price_toman"],
                        qty=qty,
                    )
                )
            added.append(pid)
        db.commit()
        return {"ok": True, "target": "user_cart", "added_product_ids": added}

    # guest
    gcart = _get_or_create_guest(db, x_guest_token)
    for it in items:
        pid = int(it.get("product_id") or 0)
        if not pid:
            continue
        product = _fetch_product(pid)
        if _is_call(product):
            continue
        qty = int(it.get("qty") or 1)
        existing = next((i for i in gcart.items if i.product_id == pid), None)
        if existing:
            existing.qty += qty
            existing.unit_price_toman = product["price_toman"]
        else:
            if len(gcart.items) >= MAX_LINES:
                continue
            db.add(
                GuestCartItem(
                    guest_cart_id=gcart.id,
                    product_id=product["id"],
                    sku=product["sku"],
                    name_fa=product["name_fa"],
                    unit_price_toman=product["price_toman"],
                    qty=qty,
                )
            )
        added.append(pid)
    db.commit()
    return {"ok": True, "target": "guest_cart", "guest_token": gcart.guest_token, "added_product_ids": added}


def _normalize_phone(raw: str) -> str:
    """Iran phone → +989xxxxxxxxx. Raises ValueError."""
    DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
    s = (raw or "").translate(DIGITS)
    for ch in " -()":
        s = s.replace(ch, "")
    if s.startswith("0098"):
        s = "+98" + s[4:]
    elif s.startswith("98") and not s.startswith("+"):
        s = "+" + s
    elif s.startswith("09"):
        s = "+98" + s[1:]
    elif s.startswith("9") and len(s) == 10:
        s = "+98" + s
    if not (s.startswith("+989") and len(s) == 13 and s[1:].isdigit()):
        raise ValueError("invalid iranian mobile")
    return s


@router.post("/consultations")
def create_consultation(
    body: ConsultIn,
    db: Session = Depends(get_db),
    x_guest_token: str | None = Header(default=None, alias="X-Guest-Token"),
    payload: dict | None = Depends(optional_auth),
):
    if body.honeypot:
        return {"ok": True, "id": 0}  # silent drop bots
    if not payload or not payload.get("sub"):
        raise HTTPException(
            401,
            detail={"message_fa": "برای ثبت درخواست مشاوره باید وارد حساب شوید", "code": "login_required"},
        )
    ratelimit.hit("consult", "ip", ratelimit.current_ip())  # #4
    ratelimit.hit("consult", "user", str(payload.get("sub")))
    try:
        phone = _normalize_phone(body.phone)
    except ValueError:
        raise HTTPException(422, "شماره موبایل معتبر نیست")
    email = (body.email or "").strip()
    if email and not _EMAIL_RE.match(email):
        raise HTTPException(422, "ایمیل معتبر نیست")
    has_pkg = bool(body.package_snapshot)
    ptype = (body.project_type or ("smart_home" if has_pkg else "general")).strip()
    details, errs = validate_details(ptype, body.details, relaxed=has_pkg)
    if errs:
        raise HTTPException(422, {"message_fa": "لطفاً موارد مشخص‌شده را اصلاح کنید", "fields": errs})
    row = ConsultationRequest(
        user_id=int(payload["sub"]) if payload and payload.get("sub") else None,
        guest_token=x_guest_token,
        contact_name=body.contact_name or "",
        phone=phone,
        email=body.email or "",
        note_fa=body.note_fa or "",
        package_snapshot_json=json.dumps(body.package_snapshot, ensure_ascii=False),
        preferred_visit_jalali=body.preferred_visit_jalali,
        project_type=ptype,
        section_slug=(body.section_slug or "").strip()[:128],
        details_json=json.dumps(details, ensure_ascii=False),
        status="new",
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    try:
        from app.notify import notify_new_consultation
        notify_new_consultation(db, row)
        db.commit()
    except Exception:
        db.rollback()
        logging.getLogger("marketplace.orders").exception("consultation notification failed")
    return {"ok": True, "id": row.id, "status": row.status, "project_type": row.project_type}


@router.get("/consultations/types")
def consultation_types():
    return public_types()


def _consult_quotes(db: Session, consult_ids: list[int]) -> dict[int, list[dict]]:
    from app.models import Quote
    from app.quotes import expire_if_needed, STATUS_FA
    out: dict[int, list[dict]] = {i: [] for i in consult_ids}
    if not consult_ids:
        return out
    rows = db.query(Quote).filter(Quote.consultation_id.in_(consult_ids)).order_by(Quote.id.desc()).all()
    for q in rows:
        expire_if_needed(q)
        if q.status == "draft":
            continue
        out.setdefault(q.consultation_id, []).append({
            "id": q.id,
            "quote_number": q.quote_number,
            "version": q.version,
            "status": q.status,
            "status_fa": STATUS_FA.get(q.status, q.status),
            "converted_order_id": q.converted_order_id,
        })
    return out


def _consult_public(r: ConsultationRequest, quotes: list[dict] | None = None) -> dict:
    return {
        "id": r.id,
        "project_type": r.project_type or "general",
        "project_type_fa": label_for(r.project_type or "general"),
        "section_slug": r.section_slug or "",
        "details_fa": describe(r.project_type or "general", json.loads(r.details_json or "{}")),
        "contact_name": r.contact_name,
        "phone": r.phone,
        "email": r.email,
        "note_fa": r.note_fa,
        "status": r.status,
        "preferred_visit_jalali": r.preferred_visit_jalali,
        "converted_order_id": r.converted_order_id,
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "quotes": quotes or [],
    }


@router.get("/consultations/mine")
def my_consultations(db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload)):
    uid = int(payload["sub"])
    rows = (
        db.query(ConsultationRequest)
        .filter(ConsultationRequest.user_id == uid)
        .order_by(ConsultationRequest.created_at.desc())
        .limit(200)
        .all()
    )
    qmap = _consult_quotes(db, [r.id for r in rows])
    return [_consult_public(r, qmap.get(r.id) or []) for r in rows]



@router.get("/admin/consultations")
def admin_list_consultations(
    response: Response,
    status: str | None = None,
    project_type: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    before_id: int | None = None,
    limit: int | None = None,
    db: Session = Depends(get_db),
    _: dict = Depends(require_admin),
):
    """#36: date filters + cursor paging (X-Total-Count / X-Next-Cursor headers)."""
    from app.listing import filter_dates, page
    q = db.query(ConsultationRequest)
    q = filter_dates(q, ConsultationRequest.created_at, date_from, date_to)
    if status:
        q = q.filter(ConsultationRequest.status == status)
    if project_type:
        q = q.filter(ConsultationRequest.project_type == project_type)
    rows = page(q, ConsultationRequest.id, before_id=before_id, limit=limit, default_limit=200, response=response)
    qmap = _consult_quotes(db, [r.id for r in rows])
    return [
        {
            "project_type": r.project_type or "general",
            "project_type_fa": label_for(r.project_type or "general"),
            "section_slug": r.section_slug or "",
            "details": json.loads(r.details_json or "{}"),
            "details_fa": describe(r.project_type or "general", json.loads(r.details_json or "{}")),
            "id": r.id,
            "contact_name": r.contact_name,
            "phone": r.phone,
            "email": r.email,
            "note_fa": r.note_fa,
            "status": r.status,
            "preferred_visit_jalali": r.preferred_visit_jalali,
            "converted_order_id": r.converted_order_id,
            "assigned_admin_id": r.assigned_admin_id,
            "user_id": r.user_id,
            "guest_token": r.guest_token,
            "package_snapshot": json.loads(r.package_snapshot_json or "{}"),
            "created_at": r.created_at.isoformat() if r.created_at else None,
            "quotes": qmap.get(r.id) or [],
        }
        for r in rows
    ]


@router.patch("/admin/consultations/{consult_id}")
def admin_patch_consultation(
    consult_id: int,
    body: ConsultAdminPatch,
    db: Session = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    row = db.query(ConsultationRequest).filter(ConsultationRequest.id == consult_id).first()
    if not row:
        raise HTTPException(404)
    if body.status:
        if body.status not in ("new", "in_progress", "done", "cancelled"):
            raise HTTPException(400, "invalid status")
        row.status = body.status
    if body.assigned_admin_id is not None:
        row.assigned_admin_id = body.assigned_admin_id
    if body.lead_only:
        row.status = "done"
    if body.attach_user_id is not None:
        row.user_id = body.attach_user_id
    if body.convert_to_order:
        # Direct convert assigned guest orders to the admin actor; replaced by the quote builder.
        raise HTTPException(
            410,
            detail={
                "message_fa": "تبدیل مستقیم به سفارش حذف شده است. از پیش‌فاکتور استفاده کنید.",
                "code": "use_quote",
            },
        )
    row.updated_at = _now()
    db.commit()
    return {"ok": True, "id": row.id, "status": row.status, "converted_order_id": row.converted_order_id}
