"""Exercise a both-channel offer on disposable real services, never on a VM."""
import phase2c_journey as api


def both_mode_journey(stack, *, check_failure=False):
    original = api.call
    fixture = {}

    def call(service, path, method="GET", body=None, headers=None, status=200):
        if service == "vendor" and path == "/offers" and method == "POST":
            body = {**body, "sale_mode": "both", "price_toman": 2000}
            fixture["product_id"] = body["product_id"]
        result = original(service, path, method, body, headers, status)
        if service == "vendor" and path == "/offers" and method == "POST":
            fixture["offer_id"] = result["id"]
            for mode in ("retail", "wholesale"):
                rows = original("catalog", f"/products?mode={mode}&in_stock=true")
                assert fixture["product_id"] in {row["id"] for row in rows}, mode
            print("PASS both-channel offer is listed in both real catalog filters", flush=True)
        if (service == "orders" and path.startswith("/wholesale/offers?") and headers
                and "Authorization" in headers and not fixture.get("retail_checked")):
            cart = original("orders", "/cart/items?channel=retail", "POST", {
                "product_id": fixture["product_id"], "offer_id": fixture["offer_id"], "qty": 1,
            }, headers)
            assert cart["total_toman"] == 2000, cart
            fixture["retail_checked"] = True
            print("PASS real retail cart uses retail price", flush=True)
        if (service == "orders" and path == "/cart/items?channel=wholesale"
                and method == "POST" and status == 200):
            retail = original("orders", "/cart?channel=retail", headers=headers)
            assert retail["total_toman"] == 2000 and retail["id"] != result["id"]
            print("PASS real retail and wholesale carts remain separate", flush=True)
        return result

    api.call = call
    try:
        result = api.journey(stack, check_failure=check_failure)
        assert fixture.get("retail_checked")
        return result
    finally:
        api.call = original


if __name__ == "__main__":
    api.run_smoke(both_mode_journey)
