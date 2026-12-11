"""Catalog-side wholesale offer rules. Prices on tiers are per pack."""

import os
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy import and_, case, exists, func, or_, select

from app.models import Offer, OfferPriceTier, Product, Vendor

Channel = Literal["retail", "wholesale"]
PackUnit = Literal["piece", "pack", "carton", "box"]


def enabled() -> bool:
    return os.getenv("FEATURE_WHOLESALE", "").lower() in {"1", "on", "true", "yes"}


def require_enabled() -> None:
    if not enabled():
        raise HTTPException(422, {"code": "wholesale_disabled", "message_fa": "فروش عمده فعال نیست"})


def channel_offer(channel: Channel):
    eligible = Offer.sale_mode.in_((channel, "both"))
    if channel == "wholesale":
        eligible = and_(eligible, Vendor.wholesale_suspended.is_(False))
    return eligible


def has_offer(channel: Channel, *, in_stock: bool = False):
    conditions = [
        Offer.product_id == Product.id, Offer.is_active.is_(True),
        Vendor.id == Offer.vendor_id, Vendor.status == "active", Vendor.wallet_hidden.is_(False),
        channel_offer(channel),
    ]
    if in_stock:
        stock = case(
            (Offer.mirrors_product.is_(True), Product.stock - Product.reserved),
            else_=Offer.stock - Offer.reserved,
        )
        minimum = Offer.min_order_qty * Offer.units_per_pack if channel == "wholesale" else 1
        conditions.append(stock >= minimum)
    return exists().where(*conditions).correlate(Product)


def visible_product(channel: Channel = "retail"):
    if enabled():
        return has_offer(channel)
    if channel == "wholesale":
        return False
    has_wallet_hidden_offer = exists().where(
        Offer.product_id == Product.id,
        Offer.is_active.is_(True),
        Vendor.id == Offer.vendor_id,
        Vendor.status == "active",
        Vendor.wallet_hidden.is_(True),
        channel_offer("retail"),
    ).correlate(Product)
    return and_(
        or_(Product.has_retail_offer, ~has_wholesale_only_offer()),
        or_(has_offer("retail"), ~has_wallet_hidden_offer),
    )


def has_wholesale_only_offer():
    return exists().where(
        Offer.product_id == Product.id, Offer.is_active.is_(True), Offer.sale_mode == "wholesale",
    ).correlate(Product)


class TierIn(BaseModel):
    min_qty: int
    price_toman: int


def bad_tiers(row: int) -> None:
    raise HTTPException(422, {
        "code": "bad_tiers", "row": row,
        "message_fa": "پلکان قیمت را بررسی کنید. تعداد باید بیشتر و قیمت هر بسته برابر یا کمتر باشد.",
    })


def replace_tiers(offer: Offer, tiers: list[TierIn]) -> None:
    if not 1 <= len(tiers) <= 5 or tiers[0].min_qty != offer.min_order_qty:
        bad_tiers(0)
    for index, row in enumerate(tiers):
        if row.min_qty < 1 or not 1 <= row.price_toman <= 10_000_000_000:
            bad_tiers(index)
        if index:
            previous = tiers[index - 1]
            if row.min_qty <= previous.min_qty or row.price_toman > previous.price_toman:
                bad_tiers(index)
    existing = {tier.min_qty: tier for tier in offer.tiers if tier.channel == "wholesale"}
    updated = [tier for tier in offer.tiers if tier.channel != "wholesale"]
    for row in tiers:
        tier = existing.get(row.min_qty) or OfferPriceTier(channel="wholesale", min_qty=row.min_qty)
        tier.price_toman = row.price_toman
        updated.append(tier)
    offer.tiers = updated


def tier_price(offer: Offer, packs: int) -> int | None:
    return next((
        tier.price_toman for tier in reversed(offer.tiers)
        if tier.channel == "wholesale" and tier.min_qty <= packs
    ), None)


def public_price(channel: Channel):
    if channel == "wholesale":
        statement = (select(func.min(OfferPriceTier.price_toman)).select_from(Offer)
                     .join(Vendor).join(OfferPriceTier, OfferPriceTier.offer_id == Offer.id)
                     .where(Vendor.wholesale_price_visibility == "everyone",
                            OfferPriceTier.channel == "wholesale", OfferPriceTier.min_qty == Offer.min_order_qty))
    else:
        price = case((Offer.mirrors_product.is_(True), Product.price_toman), else_=Offer.price_toman)
        statement = select(func.min(price)).select_from(Offer).join(Vendor).where(price > 0)
    return statement.where(
        Offer.product_id == Product.id, Offer.is_active.is_(True), Vendor.status == "active",
        channel_offer(channel),
    ).correlate(Product).scalar_subquery()
