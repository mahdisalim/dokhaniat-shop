"""Wholesale offers and carts. A cart quantity and tier price both refer to packs."""
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.b2b import buyer_profile, enabled, fail, reject_block
from app.b2b_models import WholesaleAccess
from app.catalog_client import fetch_product
from app.config import settings
from app.db import get_db
from app.internal_auth import internal_headers
from app.models import Cart, CartItem
from app.offers import fetch_offers
from app.security import optional_auth

router = APIRouter()
Channel = Literal["retail", "wholesale"]


def get_cart(db: Session, user_id: int, channel: Channel = "retail", *, lock: bool = False) -> Cart:
    query = select(Cart).where(Cart.user_realm == "customer", Cart.user_id == user_id, Cart.channel == channel)
    if lock:
        query = query.with_for_update()
    cart = db.scalar(query)
    if cart:
        return cart
    try:
        with db.begin_nested():
            cart = Cart(user_realm="customer", user_id=user_id, channel=channel)
            db.add(cart)
            db.flush()
    except IntegrityError:
        cart = db.scalar(query)
        if cart is None:
            raise
    return cart


def accesses(db: Session, profile) -> dict[int, str]:
    if not profile:
        return {}
    rows = db.execute(select(WholesaleAccess.vendor_id, WholesaleAccess.status).where(
        WholesaleAccess.profile_id == profile.id,
    ))
    return {vendor_id: status for vendor_id, status in rows}


def available_packs(offer: dict) -> int:
    available = offer.get("available")
    if available is None:
        available = offer.get("stock", 0) - offer.get("reserved", 0)
    return max(0, available) // max(1, offer["units_per_pack"])


def tier_price(offer: dict, qty: int) -> int:
    eligible = [row for row in (offer.get("tiers") or []) if row["min_qty"] <= qty]
    return int(max(eligible, key=lambda row: row["min_qty"])["price_toman"]) if eligible else 0


def validate_line(offer: dict | None, product_id: int, qty: int, approved: dict[int, str]) -> int:
    if not offer or offer["product_id"] != product_id:
        fail(422, "offer_not_wholesale", "پیشنهاد عمده در دسترس نیست")
    vendor_id = offer["vendor_id"]
    if approved.get(vendor_id) != "approved":
        fail(403, "wholesale_not_approved", "خرید عمده به تأیید همین فروشنده نیاز دارد", vendor_id=vendor_id)
    if offer.get("wholesale_suspended") or offer.get("vendor_status") != "active":
        fail(403, "vendor_wholesale_suspended", "عمده از این فروشنده فعلاً ممکن نیست", vendor_id=vendor_id)
    if not offer.get("is_active") or offer.get("sale_mode") not in ("wholesale", "both"):
        fail(422, "offer_not_wholesale", "پیشنهاد عمده در دسترس نیست", vendor_id=vendor_id)
    if type(qty) is not int or qty < 1:
        fail(422, "bad_pack_qty", "تعداد بسته باید عدد صحیح باشد", vendor_id=vendor_id)
    if qty < offer["min_order_qty"]:
        fail(422, "below_moq", "تعداد از حداقل خرید کمتر است", vendor_id=vendor_id, min_qty=offer["min_order_qty"])
    available = available_packs(offer)
    if qty > available:
        fail(422, "insufficient_stock", "موجودی بسته‌ها کافی نیست", vendor_id=vendor_id, available=available)
    price = tier_price(offer, qty)
    if price <= 0:
        fail(422, "bad_tiers", "قیمت عمده در دسترس نیست", vendor_id=vendor_id)
    return price


def load_offers(ids) -> dict[int, dict]:
    try:
        return fetch_offers(ids)
    except (httpx.HTTPError, HTTPException, ValueError):
        fail(503, "wholesale_service_unavailable", "در حال حاضر دسترسی به اطلاعات فروش عمده ممکن نیست")


def summarize(db: Session, cart: Cart, offers: dict[int, dict], profile) -> tuple[list[dict], dict[int, dict]]:
    allowed = accesses(db, profile)
    output = []
    groups = {}
    for item in cart.items:
        offer = offers.get(item.offer_id)
        price = 0
        problem = None
        try:
            if profile:
                reject_block(profile)
            price = validate_line(offer, item.product_id, item.qty, allowed)
        except HTTPException as error:
            problem = error.detail
        vendor_id = offer["vendor_id"] if offer else None
        old_price = item.seen_price_toman if price and item.seen_price_toman != price else None
        vendor_name = (offer.get("vendor") or {}).get("name_fa", "") if offer else ""
        output.append({
            "id": item.id, "product_id": item.product_id, "sku": item.sku, "name_fa": item.name_fa,
            "qty": item.qty, "unit_price_toman": price, "offer_id": item.offer_id, "vendor_id": vendor_id,
            "vendor_name_fa": vendor_name, "unavailable": problem is not None, "problem": problem,
            "member_price_toman": offer.get("member_price_toman") if offer else None,
            "pack_unit": offer["pack_unit"] if offer else "piece", "units_per_pack": offer["units_per_pack"] if offer else 1,
            "min_order_qty": offer["min_order_qty"] if offer else 1, "old_price_toman": old_price,
            "available": available_packs(offer) if price else None,
        })
        if price and offer:
            group = groups.setdefault(vendor_id, {"name": vendor_name, "modes": None,
                "subtotal": 0, "items": [], "minimum": offer.get("wholesale_min_order_toman") or 0})
            modes = offer.get("fulfillment_modes") or []
            group["modes"] = modes if group["modes"] is None else [mode for mode in group["modes"] if mode in modes]
            group["subtotal"] += item.qty * price
            group["items"].append({"product_id": item.product_id, "offer_id": item.offer_id,
                "name_fa": item.name_fa, "qty": item.qty, "channel": "wholesale",
                "unit_price_toman": price, "member_price_toman": offer.get("member_price_toman"),
                "category_id": offer.get("category_id")})
    return output, groups


