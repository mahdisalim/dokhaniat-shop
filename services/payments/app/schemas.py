from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

class GatewayOut(BaseModel):
    code: str
    name_fa: str
    is_enabled: bool
    class Config:
        from_attributes = True

class StartPaymentIn(BaseModel):
    order_id: int = 0
    purpose: Literal["order", "club_subscription", "vendor_plan", "vendor_deposit", "wallet_topup"] = "order"
    subject_id: int | None = Field(None, ge=1)
    amount_toman: int | None = Field(default=None, gt=0)
    gateway_code: str = "fake"
    # Phase 3a: same key + same order → the same payment (double click / retry safe)
    idempotency_key: str | None = Field(None, max_length=64, pattern=r"^[A-Za-z0-9_.:-]+$")

class StartPaymentOut(BaseModel):
    payment_id: int
    authority: str
    redirect_url: str
    gateway_code: str

class WalletOrderPayIn(BaseModel):
    order_id: int = Field(gt=0)
    user_id: int = Field(gt=0)
    user_realm: Literal["customer"] = "customer"
    idempotency_key: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_.:-]+$")

class PaymentOut(BaseModel):
    id: int
    order_id: int
    purpose: str = "order"
    subject_id: int | None = None
    user_realm: Literal["customer", "creator", "seller", "admin"] = "customer"
    amount_toman: int
    gateway_code: str
    status: str
    authority: str | None
    ref_id: str | None
    created_at: datetime | None = None
    verified_amount_toman: int | None = None
    verified_at: datetime | None = None
    note: str = ""
    class Config:
        from_attributes = True

class GatewayToggle(BaseModel):
    is_enabled: bool
