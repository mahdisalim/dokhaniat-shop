import json
import httpx  # noqa: F401 - tests patch outbound HTTP through app.main.httpx
import uuid
from app.roles import is_super_admin
from app.vendor_split import item_vendor, split_order
from app.cors import cors_kwargs
from app.internal_auth import install as install_internal_guard
from app.api_docs import docs_kwargs
from datetime import datetime, timedelta, timezone
from contextlib import asynccontextmanager
import logging
import threading
from fastapi import FastAPI, Depends, HTTPException, Response, Request
from pydantic import BaseModel
from fastapi.responses import HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import or_, String, cast
from sqlalchemy.orm import Session, joinedload
from app.db import get_db
from app.models import Cart, CartItem, Order, OrderItem, Address, WishlistItem, OrderStatusHistory
from app.schemas import CartItemIn, PackCartQtyIn, CartOut, CheckoutIn, OrderOut, OrderStatusPatch, AddressIn, AddressOut, AddressPatch, WishlistIn, WishlistOut
from app.security import get_auth_payload, require_admin
from app.config import settings
from app.branding import AFFILIATE_COOKIE_NAME, BRAND_NAME, ORDER_CODE_PREFIX
from app.guest.api import MAX_LINES, router as guest_router
from app.admin_ext import router as admin_ext_router, render_invoice_html
from app.tickets import router as tickets_router
from app.lifecycle import assert_transition, normalize, is_paid
from app.notify import notify_new_order, notify_order_status
from app.inventory_client import inventory_call, sync_inventory_after_transition
from app.catalog_client import available_of, fetch_hookah_ready_set
from app.cart_reconcile import acknowledge_items, cart_payload, reconcile_items, stock_error
from app.quote_inventory import transfer_hold_to_order
from app.quotes_api import router as quotes_router, checkout_from_quote
from app.quotes import validate_discount_code, redeem_code
from app.listing import filter_dates, page, csv_response, iso_tehran
from app import commerce
from app.addressing import normalize_mobile, normalize_postal, snapshot_fields, valid_mobile, valid_postal



log = logging.getLogger("orders")
_sweep_stop = threading.Event()


def _sweep_loop():
    from app.sweep_worker import expire_once, sweep_once
    while not _sweep_stop.wait(300):
        sweep_once()
        expire_once()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # #30: the quote-hold sweep normally runs in the separate orders-worker service.
    # The in-process thread stays only as a fallback for single-process/dev runs.
    if settings.quote_sweep_in_api:
        t = threading.Thread(target=_sweep_loop, name="quote-hold-sweep", daemon=True)
        t.start()
    yield
    _sweep_stop.set()


app = FastAPI(title=f"{BRAND_NAME} Orders Service", version="0.1.0", lifespan=lifespan, **docs_kwargs())
install_internal_guard(app)
from app import ratelimit as _rl
_rl.install_ip_context(app)
app.add_middleware(CORSMiddleware, **cors_kwargs())


@app.get("/internal/capabilities/delivery")
def delivery_capabilities():
    """The checkout service is authoritative for new seller-pickup orders."""
    return {"vendor_pickup_enabled": settings.vendor_pickup_enabled}


app.include_router(guest_router)
app.include_router(admin_ext_router)
app.include_router(quotes_router)
app.include_router(tickets_router)
from app.notify_admin import router as notify_admin_router  # noqa: E402
app.include_router(notify_admin_router)
from app.vendor_orders import internal_router as vendor_orders_internal, admin_router as _vo_admin, emit as emit_suborder, emit_for_order, kick_delivery  # noqa: E402
from app.vendor_orders import VendorStatusIn as _VoStatusIn, change_status as _vo_change_status  # noqa: E402


def _cascade_cancel_suborders(db, order, note: str, actor: str) -> None:
    """Admin cancels / rejects the whole order: open sub-orders of other vendors are cancelled too
    (their own stock is released or restocked by the sub-order transition; shipped ones are left alone)."""
    for vo in list(order.vendor_orders or []):
        if int(vo.vendor_id) == int(settings.platform_vendor_id) or (vo.status or "new") not in {"new", "pending", "accepted", "preparing", "awaiting_collection", "handover_failed", "packed"}:
            continue
        _vo_change_status(db, vo, _VoStatusIn(vendor_id=vo.vendor_id, status="cancelled", note=(note or "لغو سفارش توسط فروشگاه")[:500], actor=actor[:128]), actor_kind="ops")
from app.offers import line_product  # noqa: E402
app.include_router(vendor_orders_internal)
app.include_router(_vo_admin(require_admin))
# Phase 2b: platform hub (collections, receiving, shipments) + returns
from app.hub import router as _hub_router  # noqa: E402
from app.returns import router as returns_router, internal_router as returns_internal, admin_router as _returns_admin  # noqa: E402
app.include_router(_hub_router(require_admin))
app.include_router(returns_router)
app.include_router(returns_internal)
from app.settlement import router as settlement_router  # noqa: E402  (Phase 3b ledger feed; registers the flush hook)
app.include_router(settlement_router)
from app.club_internal import router as club_internal_router  # noqa: E402 (P1; guarded by internal token)
app.include_router(club_internal_router)
from app.b2b import router as b2b_router  # noqa: E402
from app.b2b_files import router as b2b_files_router  # noqa: E402
app.include_router(b2b_router)
app.include_router(b2b_files_router)
from app import wholesale_cart as WC  # noqa: E402
app.include_router(WC.router)
from app.seller_reviews import router as seller_reviews_router  # noqa: E402
app.include_router(seller_reviews_router)
app.include_router(_returns_admin(require_admin))

def _user_id(payload: dict) -> int:
    return int(payload["sub"])

def _get_or_create_cart(db: Session, user_id: int) -> Cart:
    return WC.get_cart(db, user_id)


def _cart_out(cart: Cart, changes=None) -> dict:
    return cart_payload(cart, changes)

def _reconcile_cart(db: Session, cart: Cart, *, commit: bool = True) -> tuple[Cart, list]:
    keep = list(cart.items or [])  # strong refs: transient per-line facts (_available, vendor) survive the re-query
    changes = reconcile_items(keep)
    if commit:
        db.commit()
        cart = db.query(Cart).options(joinedload(Cart.items)).filter(Cart.id == cart.id).first()
        cart._keep = keep
    return cart, changes

@app.get("/health")
def health():
    return {"status": "ok", "service": "orders"}

@app.get("/cart", response_model=CartOut)
def get_cart(db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload), channel: WC.Channel = "retail"):
    if channel == "wholesale":
        WC.enabled()
        uid = _user_id(payload)
        cart = WC.get_cart(db, uid, channel)
        db.commit()
        return WC.payload(db, cart, uid)
    cart, changes = _reconcile_cart(db, _get_or_create_cart(db, _user_id(payload)))
    return _cart_out(cart, changes)

@app.post("/cart/ack", response_model=CartOut)
def ack_cart(db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload), channel: WC.Channel = "retail"):
    if channel == "wholesale":
        WC.enabled()
        uid = _user_id(payload)
        cart = WC.get_cart(db, uid, channel, lock=True)
        for row in WC.payload(db, cart, uid)["items"]:
            if not row["unavailable"]:
                next(item for item in cart.items if item.id == row["id"]).seen_price_toman = row["unit_price_toman"]
        db.commit()
        return WC.payload(db, cart, uid)
    cart, _ = _reconcile_cart(db, _get_or_create_cart(db, _user_id(payload)), commit=False)
    acknowledge_items(list(cart.items or []))
    db.commit()
    cart = _get_or_create_cart(db, _user_id(payload))
    return _cart_out(cart, [])