def payload(db: Session, cart: Cart, user_id: int) -> dict:
    offers = load_offers(item.offer_id for item in cart.items)
    rows, groups = summarize(db, cart, offers, buyer_profile(db, user_id))
    seller_totals = [{"vendor_id": vendor_id, "vendor_name_fa": group["name"],
                      "subtotal_toman": group["subtotal"], "minimum_toman": group["minimum"]}
                     for vendor_id, group in groups.items()]
    return {"id": cart.id, "user_id": user_id, "user_realm": "customer", "channel": "wholesale", "items": rows,
            "item_count": sum(row["qty"] for row in rows), "seller_totals": seller_totals,
            "total_toman": sum(group["subtotal"] for group in groups.values()),
            "checkout_blocked": any(row["unavailable"] for row in rows) or any(
                group["subtotal"] < group["minimum"] for group in groups.values()),
            "has_changes": any(row["old_price_toman"] is not None for row in rows)}


def mutate(db: Session, cart: Cart, user_id: int, product_id: int, qty: int,
           offer_id: int | None = None, *, replace_quantity: bool = False) -> dict:
    profile = buyer_profile(db, user_id, lock=True)
    if profile:
        reject_block(profile)
    current = next((line for line in cart.items if line.product_id == product_id), None)
    if replace_quantity:
        if current is None:
            fail(404, "not_in_cart", "این کالا در سبد نیست")
        offer_id = current.offer_id
    offer = load_offers([offer_id]).get(offer_id)
    combined = qty
    if current and current.offer_id == offer_id and not replace_quantity:
        combined += current.qty
    price = validate_line(offer, product_id, combined, accesses(db, profile))
    replacing = current is None or current.offer_id != offer_id
    if current is None:
        product = fetch_product(product_id)
        if not product:
            fail(404, "product_not_found", "کالا پیدا نشد")
        current = CartItem(cart=cart, product_id=product_id, sku=product["sku"], name_fa=product["name_fa"])
        db.add(current)
    current.offer_id, current.qty, current.unit_price_toman = offer_id, combined, price
    if replacing or current.seen_price_toman is None:
        current.seen_price_toman = price
    db.commit()
    return payload(db, cart, user_id)


def validate_checkout(db: Session, cart: Cart, user_id: int):
    profile = buyer_profile(db, user_id, lock=True)
    if not profile:
        fail(403, "wholesale_not_approved", "خرید عمده به تأیید هر فروشنده نیاز دارد")
    reject_block(profile)
    offers = load_offers(item.offer_id for item in cart.items)
    rows, groups = summarize(db, cart, offers, profile)
    for row in rows:
        if row["problem"]:
            problem = row["problem"]
            status = 403 if problem["code"] in ("wholesale_not_approved", "vendor_wholesale_suspended") else 422
            raise HTTPException(status, problem)
    for vendor_id, group in groups.items():
        if group["subtotal"] < group["minimum"]:
            fail(422, "seller_min_order", "مبلغ سفارش از حداقل خرید این فروشنده کمتر است", vendor_id=vendor_id,
                 minimum_toman=group["minimum"])
    return profile, {row["product_id"]: row for row in rows}, groups


@router.get("/wholesale/offers", dependencies=[Depends(enabled)])
def public_offers(product_id: Annotated[int, Query(gt=0)], db: Session = Depends(get_db),
                  auth: dict | None = Depends(optional_auth)):
    profile = buyer_profile(db, int(auth["sub"])) if auth else None
    blocked = bool(profile and profile.blocked_by_admin)
    relationships = {row.vendor_id: row for row in db.scalars(select(WholesaleAccess).where(
        WholesaleAccess.profile_id == profile.id,
    ))} if profile else {}
    try:
        response = httpx.get(settings.catalog_service_url.rstrip("/") + "/internal/wholesale/offers",
                             params={"product_ids": product_id}, headers=internal_headers(), timeout=4)
        response.raise_for_status()
        offers = response.json()
    except (httpx.HTTPError, ValueError):
        fail(503, "wholesale_service_unavailable", "در حال حاضر دسترسی به اطلاعات فروش عمده ممکن نیست")
    rows = []
    for offer in offers:
        relationship = relationships.get(offer["vendor_id"])
        state = relationship.status if relationship else None
        unavailable = blocked or bool(offer.get("wholesale_suspended"))
        approved = not unavailable and state == "approved"
        priced = approved or offer["wholesale_price_visibility"] == "everyone"
        available = available_packs(offer)
        rows.append({
            "id": offer["id"], "vendor": offer["vendor"], "pack_unit": offer["pack_unit"],
            "fulfillment_modes": offer.get("fulfillment_modes", []),
            "units_per_pack": offer["units_per_pack"], "min_order_qty": offer["min_order_qty"],
            "min_order_toman": offer["wholesale_min_order_toman"], "in_stock": available >= offer["min_order_qty"],
            "remaining": available if 0 < available <= 5 else None,
            "price_toman": tier_price(offer, offer["min_order_qty"]) if priced else None,
            "access_id": relationship.id if relationship else None,
            "reason": relationship.reason if relationship and state in ("rejected", "suspended") else None,
            "tiers": offer["tiers"] if priced else [], "access": "suspended" if unavailable else state,
        })
    rows.sort(key=lambda row: (row["access"] != "approved", not row["in_stock"],
                               row["price_toman"] or float("inf"), row["id"]))
    return {"has_profile": bool(profile), "items": rows}
