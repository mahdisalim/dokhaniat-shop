import secrets
from typing import Any
from app.gateways.base import PaymentGateway, PaymentStartResult, PaymentVerifyResult
from app.config import settings

class FakeGateway(PaymentGateway):
    """Sandbox gateway for local/LAN testing. No real money, no API keys."""

    code = "fake"
    name_fa = "درگاه آزمایشی (سندباکس)"

    def start(self, *, amount_toman: int, order_id: int, callback_url: str, description: str) -> PaymentStartResult:
        authority = "FAKE-" + secrets.token_hex(8)
        # Redirect straight back to our verify callback (simulates bank return)
        redirect = f"{callback_url}?Authority={authority}&Status=OK&Amount={int(amount_toman)}&order_id={order_id}"
        return PaymentStartResult(authority=authority, redirect_url=redirect, raw={"sandbox": True, "amount": amount_toman})

    def verify(self, *, amount_toman: int, authority: str, callback_data: dict[str, Any]) -> PaymentVerifyResult:
        status = str(callback_data.get("Status") or callback_data.get("status") or "").upper()
        ok = settings.fake_gateway_auto_approve and status in ("OK", "SUCCESS", "")
        if not authority.startswith("FAKE-"):
            ok = False
        ref = "REF-" + secrets.token_hex(6) if ok else None
        raw_amount = str(callback_data.get("Amount") or "").strip()
        amount = int(raw_amount) if raw_amount.isdigit() else None  # sandbox: "captured" = what came back
        return PaymentVerifyResult(success=ok, ref_id=ref, raw=dict(callback_data), amount_toman=amount)