@app.post("/cart/items", response_model=CartOut)
def add_to_cart(body: CartItemIn, db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload),
                channel: WC.Channel = "retail"):
    if channel == "wholesale":
        WC.enabled()
        uid = _user_id(payload)
        cart = WC.get_cart(db, uid, channel, lock=True)
        return WC.mutate(db, cart, uid, body.product_id, body.qty, body.offer_id)
    if body.qty > 100:
        raise HTTPException(422, "حداکثر تعداد برای افزودن به سبد ۱۰۰ است")
    product = line_product(body.product_id, body.offer_id)
    if not product:
        raise HTTPException(400, detail={"message_fa": "محصول پیدا نشد", "code": "product_not_found"})
    if product.get("offer_missing"):
        raise HTTPException(400, detail={"message_fa": "این پیشنهاد فروشنده در دسترس نیست", "code": "offer_not_found"})
    from app.offers import reject_non_retail
    reject_non_retail(product)
    from app.cart_reconcile import reject_if_call_for_price
    reject_if_call_for_price(product)
    avail = available_of(product)
    cart = _get_or_create_cart(db, _user_id(payload))
    existing = next((i for i in cart.items if i.product_id == body.product_id), None)
    # Phase 1: one line per product; choosing another seller replaces the line's offer.
    same_offer = existing is not None and (existing.offer_id or None) == (body.offer_id or None)
    new_qty = (existing.qty if same_offer else 0) + body.qty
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
        db.add(CartItem(
            cart_id=cart.id,
            product_id=product["id"],
            sku=product["sku"],
            name_fa=product["name_fa"],
            unit_price_toman=price,
            qty=body.qty,
            seen_price_toman=price,
            offer_id=body.offer_id or None,
        ))
    db.commit()
    cart, changes = _reconcile_cart(db, _get_or_create_cart(db, _user_id(payload)))
    return _cart_out(cart, changes)


@app.post("/hookah-ready-sets/{share_code}/cart")
def add_hookah_ready_set_to_cart(
    share_code: str,
    db: Session = Depends(get_db),
    payload: dict = Depends(get_auth_payload),
):
    """Add every set line using the normal retail cart path; nothing is reserved here."""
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

    results = []
    cart = None
    for item in slots[:MAX_LINES]:
        if not isinstance(item, dict):
            results.append({"slot": "", "ok": False, "detail": "قلم نامعتبر است"})
            continue
        try:
            body = CartItemIn(
                product_id=int(item["product_id"]),
                offer_id=int(item["offer_id"]) if item.get("offer_id") is not None else None,
                qty=int(item["qty"]),
            )
            slot = str(item.get("slot") or "")[:64]
        except (KeyError, TypeError, ValueError):
            results.append({"slot": str(item.get("slot") or "")[:64], "ok": False, "detail": "اطلاعات قلم نامعتبر است"})
            continue
        try:
            cart = add_to_cart(body, db, payload, "retail")
            results.append({"slot": slot, "product_id": body.product_id, "offer_id": body.offer_id, "qty": body.qty, "ok": True})
        except HTTPException as exc:
            db.rollback()
            results.append({
                "slot": slot, "product_id": body.product_id, "offer_id": body.offer_id,
                "qty": body.qty, "ok": False, "status_code": exc.status_code, "detail": exc.detail,
            })
        except Exception:
            db.rollback()
            log.exception("hookah ready-set cart line failed", extra={"product_id": body.product_id, "slot": slot})
            results.append({
                "slot": slot, "product_id": body.product_id, "offer_id": body.offer_id,
                "qty": body.qty, "ok": False, "status_code": 500,
                "detail": {"code": "cart_item_failed", "message_fa": "افزودن این قلم به سبد انجام نشد."},
            })
    return {"share_code": ready_set.get("share_code", share_code), "results": results, "cart": cart,
            "added_count": sum(1 for row in results if row.get("ok")),
            "failed_count": sum(1 for row in results if not row.get("ok"))}

@app.patch("/cart/items/{product_id}", response_model=CartOut)
def update_cart_item(product_id: int, body: PackCartQtyIn, db: Session = Depends(get_db),
                     payload: dict = Depends(get_auth_payload), channel: WC.Channel = "retail"):
    if channel == "wholesale":
        WC.enabled()
        uid = _user_id(payload)
        cart = WC.get_cart(db, uid, channel, lock=True)
        return WC.mutate(db, cart, uid, product_id, body.qty, replace_quantity=True)
    if body.qty > 100:
        raise HTTPException(422, "حداکثر تعداد برای سبد ۱۰۰ است")
    cart = _get_or_create_cart(db, _user_id(payload))
    existing = next((i for i in cart.items if i.product_id == product_id), None)
    if not existing:
        raise HTTPException(404, detail={"message_fa": "این کالا در سبد نیست", "code": "not_in_cart"})
    product = line_product(product_id, existing.offer_id)
    from app.cart_reconcile import reject_if_call_for_price
    reject_if_call_for_price(product)
    avail = available_of(product)
    qty = int(body.qty or 1)
    if avail < qty:
        raise stock_error(avail)
    existing.qty = qty
    existing.unavailable = False
    db.commit()
    cart, changes = _reconcile_cart(db, _get_or_create_cart(db, _user_id(payload)))
    return _cart_out(cart, changes)

@app.delete("/cart/items/{product_id}", response_model=CartOut)
def remove_cart_item(product_id: int, db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload),
                     channel: WC.Channel = "retail"):
    if channel == "wholesale":
        WC.enabled()
        uid = _user_id(payload)
        cart = WC.get_cart(db, uid, channel, lock=True)
        for item in list(cart.items):
            if item.product_id == product_id:
                db.delete(item)
        db.commit()
        return WC.payload(db, cart, uid)
    cart = _get_or_create_cart(db, _user_id(payload))
    for item in list(cart.items):
        if item.product_id == product_id:
            db.delete(item)
    db.commit()
    cart, changes = _reconcile_cart(db, _get_or_create_cart(db, _user_id(payload)))
    return _cart_out(cart, changes)

def _cart_groups(cart) -> tuple[dict, dict]:
    """Live stock check per line + seller groups {vendor_id: {name, modes, subtotal, items}}."""
    line_vendor: dict[int, tuple[int, int | None]] = {}
    groups: dict[int, dict] = {}
    for i in cart.items:
        product = line_product(i.product_id, getattr(i, "offer_id", None))
        avail = available_of(product)
        if avail < int(i.qty or 0):
            raise stock_error(avail)
        line_vendor[i.product_id] = item_vendor(product)
        vid = line_vendor[i.product_id][0]
        g = groups.setdefault(vid, {"name": "", "modes": None, "subtotal": 0, "items": []})
        if product and product.get("vendor_name_fa"):
            g["name"] = product["vendor_name_fa"]
        modes = (product or {}).get("fulfillment_modes") or (["platform_warehouse"] if vid == settings.platform_vendor_id else [])
        g["modes"] = modes if g["modes"] is None else ([m for m in g["modes"] if m in modes] or g["modes"])
        g["subtotal"] += int(i.unit_price_toman or 0) * int(i.qty or 0)
        g["items"].append({"product_id": i.product_id, "offer_id": line_vendor[i.product_id][1], "name_fa": i.name_fa,
                           "qty": int(i.qty or 0), "unit_price_toman": int(i.unit_price_toman or 0),
                           "member_price_toman": (product or {}).get("member_price_toman"),
                           "category_id": (product or {}).get("category_id")})
    for g in groups.values():
        g["modes"] = g["modes"] or []
    return line_vendor, groups


