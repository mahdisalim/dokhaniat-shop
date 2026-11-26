from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

@dataclass
class PaymentStartResult:
    authority: str
    redirect_url: str
    raw: dict[str, Any]

@dataclass
class PaymentVerifyResult:
    success: bool
    ref_id: str | None
    raw: dict[str, Any]

class PaymentGateway(ABC):
    """Pluggable Iranian payment gateway adapter. Real gateways (Zarinpal, IDPay, ...) implement this."""

    code: str = "base"
    name_fa: str = "پایه"

    @abstractmethod
    def start(self, *, amount_toman: int, order_id: int, callback_url: str, description: str) -> PaymentStartResult:
        ...

    @abstractmethod
    def verify(self, *, amount_toman: int, authority: str, callback_data: dict[str, Any]) -> PaymentVerifyResult:
        ...
