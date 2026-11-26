from pydantic import BaseModel

class GatewayOut(BaseModel):
    code: str
    name_fa: str
    is_enabled: bool
    class Config:
        from_attributes = True

class StartPaymentIn(BaseModel):
    order_id: int
    gateway_code: str = "fake"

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
    class Config:
        from_attributes = True

class GatewayToggle(BaseModel):
    is_enabled: bool