def _club_quote_items(groups: dict, pack_rows: dict | None = None) -> list[dict]:
    pack_rows = pack_rows or {}
    rows = []
    for vendor_id, group in groups.items():
        for item in group.get("items", []):
            pack = pack_rows.get(int(item.get("product_id") or 0), {})
            rows.append({"product_id": int(item["product_id"]), "offer_id": item.get("offer_id"),
                "vendor_id": int(vendor_id), "qty": int(item.get("qty") or 1),
                "unit_price_toman": int(pack.get("unit_price_toman", item.get("unit_price_toman", 0)) or 0),
                "member_price_toman": item.get("member_price_toman", pack.get("member_price_toman")),
                "category_id": item.get("category_id", pack.get("category_id"))})
    return rows


def _apply_club_line_prices(groups: dict, pack_rows: dict, channel: str, club_quote: dict) -> tuple[dict[int, int], dict[int, int], set[int]]:
    """Apply seller-funded prices/wholesale discounts to the actual order item lines."""
    member_prices = club_quote.get("member_prices_by_offer") or {}
    campaign_prices = club_quote.get("vendor_campaign_prices_by_offer") or {}
    seller_discounts = club_quote.get("vendor_discounts_pct") or {}
    lines: dict[int, int] = {}
    list_prices: dict[int, int] = {}
    member_applied: set[int] = set()
    for vendor_id, group in groups.items():
        pct = min(100, max(0, int(seller_discounts.get(str(vendor_id), seller_discounts.get(vendor_id, 0)) or 0)))
        subtotal = 0
        for item in group.get("items", []):
            product_id = int(item.get("product_id") or 0)
            offer_id = int(item.get("offer_id") or 0)
            pack = pack_rows.get(product_id, {})
            regular = max(0, int(pack.get("unit_price_toman", item.get("unit_price_toman", 0)) or 0))
            price = regular
            if channel == "retail" and offer_id:
                selected_member = None
                if club_quote.get("member"):
                    selected_member = member_prices.get(str(offer_id), member_prices.get(offer_id))
                    if selected_member is not None:
                        selected_member = int(selected_member)
                        if not 0 < selected_member < regular:
                            selected_member = None
                selected_campaign = campaign_prices.get(str(offer_id), campaign_prices.get(offer_id))
                if selected_campaign is not None:
                    selected_campaign = int(selected_campaign)
                    if not 0 <= selected_campaign < regular:
                        selected_campaign = None
                if selected_member is not None and (selected_campaign is None or selected_member <= selected_campaign):
                    price = selected_member
                    member_applied.add(product_id)
                elif selected_campaign is not None:
                    price = selected_campaign
            elif channel == "wholesale" and pct:
                price = regular * (100 - pct) // 100
            if product_id:
                lines[product_id] = price
                if price < regular:
                    list_prices[product_id] = regular
            item["unit_price_toman"] = price
            subtotal += price * max(0, int(item.get("qty") or 0))
            if pack:
                pack["unit_price_toman"] = price
        group["subtotal"] = subtotal
    return lines, list_prices, member_applied


def _apply_vendor_member_shipping(dplan: dict, club_quote: dict) -> int:
    eligible = {int(value) for value in (club_quote.get("vendor_free_shipping_vendor_ids") or [])}
    saved = 0
    for vendor_id in eligible:
        if dplan.get("chosen", {}).get(vendor_id) != "vendor_direct":
            continue
        fee = max(0, int((dplan.get("fees") or {}).get(vendor_id) or 0))
        if fee <= 0:
            continue
        saved += fee
        dplan["fees"][vendor_id] = 0
        if vendor_id in dplan.get("snapshots", {}):
            dplan["snapshots"][vendor_id]["fee_toman"] = 0
            dplan["snapshots"][vendor_id]["member_free_shipping"] = True
        for group in dplan.get("groups", []):
            if int(group.get("vendor_id") or 0) != vendor_id:
                continue
            group["member_free_shipping"] = True
            for option in group.get("options", []):
                if option.get("key") == dplan.get("chosen", {}).get(vendor_id):
                    option["fee_toman"] = 0
                    option["member_free_shipping"] = True
    dplan["vendor_shipping_toman"] = sum(max(0, int(value or 0)) for value in (dplan.get("fees") or {}).values())
    return saved


def _address_error(code: str, message_fa: str) -> None:
    raise HTTPException(422, detail={"code": code, "message_fa": message_fa})


def _validated_checkout_address(db: Session, uid: int, address_id: int | None, *, required: bool = True) -> Address | None:
    if not address_id:
        if required:
            _address_error("address_required", "برای ادامه، یک آدرس ذخیره‌شده انتخاب کنید.")
        return None
    try:
        aid = int(address_id)
    except (TypeError, ValueError):
        _address_error("address_invalid", "آدرس انتخاب‌شده معتبر نیست.")
    address = db.query(Address).filter(Address.id == aid, Address.user_id == uid).first()
    if not address:
        _address_error("address_invalid", "آدرس انتخاب‌شده متعلق به حساب شما نیست یا وجود ندارد.")
    if not valid_postal(address.postal_code):
        _address_error("postal_code_required", "کد پستی آدرس باید ۱۰ رقم باشد؛ ابتدا آن را ویرایش کنید.")
    if (not (address.full_name or "").strip() or not valid_mobile(address.phone)
            or not (address.city or "").strip() or not (address.line1 or "").strip()):
        _address_error("address_invalid", "اطلاعات گیرنده یا نشانی آدرس کامل نیست؛ ابتدا آن را ویرایش کنید.")
    return address


def _checkout_city(db: Session, uid: int, body) -> str:
    address = _validated_checkout_address(db, uid, getattr(body, "address_id", None), required=False)
    return (address.city or "") if address else ""


class DeliveryOptionsIn(BaseModel):
    channel: WC.Channel = "retail"
    address_id: int | None = None
    vendor_modes: dict[str, str] | None = None
    shipping_method: str | None = None
    discount_code: str | None = None


