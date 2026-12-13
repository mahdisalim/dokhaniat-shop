"""Ready-set batch cart endpoints preserve offer IDs and return per-line outcomes."""
from fastapi import HTTPException

from app.config import settings
from test_orders import auth, client


def test_authenticated_batch_add_reports_partial_results_and_passes_offer_id(monkeypatch):
    from app import main

    monkeypatch.setattr(settings, "feature_hookah_ready_sets", True)
    monkeypatch.setattr(main, "fetch_hookah_ready_set", lambda code: {
        "share_code": code,
        "slots": [
            {"slot": "stem", "product_id": 21, "offer_id": 201, "qty": 1},
            {"slot": "bowl", "product_id": 22, "offer_id": 202, "qty": 2},
        ],
    })
    calls = []

    def fake_add(body, db, payload, channel):
        calls.append((body.product_id, body.offer_id, body.qty, channel))
        if body.product_id == 22:
            raise HTTPException(status_code=400, detail={"code": "insufficient_stock"})
        return {"items": [{"product_id": body.product_id}]}

    monkeypatch.setattr(main, "add_to_cart", fake_add)
    response = client.post("/hookah-ready-sets/test-code/cart", headers=auth())
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["added_count"] == 1 and body["failed_count"] == 1
    assert [row["ok"] for row in body["results"]] == [True, False]
    assert calls == [(21, 201, 1, "retail"), (22, 202, 2, "retail")]


def test_guest_batch_add_preserves_guest_token_and_reports_each_line(monkeypatch):
    from types import SimpleNamespace
    import app.guest.api as api
    monkeypatch.setattr(settings, "feature_hookah_ready_sets", True)
    monkeypatch.setattr(api, "fetch_hookah_ready_set", lambda code: {
        "share_code": code,
        "slots": [
            {"slot": "stem", "product_id": 31, "offer_id": 301, "qty": 1},
            {"slot": "base", "product_id": 32, "offer_id": 302, "qty": 1},
        ],
    })
    monkeypatch.setattr(api, "_get_or_create_guest", lambda db, token: SimpleNamespace(guest_token=token or "guest-ready-token"))
    calls = []

    def fake_guest_add(item, db, token):
        calls.append((item.product_id, item.offer_id, item.qty, token))
        if item.product_id == 32:
            raise HTTPException(status_code=400, detail="unavailable")
        return {"guest_token": token, "items": []}

    monkeypatch.setattr(api, "guest_add_item", fake_guest_add)
    response = client.post("/guest/hookah-ready-sets/test-code/cart", headers={"X-Guest-Token": "guest-ready-token"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["guest_token"] == "guest-ready-token"
    assert body["added_count"] == 1 and body["failed_count"] == 1
    assert calls == [(31, 301, 1, "guest-ready-token"), (32, 302, 1, "guest-ready-token")]


def test_batch_endpoints_are_closed_by_default(monkeypatch):
    from app import main

    monkeypatch.setattr(settings, "feature_hookah_ready_sets", False)
    monkeypatch.setattr(main, "fetch_hookah_ready_set", lambda code: {"slots": []})
    assert client.post("/hookah-ready-sets/test-code/cart", headers=auth()).status_code == 404
    assert client.post("/guest/hookah-ready-sets/test-code/cart").status_code == 404


def test_authenticated_batch_add_uses_shared_max_lines(monkeypatch):
    from app import main

    monkeypatch.setattr(settings, "feature_hookah_ready_sets", True)
    monkeypatch.setattr(main, "MAX_LINES", 1)
    monkeypatch.setattr(main, "fetch_hookah_ready_set", lambda code: {"slots": [{}, {}]})

    response = client.post("/hookah-ready-sets/test-code/cart", headers=auth())
    assert response.status_code == 409
