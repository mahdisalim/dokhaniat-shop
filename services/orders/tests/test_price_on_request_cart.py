from test_orders import client, auth, FakeClient, checkout_with_saved_address


def test_call_for_price_cannot_be_added_to_cart():
    FakeClient.catalog[42] = {
        "id": 42, "sku": "CALL-42", "name_fa": "کالای تماس",
        "price_toman": 0, "price_on_request": True,
        "stock": 20, "on_hand": 20, "reserved": 0,
        "is_active": True, "deleted_at": None,
    }
    h = auth()
    r = client.post("/cart/items", json={"product_id": 42, "qty": 1}, headers=h)
    assert r.status_code == 400, r.text
    assert r.json()["detail"]["code"] == "price_on_request"


def test_priced_in_stock_still_adds_to_cart():
    FakeClient.catalog[1]["price_on_request"] = False
    FakeClient.catalog[1]["stock"] = 10
    FakeClient.catalog[1]["on_hand"] = 10
    FakeClient.catalog[1]["reserved"] = 0
    h = auth()
    # clear any leftover by creating a fresh user? user 7 may already have items
    r = client.post("/cart/items", json={"product_id": 1, "qty": 1}, headers=h)
    assert r.status_code == 200, r.text


def test_call_for_price_item_blocks_checkout_if_already_in_cart():
    """If a line is already in the cart and the product later becomes call-for-price, checkout is blocked."""
    FakeClient.catalog[7] = {
        "id": 7, "sku": "FLIP-7", "name_fa": "کالای متغیر",
        "price_toman": 2500, "price_on_request": False,
        "stock": 5, "on_hand": 5, "reserved": 0,
        "is_active": True, "deleted_at": None,
    }
    h = auth()
    r = client.post("/cart/items", json={"product_id": 7, "qty": 1}, headers=h)
    assert r.status_code == 200, r.text
    FakeClient.catalog[7]["price_on_request"] = True
    FakeClient.catalog[7]["price_toman"] = 0
    r = client.get("/cart", headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["checkout_blocked"] is True
    assert any(i["unavailable"] and i["product_id"] == 7 for i in body["items"])
    r = checkout_with_saved_address(client, "/checkout", json={"shipping_address": "تهران"}, headers=h)
    assert r.status_code == 400
    assert r.json()["detail"]["code"] in {"checkout_blocked", "price_on_request", "cart_empty"}


def test_priced_out_of_stock_is_unavailable_not_call_for_price():
    FakeClient.catalog[8] = {
        "id": 8, "sku": "OOS-8", "name_fa": "ناموجود قیمت‌دار",
        "price_toman": 4000, "price_on_request": False,
        "stock": 0, "on_hand": 0, "reserved": 0,
        "is_active": True, "deleted_at": None,
    }
    h = auth()
    r = client.post("/cart/items", json={"product_id": 8, "qty": 1}, headers=h)
    assert r.status_code == 400, r.text
    assert r.json()["detail"]["code"] == "insufficient_stock"