@app.post("/checkout/delivery-options")
def checkout_delivery_options(body: DeliveryOptionsIn, db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload)):
    """Phase 2b: per-seller delivery modes (price, ETA, terms, pickup point) + the exact totals."""
    from app import delivery_checkout as DC
    DC.reject_disabled_pickup(body.vendor_modes)
    uid = _user_id(payload)
    if body.channel == "wholesale":
        WC.enabled()
    cart = WC.get_cart(db, uid, body.channel) if body.channel == "wholesale" else _get_or_create_cart(db, uid)
    if not cart.items:
        return {"groups": [], "platform_parcel": {"needed": False}, "breakdown": None}
    pack_rows = {}
    if body.channel == "wholesale":
        _, pack_rows, groups = WC.validate_checkout(db, cart, uid)
    else:
        cart, _ = _reconcile_cart(db, cart, commit=True)
        _, groups = _cart_groups(cart)
    dplan = DC.plan(groups, _checkout_city(db, uid, body), {int(k): v for k, v in (body.vendor_modes or {}).items()})
    items_total = sum(g["subtotal"] for g in groups.values())
    code_amt = 0
    if (body.discount_code or "").strip():
        try:
            _, code_amt = validate_discount_code(db, body.discount_code.strip(), amount_after_manual=items_total, user_id=uid, channel=body.channel)
        except HTTPException:
            code_amt = 0
    cfg = commerce.load(db)
    discount_reason = ""
    try:
        base_breakdown = commerce.compute(cfg, items_total, code_amt, body.shipping_method,
                                          platform_parcel=dplan["platform_parcel"], vendor_shipping=dplan["vendor_shipping_toman"])
        from app import club_client
        preview_token = uuid.uuid4().hex
        club_quote = club_client.quote(user_id=uid, channel=body.channel, checkout_token=preview_token,
            subtotal_toman=items_total, platform_shipping_toman=base_breakdown["platform_shipping_toman"],
            groups=[{"vendor_id": int(g["vendor_id"]), "subtotal_toman": int(g["subtotal_toman"]),
                     "chosen_mode": g.get("chosen_mode"), "shipping_fee_toman": int(dplan["fees"].get(int(g["vendor_id"]), 0))}
                    for g in dplan["groups"]],
            items=_club_quote_items(groups, pack_rows))
        original_items = _club_quote_items(groups, pack_rows)
        line_prices, _, _ = _apply_club_line_prices(groups, pack_rows, body.channel, club_quote)
        if line_prices:
            items_total = sum(int(group.get("subtotal") or 0) for group in groups.values())
            dplan = DC.plan(groups, _checkout_city(db, uid, body), {int(k): v for k, v in (body.vendor_modes or {}).items()})
            base_breakdown = commerce.compute(cfg, items_total, code_amt, body.shipping_method,
                platform_parcel=dplan["platform_parcel"], vendor_shipping=dplan["vendor_shipping_toman"])
            if body.channel == "retail" and club_quote.get("member_prices_by_offer"):
                club_quote = club_client.quote(user_id=uid, channel=body.channel, checkout_token=preview_token,
                    subtotal_toman=items_total, platform_shipping_toman=base_breakdown["platform_shipping_toman"],
                    groups=[{"vendor_id": int(g["vendor_id"]), "subtotal_toman": int(g["subtotal_toman"]),
                             "chosen_mode": g.get("chosen_mode"), "shipping_fee_toman": int(dplan["fees"].get(int(g["vendor_id"]), 0))}
                            for g in dplan["groups"]], items=original_items)
            _apply_vendor_member_shipping(dplan, club_quote)
            if (body.discount_code or "").strip():
                try:
                    _, code_amt = validate_discount_code(db, body.discount_code.strip(), amount_after_manual=items_total, user_id=uid, channel=body.channel)
                except HTTPException:
                    code_amt = 0
            base_breakdown = commerce.compute(cfg, items_total, code_amt, body.shipping_method,
                platform_parcel=dplan["platform_parcel"], vendor_shipping=dplan["vendor_shipping_toman"])
        discount_total, discount_reason = commerce.resolve_checkout_discount(
            cfg, code_toman=code_amt, member_toman=int(club_quote.get("member_discount_toman") or 0))
        breakdown = commerce.compute(cfg, items_total, discount_total,
            body.shipping_method, platform_parcel=dplan["platform_parcel"], vendor_shipping=dplan["vendor_shipping_toman"],
            platform_shipping_discount_toman=int(club_quote.get("platform_shipping_discount_toman") or 0))
    except HTTPException as exc:
        detail = exc.detail if isinstance(exc.detail, dict) else {}
        if exc.status_code == 409 and detail.get("code") == "early_access_not_started":
            raise
        breakdown = None
    return {
        "groups": dplan["groups"],
        "platform_parcel": {"needed": dplan["platform_parcel"], "vendors": dplan["platform_vendors"],
                            "fee_toman": breakdown["platform_shipping_toman"] if breakdown else None,
                            "methods": commerce.public_view(cfg)["shipping"]["methods"] if dplan["platform_parcel"] else []},
        "breakdown": breakdown,
        "club": {"enabled": bool((club_quote if "club_quote" in locals() else {}).get("enabled")),
                 "member": bool((club_quote if "club_quote" in locals() else {}).get("member")),
                 "member_discount_toman": int((club_quote if "club_quote" in locals() else {}).get("member_discount_toman") or 0),
                 "vendor_campaign_discount_toman": int((club_quote if "club_quote" in locals() else {}).get("vendor_campaign_discount_toman") or 0),
                 "platform_shipping_discount_toman": int((club_quote if "club_quote" in locals() else {}).get("platform_shipping_discount_toman") or 0),
                 "points_estimate": int((club_quote if "club_quote" in locals() else {}).get("points_estimate") or 0),
                 "discount_selection_reason": discount_reason,
                 "unavailable": bool((club_quote if "club_quote" in locals() else {}).get("unavailable"))},
        "unavailable": dplan["unavailable"],
    }


