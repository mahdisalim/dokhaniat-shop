"""Shipping fee, VAT and official-invoice settings (#23).

Everything is admin-configurable and OFF by default: with the defaults an order total is
exactly what it was before (items - discount). No rates, fees or company details are
invented here; the admin enters the real values in the panel.

Stored as JSON in shop_settings["commerce"].
"""
from __future__ import annotations

import json
import re
from typing import Any

from fastapi import HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.models import ShopSetting

KEY = "commerce"
_CODE_RE = re.compile(r"^[a-z0-9_-]{1,32}$")


class ShippingMethod(BaseModel):
    code: str
    label_fa: str = Field(min_length=1, max_length=80)
    fee_toman: int = Field(0, ge=0, le=1_000_000_000)
    free_over_toman: int | None = Field(None, ge=0, le=100_000_000_000)
    note_fa: str = Field("", max_length=200)
    active: bool = True

    @field_validator("code")
    @classmethod
    def _code(cls, v: str) -> str:
        v = (v or "").strip().lower()
        if not _CODE_RE.match(v):
            raise ValueError("کد روش ارسال فقط حروف انگلیسی کوچک، عدد، - و _ (حداکثر ۳۲)")
        return v


class ShippingSettings(BaseModel):
    enabled: bool = False
    methods: list[ShippingMethod] = Field(default_factory=list, max_length=20)


class VatSettings(BaseModel):
    enabled: bool = False
    percent: float = Field(0, ge=0, le=100)
    apply_to_shipping: bool = False
    label_fa: str = Field("مالیات بر ارزش افزوده", max_length=60)


class SellerInfo(BaseModel):
    company_name: str = Field("", max_length=200)
    national_id: str = Field("", max_length=20)
    economic_code: str = Field("", max_length=20)
    registration_no: str = Field("", max_length=30)
    address: str = Field("", max_length=400)
    postal_code: str = Field("", max_length=20)


class OfficialInvoiceSettings(BaseModel):
    enabled: bool = False  # lets buyers ask for an official (حقوقی) invoice at checkout
    seller: SellerInfo = Field(default_factory=SellerInfo)


def _age_default() -> bool:
    from app.config import settings
    return bool(settings.age_confirm_default)


class ComplianceSettings(BaseModel):
    """Phase 3a: the customer confirms 18+ at checkout (stored on the order). ⚖ The text and whether a
    checkbox is enough need legal review; empty text = the storefront's placeholder."""
    age_confirm_required: bool = Field(default_factory=_age_default)
    age_confirm_text_fa: str = Field("", max_length=300)


class WholesalePlatformFees(BaseModel):
    platform_warehouse_toman: int | None = Field(None, ge=0, le=100_000_000)
    platform_fulfilment_toman: int | None = Field(None, ge=0, le=100_000_000)


class PlatformFeeSettings(BaseModel):
    """Phase 3a: fixed platform service fee charged to the SELLER per sub-order (not a % of sales) for the
    platform delivery modes. Snapshotted on the sub-order at checkout; deducted from the seller's share
    in the ledger (Phase 3b). DEV DEFAULTS: 0 until the owner sets the numbers."""
    platform_warehouse_toman: int = Field(0, ge=0, le=100_000_000)
    platform_fulfilment_toman: int = Field(0, ge=0, le=100_000_000)

    wholesale: WholesalePlatformFees = Field(default_factory=WholesalePlatformFees)

    def for_mode(self, mode: str | None, channel: str = "retail") -> int:
        if mode not in ("platform_warehouse", "platform_fulfilment"):
            return 0
        field = f"{mode}_toman"
        wholesale_fee = getattr(self.wholesale, field) if channel == "wholesale" else None
        return wholesale_fee if wholesale_fee is not None else getattr(self, field)


class CommerceSettings(BaseModel):
    shipping: ShippingSettings = Field(default_factory=ShippingSettings)
    vat: VatSettings = Field(default_factory=VatSettings)
    official_invoice: OfficialInvoiceSettings = Field(default_factory=OfficialInvoiceSettings)
    compliance: ComplianceSettings = Field(default_factory=ComplianceSettings)
    platform_fees: PlatformFeeSettings = Field(default_factory=PlatformFeeSettings)
    member_discount_stacks_with_codes: bool = False


