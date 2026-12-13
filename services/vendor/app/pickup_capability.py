"""Seller pickup is available only when both vendor and checkout allow it."""
from app import core
from app.config import settings


def pickup_available() -> bool:
    if not settings.vendor_pickup_enabled:
        return False
    code, data = core.request("GET", settings.orders_service_url, "/internal/capabilities/delivery", timeout=1.0)
    return code == 200 and isinstance(data, dict) and data.get("vendor_pickup_enabled") is True