@app.post("/checkout", response_model=OrderOut)
def checkout(body: CheckoutIn, request: Request, db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload)):
    from app import delivery_checkout as DC
    DC.reject_disabled_pickup(body.vendor_modes)
    uid = _user_id(payload)
    from app import club_client
    affiliate_code = club_client.resolve_affiliate(request.cookies.get(AFFILIATE_COOKIE_NAME), uid)
    # Never trust a client supplied address string: all order paths use the owner's saved record.
    address = _validated_checkout_address(db, uid, body.address_id, required=True)
    if body.channel == "wholesale":
        WC.enabled()
        if body.quote_id:
            raise HTTPException(422, "پیش‌فاکتور با سبد عمده قابل ترکیب نیست")
    if body.quote_id:
        from app.quotes import get_quote, require_customer_visible
        quote = get_quote(db, int(body.quote_id))
        require_customer_visible(quote, uid, is_super_admin(payload.get("role")))
        # Optional extra customer code (if not already locked on the quote).
        if body.discount_code and not quote.discount_code_str:
            from app.quotes import apply_code_to_quote
            apply_code_to_quote(db, quote, body.discount_code)
        order = checkout_from_quote(
            db, quote,
            address=address,
            shipping_method=getattr(body, "shipping_method", None) or "standard",
            buyer=body.buyer,
            affiliate_code=affiliate_code,
        )
        db.commit()
        try:
            club_snapshot = json.loads(order.club_snapshot_json or "{}")
            token = club_snapshot.get("checkout_token")
        except (TypeError, ValueError):
            token = None
        if token:
            from app import club_client
            club_client.bind(checkout_token=token, order_id=order.id,
                vendor_order_ids={str(vo.vendor_id): int(vo.id) for vo in (order.vendor_orders or [])})
        order = db.query(Order).options(joinedload(Order.items)).filter(Order.id == order.id).first()
        return order
    wholesale = body.channel == "wholesale"
    profile = None
    pack_rows = {}
    if wholesale:
        cart = WC.get_cart(db, uid, "wholesale", lock=True)
        if not cart.items:
            raise HTTPException(400, detail={"message_fa": "سبد خرید خالی است", "code": "cart_empty"})
        profile, pack_rows, groups = WC.validate_checkout(db, cart, uid)
        line_vendor = {pid: (row["vendor_id"], row["offer_id"]) for pid, row in pack_rows.items()}
    else:
        cart = _get_or_create_cart(db, uid)
        cart, _ = _reconcile_cart(db, cart, commit=True)
        if not cart.items:
            raise HTTPException(400, detail={"message_fa": "سبد خرید خالی است", "code": "cart_empty"})
        if any(getattr(i, "unavailable", False) for i in cart.items):
            raise HTTPException(400, detail={"message_fa": "سبد شامل کالای ناموجود است. ابتدا آن را حذف کنید.", "code": "checkout_blocked"})
        line_vendor, groups = _cart_groups(cart)
    # Phase 3a: 18+ confirmation (admin switch), restricted-category caps, commission rules snapshot
    cfg = commerce.load(db)
    if cfg.compliance.age_confirm_required and not body.age_confirmed:
        raise HTTPException(422, detail={"code": "age_confirm_required", "message_fa": "برای ثبت سفارش، تأیید کنید که بالای ۱۸ سال سن دارید."})
    from app import commission as CM
    crules = CM.check(db, [
        (i.product_id, line_vendor.get(i.product_id, item_vendor(None))[0],
         i.qty * pack_rows.get(i.product_id, {}).get("units_per_pack", 1)) for i in cart.items
    ], channel=body.channel)
    dplan = DC.plan(groups, _checkout_city(db, uid, body), {int(k): v for k, v in (getattr(body, "vendor_modes", None) or {}).items()})
    DC.require_complete(dplan)
    items_total = sum(g["subtotal"] for g in groups.values())
    code_id = None
    code_amt = 0
    raw_code = (body.discount_code or "").strip()
    if raw_code:
        row, code_amt = validate_discount_code(db, raw_code, amount_after_manual=items_total, user_id=uid, channel=body.channel)
        code_id = row.id
    # #23: shipping fee + VAT + official invoice (all off by default -> total = items - discount)
    invoice = dict(body.buyer or {})
    if (profile and cfg.official_invoice.enabled and invoice.pop("use_profile_id", False) is True
            and invoice.get("buyer_type") == "company" and not invoice.get("national_id") and profile.national_id_enc):
        from app.b2b import cipher
        invoice["national_id"] = cipher().decrypt(profile.national_id_enc.encode()).decode()
    buyer = commerce.clean_buyer(cfg, commerce.BuyerInfo.model_validate(invoice) if invoice and
                                 (not wholesale or cfg.official_invoice.enabled) else None)
    business_snapshot = {}
    if profile:
        business_snapshot = {
            "business_name": profile.business_name, "company_name": profile.company_name,
            "address": profile.address, "city": profile.city, "postal_code": profile.postal_code,
            "entity_type": profile.entity_type, "profile_version": profile.profile_version,
            "registration_no": profile.registration_no, "economic_code": profile.economic_code,
            "national_id_last4": profile.national_id_last4,
        }
    base_breakdown = commerce.compute(cfg, items_total, code_amt, getattr(body, "shipping_method", None),
                                      platform_parcel=dplan["platform_parcel"], vendor_shipping=dplan["vendor_shipping_toman"])
    from app import club_client
    club_token = uuid.uuid4().hex
    quote_items = _club_quote_items(groups, pack_rows)
    club_quote = club_client.quote(user_id=uid, channel=body.channel, checkout_token=club_token,
        subtotal_toman=items_total, platform_shipping_toman=base_breakdown["platform_shipping_toman"],
        groups=[{"vendor_id": int(g["vendor_id"]), "subtotal_toman": int(g["subtotal_toman"]),
                 "chosen_mode": g.get("chosen_mode"), "shipping_fee_toman": int(dplan["fees"].get(int(g["vendor_id"]), 0))}
                for g in dplan["groups"]],
        items=quote_items)
    line_prices, list_prices, member_applied = _apply_club_line_prices(groups, pack_rows, body.channel, club_quote)
    items_total = sum(int(group.get("subtotal") or 0) for group in groups.values())
    dplan = DC.plan(groups, _checkout_city(db, uid, body), {int(k): v for k, v in (getattr(body, "vendor_modes", None) or {}).items()})
    DC.require_complete(dplan)
    if not wholesale and member_applied:
        base_breakdown = commerce.compute(cfg, items_total, code_amt, getattr(body, "shipping_method", None),
            platform_parcel=dplan["platform_parcel"], vendor_shipping=dplan["vendor_shipping_toman"])
        club_quote = club_client.quote(user_id=uid, channel=body.channel, checkout_token=club_token,
            subtotal_toman=items_total, platform_shipping_toman=base_breakdown["platform_shipping_toman"],
            groups=[{"vendor_id": int(g["vendor_id"]), "subtotal_toman": int(g["subtotal_toman"]),
                     "chosen_mode": g.get("chosen_mode"), "shipping_fee_toman": int(dplan["fees"].get(int(g["vendor_id"]), 0))}
                    for g in dplan["groups"]], items=quote_items)
    _apply_vendor_member_shipping(dplan, club_quote)
    if raw_code:
        row, code_amt = validate_discount_code(db, raw_code, amount_after_manual=items_total, user_id=uid, channel=body.channel)
        code_id = row.id
    base_breakdown = commerce.compute(cfg, items_total, code_amt, getattr(body, "shipping_method", None),
        platform_parcel=dplan["platform_parcel"], vendor_shipping=dplan["vendor_shipping_toman"])
    reservations = club_quote.get("reservations") or []
    reservation_ok = club_client.reserve(checkout_token=club_token, user_id=uid, reservations=reservations)
    if reservations and not reservation_ok:
        club_quote["platform_shipping_discount_toman"] = 0
        club_quote["reservations"] = []
        if isinstance(club_quote.get("snapshot"), dict):
            club_quote["snapshot"]["platform_shipping_discount_toman"] = 0
    club_snapshot = club_quote.get("snapshot") or {}
    if isinstance(club_snapshot, dict):
        club_snapshot["checkout_token"] = club_token
    discount_total, discount_reason = commerce.resolve_checkout_discount(
        cfg, code_toman=code_amt, member_toman=int(club_quote.get("member_discount_toman") or 0))
    applied_code_id = None if discount_reason == "member_discount_selected" else code_id
    if isinstance(club_snapshot, dict) and discount_reason:
        club_snapshot["discount_selection_reason"] = discount_reason
    breakdown = commerce.compute(cfg, items_total,
        discount_total, getattr(body, "shipping_method", None),
        platform_parcel=dplan["platform_parcel"], vendor_shipping=dplan["vendor_shipping_toman"],
        platform_shipping_discount_toman=int(club_quote.get("platform_shipping_discount_toman") or 0))
    code_amt = breakdown["discount_toman"]
    total = breakdown["total_toman"]
    order = Order(
        user_id=uid,
        affiliate_code=affiliate_code,
        channel=body.channel,
        business_snapshot_json=json.dumps(business_snapshot, ensure_ascii=False) if wholesale else "",
        status="pending",
        total_toman=total,
        **snapshot_fields(address),
        # Warranty text comes from admin/product data only (#12); empty until real terms exist.
        warranty_note="",
        shipping_method=getattr(body, "shipping_method", None) or "standard",
        discount_code_id=applied_code_id,
        discount_toman=code_amt,
        club_shipping_discount_toman=int(breakdown.get("platform_shipping_discount_toman") or 0),
        club_snapshot_json=json.dumps(club_snapshot, ensure_ascii=False),
    )
    now = datetime.now(timezone.utc)
    if settings.unpaid_order_ttl_minutes > 0:
        order.payment_expires_at = now + timedelta(minutes=int(settings.unpaid_order_ttl_minutes))
    if body.age_confirmed:
        order.age_confirmed_at = now
    commerce.apply_to_order(order, breakdown, buyer)
    db.add(order)
    db.flush()
    for i in cart.items:
        pack = pack_rows.get(i.product_id, {})
        db.add(OrderItem(
            order_id=order.id,
            product_id=i.product_id,
            sku=i.sku,
            name_fa=i.name_fa,
            unit_price_toman=line_prices.get(i.product_id, pack.get("unit_price_toman", i.unit_price_toman)),
            qty=i.qty,
            channel=body.channel,
            pack_unit=pack.get("pack_unit", "piece"),
            units_per_pack=pack.get("units_per_pack", 1),
            vendor_id=line_vendor.get(i.product_id, item_vendor(None))[0],
            offer_id=line_vendor.get(i.product_id, item_vendor(None))[1],
            category_id=next((int(row["category_id"]) for group in groups.values()
                              for row in group.get("items", [])
                              if int(row.get("product_id") or 0) == int(i.product_id)
                              and row.get("category_id") is not None), None),
            list_unit_price_toman=list_prices.get(i.product_id),
            member_price_applied=i.product_id in member_applied,
        ))
    vendor_names = {vid: g["name"] for vid, g in groups.items() if g.get("name")}
    vos = split_order(db, order, modes=dplan["chosen"], names=vendor_names, fees=dplan["fees"], delivery=dplan["snapshots"])
    CM.apply(db, order, crules, fees=cfg.platform_fees)
    for vo in vos:
        emit_suborder(db, vo)
    for i in list(cart.items):
        db.delete(i)
    db.add(OrderStatusHistory(
        order_id=order.id, from_status="", to_status="pending",
        note="ثبت سفارش", actor_name="مشتری",
    ))
    redeem_code(db, code_id=applied_code_id, user_id=uid, order_id=order.id, quote_id=None)
    # Admin "new order" alert fires from mark_paid, not here (#13).
    db.commit()
    club_client.bind(checkout_token=club_token, order_id=order.id,
                     vendor_order_ids={str(vo.vendor_id): int(vo.id) for vo in vos})
    kick_delivery()
    order = db.query(Order).options(joinedload(Order.items)).filter(Order.id == order.id).first()
    return order