def resolve_checkout_discount(cfg: CommerceSettings, *, code_toman: int, member_toman: int,
                               manual_toman: int = 0) -> tuple[int, str]:
    """Resolve club vs. coupon discounts. Manual quote discounts remain independent."""
    code = max(0, int(code_toman or 0))
    member = max(0, int(member_toman or 0))
    manual = max(0, int(manual_toman or 0))
    if cfg.member_discount_stacks_with_codes:
        reason = "discounts_stacked" if code and member else ""
        return manual + code + member, reason
    if code and member:
        if member > code:
            return manual + member, "member_discount_selected"
        return manual + code, "discount_code_selected"
    return manual + code + member, ""


def load(db: Session) -> CommerceSettings:
    row = db.query(ShopSetting).filter(ShopSetting.key == KEY).first()
    if not row or not row.value:
        return CommerceSettings()
    try:
        return CommerceSettings.model_validate(json.loads(row.value))
    except Exception:
        return CommerceSettings()


def save(db: Session, data: CommerceSettings) -> CommerceSettings:
    codes = [m.code for m in data.shipping.methods]
    if len(codes) != len(set(codes)):
        raise HTTPException(422, "کد روش‌های ارسال باید یکتا باشد")
    if data.shipping.enabled and not any(m.active for m in data.shipping.methods):
        raise HTTPException(422, "برای فعال کردن هزینه‌ی ارسال، دست‌کم یک روش ارسال فعال تعریف کنید")
    row = db.query(ShopSetting).filter(ShopSetting.key == KEY).first()
    raw = data.model_dump_json()
    if row:
        row.value = raw
    else:
        db.add(ShopSetting(key=KEY, value=raw))
    db.commit()
    return data


def public_view(cfg: CommerceSettings) -> dict[str, Any]:
    """What the storefront checkout needs (no seller IDs beyond what prints on the invoice)."""
    return {
        "shipping": {
            "enabled": cfg.shipping.enabled,
            "methods": [m.model_dump() for m in cfg.shipping.methods if m.active] if cfg.shipping.enabled else [],
        },
        "vat": {
            "enabled": cfg.vat.enabled and cfg.vat.percent > 0,
            "percent": cfg.vat.percent if cfg.vat.enabled else 0,
            "apply_to_shipping": cfg.vat.apply_to_shipping,
            "label_fa": cfg.vat.label_fa,
        },
        "official_invoice": {"enabled": cfg.official_invoice.enabled},
        "compliance": {"age_confirm_required": cfg.compliance.age_confirm_required,
                       "age_confirm_text_fa": cfg.compliance.age_confirm_text_fa},
    }


# ---------- buyer (official invoice) ----------
class BuyerInfo(BaseModel):
    buyer_type: str = "individual"  # individual | company
    company_name: str = Field("", max_length=200)
    national_id: str = Field("", max_length=20)     # شناسه ملی (company) / کد ملی (individual)
    economic_code: str = Field("", max_length=20)
    registration_no: str = Field("", max_length=30)
    postal_code: str = Field("", max_length=20)
    address: str = Field("", max_length=400)

    @field_validator("buyer_type")
    @classmethod
    def _bt(cls, v: str) -> str:
        v = (v or "individual").strip().lower()
        if v not in ("individual", "company"):
            raise ValueError("نوع خریدار نامعتبر است")
        return v


_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def _digits(v: str) -> str:
    return re.sub(r"\D", "", (v or "").translate(_DIGITS))


