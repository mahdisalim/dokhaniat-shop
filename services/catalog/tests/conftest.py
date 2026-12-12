import os

import pytest

os.environ.setdefault("INTERNAL_API_TOKEN", "test-internal-token")
os.environ.setdefault("OTP_PEPPER", "test-pepper-0123456789abcdef")
os.environ.setdefault("REDIS_URL", "memory://")
os.environ.setdefault("PUBLIC_BASE_URL", "http://shop.local")
os.environ.setdefault("ADMIN_BASE_URL", "http://admin.shop.local")

INTERNAL_HEADERS = {"X-Internal-Token": os.environ["INTERNAL_API_TOKEN"]}


@pytest.fixture(autouse=True)
def mock_stock_alert_executor(monkeypatch):
    """Keep async delivery mocked so in-memory SQLite tests never race a worker thread."""
    from app import stock_alerts

    monkeypatch.setattr(stock_alerts._stock_alert_pool, "submit", lambda *args, **kwargs: None)