@app.get("/orders/mine", response_model=list[OrderOut])
def my_orders(db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload)):
    return (
        db.query(Order).options(joinedload(Order.items))
        .filter(Order.user_id == _user_id(payload))
        .order_by(Order.id.desc())
        .all()
    )

@app.get("/orders/{order_id}", response_model=OrderOut)
def get_order(order_id: int, db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload)):
    order = db.query(Order).options(joinedload(Order.items)).filter(Order.id == order_id).first()
    if not order:
        raise HTTPException(404)
    if order.user_id != _user_id(payload) and not is_super_admin(payload.get("role")):
        raise HTTPException(403)
    return order

def _owned_order(order_id: int, db: Session, payload: dict) -> Order:
    order = db.query(Order).options(joinedload(Order.items)).filter(Order.id == order_id).first()
    if not order:
        raise HTTPException(404)
    if order.user_id != _user_id(payload) and not is_super_admin(payload.get("role")):
        raise HTTPException(403)
    return order

@app.get("/orders/{order_id}/delivery")
def my_order_delivery(order_id: int, db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload)):
    """Phase 2b: per sub-order delivery mode, timeline, tracking (one link per parcel), ETA and terms."""
    from app.vendor_orders import snapshot as _vo_snapshot
    order = _owned_order(order_id, db, payload)
    keep = ("id", "vendor_id", "vendor_name_fa", "status", "status_fa", "fulfillment_mode", "fulfillment_mode_fa",
            "subtotal_toman", "shipping_toman", "tracking_code", "tracking_url", "carrier_fa", "delivery", "eta_days_min",
            "eta_days_max", "delivered_at", "handover", "shipment", "timeline", "platform_mode", "status_note",
            "shipping_method")
    return {"order_id": order.id, "platform_shipping_toman": int(order.platform_shipping_toman or 0),
            "suborders": [{k: v for k, v in _vo_snapshot(vo).items() if k in keep} for vo in (order.vendor_orders or [])]}


@app.get("/orders/{order_id}/history")
def my_order_history(order_id: int, db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload)):
    order = _owned_order(order_id, db, payload)
    rows = (
        db.query(OrderStatusHistory)
        .filter(OrderStatusHistory.order_id == order.id)
        .order_by(OrderStatusHistory.id.asc())
        .all()
    )
    return [
        {
            "id": r.id, "from_status": r.from_status, "to_status": r.to_status,
            "note": r.note, "actor_user_id": r.actor_user_id,
            "actor_name": getattr(r, "actor_name", "") or "",
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]

@app.get("/orders/{order_id}/invoice.html", response_class=HTMLResponse)
def my_order_invoice(order_id: int, db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload)):
    order = _owned_order(order_id, db, payload)
    return HTMLResponse(render_invoice_html(order))

def _admin_orders_query(db: Session, q: str | None, status: str | None, date_from: str | None, date_to: str | None,
                        channel: WC.Channel | None = None):
    query = db.query(Order)
    query = filter_dates(query, Order.created_at, date_from, date_to)
    if channel:
        query = query.filter(Order.channel == channel)
    if status:
        query = query.filter(Order.status == normalize(status))
    if q and q.strip():
        term = q.strip()
        like = f"%{term}%"
        clauses = [Order.tracking_code.ilike(like), Order.shipping_address.ilike(like), Order.warranty_note.ilike(like)]
        if term.isdigit():
            clauses.append(Order.id == int(term))
            clauses.append(Order.user_id == int(term))
        else:
            clauses.append(cast(Order.id, String).ilike(like))
        query = query.filter(or_(*clauses))
    return query


@app.get("/admin/orders", response_model=list[OrderOut])
def admin_orders(
    response: Response,
    q: str | None = None,
    status: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    channel: WC.Channel | None = None,
    before_id: int | None = None,
    limit: int | None = None,
    db: Session = Depends(get_db),
    _: dict = Depends(require_admin),
):
    """Newest first; #36 date filters + cursor paging (X-Total-Count / X-Next-Cursor headers)."""
    query = _admin_orders_query(db, q, status, date_from, date_to, channel).options(joinedload(Order.items))
    return page(query, Order.id, before_id=before_id, limit=limit, default_limit=200, response=response)


@app.get("/admin/orders/export.csv")
def admin_orders_export(
    q: str | None = None,
    status: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    channel: WC.Channel | None = None,
    db: Session = Depends(get_db),
    _: dict = Depends(require_admin),
):
    """#37: CSV (Excel-friendly, UTF-8 BOM) of the filtered orders for accounting."""
    from app.lifecycle import STATUS_FA
    rows = _admin_orders_query(db, q, status, date_from, date_to, channel).options(joinedload(Order.items)).order_by(Order.id.desc()).limit(20000).all()
    header = ["شماره سفارش", "تاریخ ثبت", "تاریخ پرداخت", "کاربر", "وضعیت", "تعداد اقلام", "جمع اقلام (تومان)",
              "تخفیف (تومان)", "هزینه ارسال (تومان)", "مالیات (تومان)", "مبلغ کل (تومان)", "روش ارسال", "کد رهگیری",
              "آدرس قدیمی", "تحویل‌گیرنده", "موبایل گیرنده", "استان", "شهر", "نشانی", "کد پستی"]
    def gen():
        for o in rows:
            items_total = sum(int(i.unit_price_toman) * int(i.qty) for i in o.items)
            yield [o.id, iso_tehran(o.created_at), iso_tehran(o.paid_at), o.user_id, STATUS_FA.get(normalize(o.status), o.status),
                   sum(int(i.qty) for i in o.items), items_total, int(o.discount_toman or 0),
                   int(getattr(o, "shipping_toman", 0) or 0), int(getattr(o, "vat_toman", 0) or 0), int(o.total_toman or 0),
                   o.shipping_method or "", o.tracking_code or "", (o.shipping_address or "").replace("\n", " "),
                   o.ship_name or "", o.ship_phone or "", o.ship_province or "", o.ship_city or "",
                   (o.ship_line1 or "").replace("\n", " "), o.ship_postal_code or ""]
    return csv_response("orders.csv", header, gen())


class BulkStatusIn(BaseModel):
    ids: list[int]
    status: str
    note: str | None = None
    actor_name: str | None = None


