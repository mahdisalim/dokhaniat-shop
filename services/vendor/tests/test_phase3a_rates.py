"""Phase 3a: the seller sees % per category (item price only) and the fixed per-sub-order platform fees."""
from types import SimpleNamespace

import test_vendor_service as base
from app import core
from app.main import app, require_approved


def test_phase3a_commission_rates_for_seller(monkeypatch):
    calls = []
    def fake(method, b, path, *, json=None, params=None, files=None):
        calls.append(path)
        if path == "/internal/commission-tree":
            assert params == {"channel": "retail"}
            return 200, {"default_bp": 500, "note_fa": "کمیسیون فقط روی مبلغ کالا محاسبه می‌شود، نه هزینهٔ ارسال.",
                         "categories": [{"id": 1, "name_fa": "سیگار", "rate_bp": 800, "effective_bp": 800,
                                         "subcategories": [{"id": 4, "name_fa": "باریک", "rate_bp": None, "effective_bp": 800}]},
                                        {"id": 2, "name_fa": "قلیان", "rate_bp": None, "effective_bp": 500, "subcategories": []}]}
        if path == "/internal/platform-fees":
            return 200, {"platform_warehouse_toman": 0, "platform_fulfilment_toman": 7000, "note_fa": "ثابت"}
        if path == "/internal/reference-products/search":
            return 200, [{"id": 3, "sku": "S", "name_fa": "کالا", "subcategory_id": 4, "price_toman": 10}]
        return 404, {}
    monkeypatch.setattr(core, "request", fake)
    app.dependency_overrides[require_approved] = lambda: SimpleNamespace(id=1, catalog_vendor_id=9, sales_mode="retail")
    try:
        r = base.client.get("/commission-rates").json()
        assert r["default_bp"] == 500 and r["channel"] == "retail" and "ارسال" in r["note_fa"]
        cig = r["categories"][0]
        assert cig["inherited"] is False and cig["subcategories"][0] == {"id": 4, "name_fa": "باریک", "effective_bp": 800, "inherited": True}
        assert r["categories"][1]["inherited"] is True
        assert r["service_fees"]["platform_fulfilment_toman"] == 7000 and r["service_fees"]["available"] is True
        assert base.client.get("/products/search", params={"q": "کالا"}).json()[0]["subcategory_id"] == 4
        # orders down → fees unknown, rates still shown
        monkeypatch.setattr(core, "request", lambda m, b, path, **k: fake(m, b, path, **k) if path != "/internal/platform-fees" else (503, {}))
        r = base.client.get("/commission-rates").json()
        assert r["service_fees"]["available"] is False and r["categories"]
    finally:
        app.dependency_overrides.pop(require_approved, None)