def clean_buyer(cfg: CommerceSettings, buyer: BuyerInfo | None) -> BuyerInfo | None:
    """Validate only when the buyer asked for an official company invoice."""
    if buyer is None or buyer.buyer_type != "company":
        return None
    if not cfg.official_invoice.enabled:
        raise HTTPException(400, detail={"message_fa": "صدور فاکتور رسمی فعلاً فعال نیست", "code": "official_invoice_off"})
    b = buyer.model_copy()
    b.national_id = _digits(b.national_id)
    b.economic_code = _digits(b.economic_code)
    b.registration_no = _digits(b.registration_no)
    b.postal_code = _digits(b.postal_code)
    errs = []
    if not b.company_name.strip():
        errs.append("نام شرکت")
    if len(b.national_id) != 11:
        errs.append("شناسه ملی ۱۱ رقمی")
    if b.economic_code and len(b.economic_code) not in (11, 12):
        errs.append("کد اقتصادی ۱۱ یا ۱۲ رقمی")
    if b.postal_code and len(b.postal_code) != 10:
        errs.append("کد پستی ۱۰ رقمی")
    if errs:
        raise HTTPException(422, detail={"message_fa": "اطلاعات فاکتور رسمی ناقص است: " + "، ".join(errs), "code": "buyer_invalid"})
    return b


# ---------- totals ----------
def pick_method(cfg: CommerceSettings, code: str | None) -> ShippingMethod | None:
    if not cfg.shipping.enabled:
        return None
    active = [m for m in cfg.shipping.methods if m.active]
    if not active:
        return None
    code = (code or "").strip().lower()
    for m in active:
        if m.code == code:
            return m
    if len(active) == 1 and code in ("", "standard"):
        return active[0]
    raise HTTPException(400, detail={"message_fa": "روش ارسال را انتخاب کنید", "code": "shipping_method_required"})


def compute(cfg: CommerceSettings, items_total: int, discount: int, method_code: str | None,
            *, platform_parcel: bool = True, vendor_shipping: int = 0,
            platform_shipping_discount_toman: int = 0) -> dict[str, Any]:
    """items_total and discount in toman. Returns the full breakdown; with defaults
    shipping = vat = 0 and total = items_total - discount (unchanged behaviour).

    Phase 2b: the store-wide method fee is the platform parcel fee and applies only when the order
    has a platform-mode sub-order (``platform_parcel``); vendor_direct fees come in ``vendor_shipping``."""
    items_total = max(0, int(items_total))
    discount = max(0, min(int(discount), items_total))
    net = items_total - discount
    method = pick_method(cfg, method_code) if platform_parcel else None
    platform_fee = 0
    if method:
        platform_fee = int(method.fee_toman)
        if method.free_over_toman is not None and net >= int(method.free_over_toman):
            platform_fee = 0
    platform_discount = min(platform_fee, max(0, int(platform_shipping_discount_toman or 0)))
    platform_fee -= platform_discount
    vendor_shipping = max(0, int(vendor_shipping or 0))
    shipping = platform_fee + vendor_shipping
    vat_percent = float(cfg.vat.percent) if (cfg.vat.enabled and cfg.vat.percent > 0) else 0.0
    base = net + (shipping if cfg.vat.apply_to_shipping else 0)
    vat = int(round(base * vat_percent / 100.0)) if vat_percent else 0
    return {
        "items_total_toman": items_total,
        "discount_toman": discount,
        "shipping_toman": shipping,
        "platform_shipping_toman": platform_fee,
        "platform_shipping_discount_toman": platform_discount,
        "vendor_shipping_toman": vendor_shipping,
        "shipping_method": method.code if method else None,
        "shipping_label_fa": method.label_fa if method else "",
        "vat_percent": vat_percent,
        "vat_toman": vat,
        "total_toman": net + shipping + vat,
    }


def apply_to_order(order, breakdown: dict, buyer: BuyerInfo | None) -> None:
    order.subtotal_toman = breakdown["items_total_toman"]
    order.shipping_toman = breakdown["shipping_toman"]
    order.platform_shipping_toman = int(breakdown.get("platform_shipping_toman", breakdown["shipping_toman"]) or 0)
    order.vat_percent = breakdown["vat_percent"]
    order.vat_toman = breakdown["vat_toman"]
    order.total_toman = breakdown["total_toman"]
    if breakdown.get("shipping_method"):
        order.shipping_method = breakdown["shipping_method"]
    order.shipping_label_fa = breakdown.get("shipping_label_fa") or ""
    if buyer is not None:
        order.buyer_type = "company"
        order.buyer_json = buyer.model_dump_json()


def buyer_of(order) -> dict | None:
    raw = getattr(order, "buyer_json", "") or ""
    if not raw:
        return None
    try:
        return json.loads(raw)
    except Exception:
        return None
