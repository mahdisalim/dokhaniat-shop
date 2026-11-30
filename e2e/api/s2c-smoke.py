"""Wholesale checkout, payout, cancellation and three return liabilities on disposable services."""
from urllib.parse import urlparse

import phase2c_journey as wholesale


def settlement_journey(stack, *, check_failure=False):
    data = wholesale.journey(stack, check_failure=check_failure)
    api = wholesale.call
    buyer, seller, admin = data["buyer"], data["seller"], data["admin"]
    api("vendor", data["decision"], "POST", {"action": "reactivate"}, seller)
    api("vendor", f"/offers/{data['offer_id']}", "PATCH", {"stock": 600}, seller)
    for fault in ("cancel", "vendor", "customer", "platform"):
        api("orders", "/cart/items?channel=wholesale", "POST", {**data["item"], "qty": 10}, buyer)
        order = api("orders", "/checkout", "POST", data["checkout"], buyer)
        oid, shipment = order["id"], order["vendor_orders"][0]["id"]
        payment = api("payments", "/pay", "POST", {"order_id": oid, "gateway_code": "fake"}, buyer)
        assert "paid=" in api("payments", "/callback?" + urlparse(payment["redirect_url"]).query, status=302)
        states = ("rejected",) if fault == "cancel" else ("accepted", "shipped", "delivered")
        for state in states:
            api("orders", f"/internal/vendor-orders/{shipment}/status", "POST", {
                "vendor_id": data["vendor_id"], "status": state,
                "tracking_code": "123456789012345", "actor": "vendor:qa",
            }, wholesale.ih)
        if fault != "cancel":
            eligible = api("orders", f"/orders/{oid}/return-eligibility", headers=buyer)["suborders"][0]
            line = eligible["items"][0]
            returned = api("orders", f"/orders/{oid}/returns", "POST", {
                "vendor_order_id": shipment, "reason_code": "wrong_item",
                "items": [{"order_item_id": line["order_item_id"], "qty": 1}],
            }, buyer)
            rid = returned["id"]
            # Exercise the actual seller-rejection and admin referral, including the live count.
            api("orders", f"/internal/returns/{rid}/decision", "POST", {
                "vendor_id": data["vendor_id"], "action": "reject", "note": "آزمون پیگیری",
            }, wholesale.ih)
            api("orders", f"/returns/{rid}/escalate", "POST", {"note": "پیگیری درخواست آزمایشی"}, buyer)
            count_path = "/admin/returns/referred-count"
            assert api("orders", count_path, headers=admin)["count"] == 1
            for action in ("approve", "received", "complete"):
                updated = api("orders", f"/admin/returns/{rid}/decision", "POST", {
                    "action": action, "at_fault": fault, "resolution": "refund",
                }, admin)
                assert updated["at_fault"] == fault
            assert api("orders", count_path, headers=admin)["count"] == 0
        api("payments", f"/admin/finance/sync?order_id={oid}", "POST", {}, admin)
        ledger = api("payments", f"/admin/finance/orders/{oid}", headers=admin)
        assert ledger["balanced"]
        assert sum(entry["amount_toman"] for entry in ledger["entries"]) == order["total_toman"]
        refunds = [entry for entry in ledger["entries"] if entry["party"] == "customer" and entry["kind"] == "refund"]
        assert sum(entry["amount_toman"] for entry in refunds) == (order["total_toman"] if fault == "cancel" else 900)
        assert all(entry["channel"] == "wholesale" for entry in ledger["entries"])
        print("PASS balanced wholesale ledger and customer refund:", fault)


if __name__ == "__main__":
    wholesale.run_smoke(settlement_journey)