@app.post("/admin/orders/bulk-status")
def admin_orders_bulk_status(body: BulkStatusIn, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    """#37: apply one status change to many orders. Each order goes through the same lifecycle
    checks and inventory sync as a single change; failures are reported per order, not all-or-nothing."""
    ids = list(dict.fromkeys(int(i) for i in body.ids))[:200]
    if not ids:
        raise HTTPException(422, "هیچ سفارشی انتخاب نشده است")
    done, failed = [], []
    for oid in ids:
        try:
            admin_patch_order(oid, OrderStatusPatch(status=body.status, note=body.note or "", actor_name=body.actor_name), db, admin)
            done.append(oid)
        except HTTPException as e:
            db.rollback()
            d = e.detail
            failed.append({"id": oid, "error": d if isinstance(d, str) else (d.get("message") if isinstance(d, dict) else str(d))})
    return {"ok": done, "failed": failed}

@app.patch("/admin/orders/{order_id}", response_model=OrderOut)
def admin_patch_order(order_id: int, body: OrderStatusPatch, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    from app.models import OrderStatusHistory, AuditLog
    import json
    order = db.query(Order).options(joinedload(Order.items)).filter(Order.id == order_id).first()
    if not order:
        raise HTTPException(404)
    before = {"status": order.status, "tracking_code": order.tracking_code}
    tracking = body.tracking_code if body.tracking_code is not None else order.tracking_code
    hist = None
    if body.status and normalize(body.status) != normalize(order.status):
        dest = assert_transition(order.status, body.status, reason=body.note, tracking=tracking)
        actor_name = (body.actor_name or "").strip() or "ادمین"
        hist = OrderStatusHistory(
            order_id=order.id, from_status=normalize(order.status), to_status=dest,
            note=body.note or "", actor_user_id=int(admin["sub"]) if admin.get("sub") else None,
            actor_name=actor_name,
        )
        db.add(hist)
        try:
            sync_inventory_after_transition(order, dest, before["status"])
            if dest in {"cancelled", "rejected"}:
                _cascade_cancel_suborders(db, order, body.note or "", actor_name)
        except HTTPException:
            db.rollback()
            raise
        order.status = dest
    if body.tracking_code is not None:
        order.tracking_code = body.tracking_code
    db.add(AuditLog(
        actor_user_id=int(admin["sub"]) if admin.get("sub") else None,
        actor_email=str(admin.get("email") or admin.get("role") or ""),
        action="status_change", entity_type="order", entity_id=str(order_id),
        before_json=json.dumps(before), after_json=json.dumps({"status": order.status, "tracking_code": order.tracking_code}),
    ))
    db.commit()
    db.refresh(order)
    if hist is not None:
        notify_order_status(order, normalize(before["status"]), order.status, body.note or "", hist.id)
    return order

class AdminAlertIn(BaseModel):
    kind: str
    title: str
    body: str = ""
    entity_type: str = "notification"
    entity_id: str = ""
    dedupe_minutes: int = 30


@app.post("/internal/admin-alert")
def internal_admin_alert(body: AdminAlertIn, db: Session = Depends(get_db)):
    """Bell-only admin alert from another service (e.g. notifications: OTP email permanently failed).
    The same kind is raised at most once per dedupe window so an outage does not flood the bell."""
    from datetime import timedelta
    from app.models import AdminNotification
    kind = body.kind.strip()[:32] or "system"
    since = datetime.now(timezone.utc) - timedelta(minutes=max(0, body.dedupe_minutes))
    if body.dedupe_minutes > 0 and db.query(AdminNotification).filter(
            AdminNotification.kind == kind, AdminNotification.created_at >= since).first():
        return {"ok": True, "deduped": True}
    row = AdminNotification(kind=kind, title=body.title.strip()[:255], body=body.body[:2000],
                            entity_type=body.entity_type[:64], entity_id=str(body.entity_id)[:64])
    db.add(row)
    db.commit()
    return {"ok": True, "id": row.id}


@app.get("/internal/platform-fees")
def internal_platform_fees(db: Session = Depends(get_db)):
    """Phase 3a: fixed per-sub-order service fees the seller pays for platform delivery modes (vendor panel)."""
    f = commerce.load(db).platform_fees
    return {"basis": "fixed_per_suborder", "platform_warehouse_toman": f.platform_warehouse_toman,
            "platform_fulfilment_toman": f.platform_fulfilment_toman,
            "note_fa": "کارمزد خدمات پلتفرم مبلغی ثابت به ازای هر سفارش است، نه درصدی از فروش."}


@app.get("/internal/orders/{order_id}/payable")
def internal_order_payable(order_id: int, db: Session = Depends(get_db)):
    """Phase 3a: what the payments service needs before starting / verifying a payment."""
    order = db.query(Order).filter(Order.id == order_id).first()
    if not order:
        raise HTTPException(404)
    now = datetime.now(timezone.utc)
    exp = order.payment_expires_at
    if exp is not None and exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    reason = ""
    if order.paid_at:
        reason = "paid"
    elif normalize(order.status) not in {"pending", "pending_payment"}:
        reason = "not_pending"
    elif exp is not None and exp <= now:
        reason = "expired"
    return {"id": order.id, "user_id": order.user_id, "total_toman": int(order.total_toman or 0), "status": order.status,
            "paid_at": order.paid_at.isoformat() if order.paid_at else None,
            "payment_expires_at": exp.isoformat() if exp else None, "payable": reason == "", "reason": reason}


@app.get("/internal/payments-recon")
def internal_payments_recon(date_from: str, date_to: str, db: Session = Depends(get_db)):
    """Phase 3a: orders marked paid in [date_from, date_to) (UTC ISO) for the daily reconciliation."""
    try:
        a = datetime.fromisoformat(date_from)
        b = datetime.fromisoformat(date_to)
    except ValueError:
        raise HTTPException(422, "تاریخ نامعتبر است")
    rows = db.query(Order).filter(Order.paid_at.isnot(None), Order.paid_at >= a, Order.paid_at < b).order_by(Order.id).limit(5000).all()
    return {"orders": [{"id": o.id, "total_toman": int(o.total_toman or 0), "status": o.status,
                        "paid_at": o.paid_at.isoformat()} for o in rows]}


@app.post("/internal/mark-paid/{order_id}", response_model=OrderOut)
def mark_paid(order_id: int, db: Session = Depends(get_db)):
    """Called by payments service after successful gateway callback."""
    order = db.query(Order).options(joinedload(Order.items)).filter(Order.id == order_id).first()
    if not order:
        raise HTTPException(404)
    if is_paid(order):
        return order
    if normalize(order.status) not in {"pending", "pending_payment"}:
        # Phase 3a: expired / cancelled before the money arrived → payments records it for a refund
        raise HTTPException(409, detail={"code": "order_not_payable", "status": order.status,
                                         "message_fa": "این سفارش دیگر قابل پرداخت نیست (لغو یا منقضی شده)."})
    # Hold stock as reserved (available drops; on-hand is committed at accept).
    # Reserved quotes transfer the existing hold so stock is not double-counted.
    transferred = False
    if getattr(order, "quote_id", None):
        from app.quotes import get_quote
        try:
            quote = get_quote(db, int(order.quote_id))
        except HTTPException:
            quote = None
        if quote and getattr(quote, "reserve_inventory", False):
            result = transfer_hold_to_order(quote, order.id)
            transferred = bool(result.get("held"))
    if not transferred:
        inventory_call("reserve", order)
    # Payment is recorded on paid_at; fulfillment stays pending until an admin accepts.
    order.paid_at = datetime.now(timezone.utc)
    order.status = normalize(order.status)
    if not order.tracking_code:
        order.tracking_code = f"{ORDER_CODE_PREFIX}-{order.id:06d}"
    # #13: the admin bell rings only once the order is actually paid.
    notify_new_order(db, order)
    # Phase 1: vendors see the sub-order as paid (and may accept it); the vendor service notifies them.
    emit_for_order(db, order.id)
    db.commit()
    kick_delivery()
    db.refresh(order)
    return order


# ---- Round3 addresses / wishlist / admin sales ----
@app.get("/addresses", response_model=list[AddressOut])
def list_addresses(db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload)):
    return db.query(Address).filter(Address.user_id == _user_id(payload)).order_by(Address.id.desc()).all()

@app.post("/addresses", response_model=AddressOut)
def create_address(body: AddressIn, db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload)):
    uid = _user_id(payload)
    data = body.model_dump()
    data["full_name"] = str(data.get("full_name") or "").strip()
    data["phone"] = normalize_mobile(data.get("phone"))
    data["postal_code"] = normalize_postal(data.get("postal_code"))
    if not data["full_name"]:
        _address_error("address_invalid", "نام و نام خانوادگی تحویل‌گیرنده الزامی است.")
    if not valid_mobile(data["phone"]):
        _address_error("address_invalid", "شمارهٔ موبایل باید با ۰۹ شروع شود و ۱۱ رقم باشد.")
    if not valid_postal(data["postal_code"]):
        _address_error("postal_code_required", "کد پستی باید ۱۰ رقم باشد.")
    if not data["city"].strip() or not data["line1"].strip():
        _address_error("address_invalid", "شهر و نشانی کامل الزامی است.")
    if body.is_default:
        for a in db.query(Address).filter(Address.user_id == uid).all():
            a.is_default = False
    row = Address(user_id=uid, **data)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row

