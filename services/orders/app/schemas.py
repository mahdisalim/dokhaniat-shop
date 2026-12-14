from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field

class CartItemIn(BaseModel):
    product_id: int
    qty: int = Field(ge=1, le=2147483647, strict=True)
    offer_id: int | None = None

class CartQtyIn(BaseModel):
    qty: int = Field(ge=1, le=100)

class PackCartQtyIn(BaseModel):
    qty: int = Field(ge=1, le=2147483647, strict=True)


class CartItemOut(BaseModel):
    id: int
    product_id: int
    sku: str
    name_fa: str
    unit_price_toman: int
    qty: int
    unavailable: bool = False
    notices: list[dict] = []
    old_price_toman: int | None = None
    price_locked: bool = False
    available: int | None = None
    offer_id: int | None = None
    vendor_id: int | None = None
    vendor_name_fa: str = ""
    pack_unit: str = "piece"
    units_per_pack: int = 1
    min_order_qty: int = 1
    problem: dict | None = None
    class Config:
        from_attributes = True

class CartOut(BaseModel):
    channel: Literal["retail", "wholesale"] = "retail"
    user_realm: Literal["customer"] = "customer"
    seller_totals: list[dict] = Field(default_factory=list)
    id: int
    user_id: int | None = None
    items: list[CartItemOut]
    total_toman: int
    item_count: int = 0
    changes: list[dict] = []
    changes_summary: list[dict] = []
    checkout_blocked: bool = False
    has_changes: bool = False

class CheckoutIn(BaseModel):
    channel: Literal["retail", "wholesale"] = "retail"
    # warranty_note is intentionally not accepted from customers (#12).
    shipping_address: str = ""
    shipping_method: str = "standard"
    address_id: int | None = None
    quote_id: int | None = None
    discount_code: str | None = None
    # #23: official (company) invoice details; only used when enabled in admin settings
    buyer: dict | None = None
    # Phase 1: chosen delivery mode per vendor id (platform_shipping | vendor_shipping | in_person_pickup)
    vendor_modes: dict[str, str] | None = None
    # Phase 3a: 18+ confirmation (required when the admin switch is on)
    age_confirmed: bool = False

class OrderItemOut(BaseModel):
    channel: str = "retail"
    pack_unit: str = "piece"
    units_per_pack: int = 1
    product_id: int
    sku: str
    name_fa: str
    unit_price_toman: int
    qty: int
    vendor_id: int | None = None
    vendor_order_id: int | None = None
    offer_id: int | None = None
    class Config:
        from_attributes = True

class VendorOrderOut(BaseModel):
    """Marketplace Phase 0: per-vendor sub-order summary."""
    channel: str = "retail"
    id: int
    vendor_id: int
    vendor_name_fa: str = ""
    status: str
    status_fa: str = ""
    fulfillment_mode: str
    subtotal_toman: int = 0
    shipping_toman: int = 0
    tracking_code: str | None = None
    class Config:
        from_attributes = True

class OrderOut(BaseModel):
    channel: str = "retail"
    id: int
    user_id: int
    user_realm: Literal["customer"] = "customer"
    status: str
    total_toman: int
    tracking_code: str | None
    warranty_note: str
    shipping_address: str
    address_id: int | None = None
    ship_name: str | None = None
    ship_phone: str | None = None
    ship_province: str | None = None
    ship_city: str | None = None
    ship_line1: str | None = None
    ship_postal_code: str | None = None
    shipping_method: str = "standard"
    created_at: datetime
    paid_at: datetime | None
    payment_expires_at: datetime | None = None
    quote_id: int | None = None
    consultation_id: int | None = None
    discount_toman: int = 0
    subtotal_toman: int | None = None
    shipping_toman: int = 0
    shipping_label_fa: str = ""
    vat_percent: float = 0
    vat_toman: int = 0
    buyer_type: str = "individual"
    buyer_json: str = ""
    items: list[OrderItemOut]
    vendor_orders: list[VendorOrderOut] = []
    class Config:
        from_attributes = True

class OrderStatusPatch(BaseModel):
    status: str | None = None
    tracking_code: str | None = None
    note: str = ""
    actor_name: str | None = None

class AddressIn(BaseModel):
    label: str = "خانه"
    full_name: str = ""
    phone: str = ""
    province: str = ""
    city: str = ""
    line1: str = ""
    postal_code: str = ""
    is_default: bool = False

class AddressPatch(BaseModel):
    label: str | None = None
    full_name: str | None = None
    phone: str | None = None
    province: str | None = None
    city: str | None = None
    line1: str | None = None
    postal_code: str | None = None
    is_default: bool | None = None

class AddressOut(BaseModel):
    id: int
    user_id: int
    label: str = "خانه"
    full_name: str = ""
    phone: str = ""
    province: str = ""
    city: str = ""
    line1: str = ""
    postal_code: str = ""
    is_default: bool = False
    class Config:
        from_attributes = True

class WishlistIn(BaseModel):
    product_id: int

class WishlistOut(BaseModel):
    id: int
    product_id: int
    class Config:
        from_attributes = True
