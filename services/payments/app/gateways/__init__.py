from app.gateways.base import PaymentGateway, PaymentStartResult, PaymentVerifyResult
from app.gateways.fake import FakeGateway

REGISTRY = {
    "fake": FakeGateway,
}

def get_gateway(code: str) -> PaymentGateway:
    cls = REGISTRY.get(code)
    if not cls:
        raise ValueError(f"Unknown gateway: {code}")
    return cls()
