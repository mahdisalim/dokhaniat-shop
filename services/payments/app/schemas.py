from datetime import datetime

from pydantic import BaseModel, Field

class GatewayOut(BaseModel):
    code: str
    name_fa: str
    is_enabled: bool
    class Config:
        from_attributes = True

class StartPaymentIn(BaseModel):
    order_id: int
    gateway_code: str = "fake"
    # Phase 3a: same key + same order → the same payment (double click / retry safe)
    idempotency_key: str | None = Field(None, max_length=64, pattern=r"^[A-Za-z0-9_.:-]+$")

class StartPaymentOut(BaseModel):
    payment_id: int
    authority: str
    redirect_url: str
    gateway_code: str

class PaymentOut(BaseModel):
    id: int
    order_id: int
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