@app.patch("/addresses/{address_id}", response_model=AddressOut)
def patch_address(address_id: int, body: AddressPatch, db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload)):
    uid = _user_id(payload)
    row = db.query(Address).filter(Address.id == address_id, Address.user_id == uid).first()
    if not row:
        raise HTTPException(404)
    data = body.model_dump(exclude_unset=True)
    if "full_name" in data and not str(data["full_name"] or "").strip():
        _address_error("address_invalid", "نام و نام خانوادگی تحویل‌گیرنده الزامی است.")
    if "phone" in data:
        data["phone"] = normalize_mobile(data["phone"])
        if not valid_mobile(data["phone"]):
            _address_error("address_invalid", "شمارهٔ موبایل باید با ۰۹ شروع شود و ۱۱ رقم باشد.")
    if "postal_code" in data:
        data["postal_code"] = normalize_postal(data["postal_code"])
        if not valid_postal(data["postal_code"]):
            _address_error("postal_code_required", "کد پستی باید ۱۰ رقم باشد.")
    if data.get("is_default"):
        for a in db.query(Address).filter(Address.user_id == uid, Address.id != row.id).all():
            a.is_default = False
    for k, v in data.items():
        setattr(row, k, v)
    db.commit()
    db.refresh(row)
    return row

@app.delete("/addresses/{address_id}")
def delete_address(address_id: int, db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload)):
    uid = _user_id(payload)
    row = db.query(Address).filter(Address.id == address_id, Address.user_id == uid).first()
    if not row:
        raise HTTPException(404)
    db.delete(row)
    db.commit()
    return {"ok": True}

@app.get("/wishlist", response_model=list[WishlistOut])
def list_wishlist(db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload)):
    return db.query(WishlistItem).filter(WishlistItem.user_id == _user_id(payload)).order_by(WishlistItem.id.desc()).all()

@app.post("/wishlist", response_model=WishlistOut)
def add_wishlist(body: WishlistIn, db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload)):
    uid = _user_id(payload)
    existing = db.query(WishlistItem).filter(WishlistItem.user_id == uid, WishlistItem.product_id == body.product_id).first()
    if existing:
        return existing
    row = WishlistItem(user_id=uid, product_id=body.product_id)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row

@app.delete("/wishlist/{product_id}")
def remove_wishlist(product_id: int, db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload)):
    uid = _user_id(payload)
    row = db.query(WishlistItem).filter(WishlistItem.user_id == uid, WishlistItem.product_id == product_id).first()
    if row:
        db.delete(row)
        db.commit()
    return {"ok": True}

@app.get("/admin/stats")
def admin_order_stats(days: int = 14, channel: WC.Channel | None = None, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    from datetime import datetime, timedelta, timezone
    from collections import Counter
    from app.models import ConsultationRequest
    days = max(1, min(int(days or 14), 90))
    query = db.query(Order)
    orders = (query.filter(Order.channel == channel) if channel else query).all()
    paid_exact = [o for o in orders if is_paid(o)]
    fulfilled = [o for o in orders if normalize(o.status) in ("accepted", "preparing", "packing", "shipped", "delivered") or is_paid(o)]
    by_day = {}
    for o in fulfilled:
        key = o.created_at.strftime("%Y-%m-%d") if o.created_at else "unknown"
        by_day[key] = by_day.get(key, 0) + int(o.total_toman or 0)
    today = datetime.now(timezone.utc).date()
    series = []
    for i in range(days - 1, -1, -1):
        d = today - timedelta(days=i)
        key = d.strftime("%Y-%m-%d")
        series.append({"day": key, "total": int(by_day.get(key, 0))})
    consults = db.query(ConsultationRequest).all()
    return {
        "orders_total": len(orders),
        "orders_paid": len(paid_exact),
        "orders_pending_acceptance": sum(1 for o in orders if normalize(o.status) == "pending"),
        "revenue_toman": sum(int(o.total_toman or 0) for o in paid_exact),
        "revenue_pipeline_toman": sum(int(o.total_toman or 0) for o in fulfilled),
        "status_counts": dict(Counter(o.status or "unknown" for o in orders)),
        "days": days,
        "revenue_by_day": series,
        "consultations_total": len(consults),
        "consultations_by_status": dict(Counter((c.status or "new") for c in consults)),
        "recent": [
            {"id": o.id, "status": o.status, "total_toman": o.total_toman, "tracking_code": o.tracking_code}
            for o in sorted(orders, key=lambda x: x.id, reverse=True)[:10]
        ],
    }


@app.post("/internal/adopt-legacy-inventory")
def adopt_legacy_inventory(db: Session = Depends(get_db)):
    """One-time: convert paid-but-not-accepted orders from the old decrement-at-payment model."""
    orders = (
        db.query(Order).options(joinedload(Order.items))
        .filter(Order.paid_at.isnot(None))
        .all()
    )
    adopted = 0
    skipped = 0
    for order in orders:
        if normalize(order.status) != "pending":
            skipped += 1
            continue
        inventory_call("adopt-legacy-reserves", order)
        adopted += 1
    return {"ok": True, "adopted": adopted, "skipped": skipped}


# ---------- #23 commerce settings ----------
@app.get("/checkout-config")
def checkout_config(db: Session = Depends(get_db)):
    """Public: shipping methods, VAT and whether official invoices are offered."""
    return commerce.public_view(commerce.load(db))


@app.post("/checkout-quote")
def checkout_quote_preview(body: dict, db: Session = Depends(get_db)):
    """Public preview of the totals breakdown for a given items total / discount / method."""
    try:
        items_total = int(body.get("items_total_toman") or 0)
        discount = int(body.get("discount_toman") or 0)
    except (TypeError, ValueError):
        raise HTTPException(422, "مبلغ نامعتبر است")
    return commerce.compute(commerce.load(db), items_total, discount, body.get("shipping_method"))


@app.get("/admin/commerce-settings")
def admin_get_commerce(db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    return commerce.load(db).model_dump()


@app.put("/admin/commerce-settings")
def admin_put_commerce(body: commerce.CommerceSettings, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    from app.models import AuditLog
    before = commerce.load(db).model_dump_json()
    saved = commerce.save(db, body)
    db.add(AuditLog(
        actor_user_id=int(admin["sub"]) if admin.get("sub") else None,
        actor_email=str(admin.get("email") or admin.get("role") or ""),
        action="settings_change", entity_type="commerce_settings", entity_id="commerce",
        before_json=before, after_json=saved.model_dump_json(),
    ))
    db.commit()
    return saved.model_dump()

