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
    # amount the PSP says it captured (None = the PSP does not report it; the caller then trusts its
    # own verify call, which real PSPs make with the expected amount)
    amount_toman: int | None = None

class PaymentGateway(ABC):
    """Pluggable payment gateway adapter (Phase 3: only the sandbox ``fake`` exists until a PSP contract).

    Contract for a real adapter:
    - ``start`` registers the payment with the PSP and returns its authority + the redirect URL;
    - ``verify`` MUST call the PSP verify API with ``amount_toman`` and return success only when the PSP
      confirms that exact amount (fill ``amount_toman`` when the PSP reports it);
    - both must be safe to call again for the same authority (the service already dedupes callbacks).
    Keys come from env/secrets only, never from the database or logs."""

    code: str = "base"
    name_fa: str = "پایه"

    @abstractmethod
    def start(self, *, amount_toman: int, order_id: int, callback_url: str, description: str) -> PaymentStartResult:
        ...

    @abstractmethod
    def verify(self, *, amount_toman: int, authority: str, callback_data: dict[str, Any]) -> PaymentVerifyResult:
        ...
