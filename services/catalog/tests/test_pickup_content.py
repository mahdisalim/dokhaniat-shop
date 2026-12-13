import copy
import os
from pathlib import Path

import httpx
import yaml

os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "test-secret")

from app import pickup_content


def test_default_and_edited_copy_are_projected_without_mutating():
    root = Path(__file__).resolve().parents[3]
    payload = yaml.safe_load((root / "content/verticals/tobacco/site.yaml").read_text(encoding="utf-8"))
    payload["site"]["custom"] = "ویرایش ادمین بدون ارتباط با تحویل"
    payload["site"]["custom_pickup"] = "گزینه تحویل حضوری به انتخاب شما"
    before = copy.deepcopy(payload)
    projected = pickup_content.public_copy(payload, False)
    assert payload == before
    assert projected["site"]["custom"] == before["site"]["custom"]
    assert "حضوری" not in str(projected)
    assert "تحویل از فروشگاه" not in str(projected)
    assert "همین سه روش" not in str(projected)
    assert "ارسال توسط فروشنده" in str(projected)
    assert pickup_content.public_copy(payload, True) == before


def test_availability_requires_both_services_and_fails_closed(monkeypatch):
    monkeypatch.setattr(pickup_content.settings, "orders_service_url", "http://orders")
    monkeypatch.setattr(pickup_content.settings, "vendor_service_url", "http://vendor")
    state = {"orders": True, "vendor": True}

    def get(url, **kwargs):
        name = "orders" if "orders" in url else "vendor"
        return httpx.Response(200, json={"vendor_pickup_enabled": state[name]})

    monkeypatch.setattr(pickup_content.httpx, "get", get)
    assert pickup_content.pickup_available() is True
    state["orders"] = False
    assert pickup_content.pickup_available() is False
    state.update(orders=True, vendor=False)
    assert pickup_content.pickup_available() is False

    def unavailable(*args, **kwargs):
        raise httpx.ConnectError("unavailable")

    monkeypatch.setattr(pickup_content.httpx, "get", unavailable)
    assert pickup_content.pickup_available() is False

