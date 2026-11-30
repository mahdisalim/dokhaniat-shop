"""Verified review and scoring projections on a disposable development stack."""
import subprocess
from urllib.parse import urlparse

import phase2c_journey as wholesale
from phase2c_stack import ROOT, python


def rating_journey(stack, *, check_failure=False):
    data = wholesale.journey(stack, check_failure=check_failure)
    _, _, docker, environments = stack
    call = wholesale.call
    vendor = data["vendor_id"]
    buyer, seller, admin = data["buyer"], data["seller"], data["admin"]
    call("vendor", data["decision"], "POST", {"action": "reactivate"}, seller)
    call("vendor", f"/offers/{data['offer_id']}", "PATCH", {"stock": 240}, seller)

    def pay_order():
        call("orders", "/cart/items?channel=wholesale", "POST", {**data["item"], "qty": 10}, buyer)
        order = call("orders", "/checkout", "POST", data["checkout"], buyer)
        gateway = call("payments", "/pay", "POST", {"order_id": order["id"], "gateway_code": "fake"}, buyer)
        assert "paid=" in call("payments", "/callback?" + urlparse(gateway["redirect_url"]).query, status=302)
        return order["vendor_orders"][0]["id"]

    def transition(shipment, status):
        call("orders", f"/internal/vendor-orders/{shipment}/status", "POST", {
            "vendor_id": vendor, "status": status, "tracking_code": "123456789012345", "actor": "vendor:qa",
        }, wholesale.ih)

    late = pay_order()
    transition(late, "accepted")
    subprocess.run(docker + ["psql", "-U", "postgres", "-d", "orders", "-q", "-v", "ON_ERROR_STOP=1",
                             "-c", f"UPDATE vendor_orders SET sla_due_at = now() - interval '1 hour' WHERE id={int(late)}"],
                   check=True)
    transition(late, "shipped")
    transition(late, "delivered")
    transition(pay_order(), "rejected")

    review_path = f"/orders/{data['order_id']}/vendor-orders/{data['shipment']}/review"
    review = call("orders", review_path, "POST", {"stars": 4, "comment": "تحویل شد"}, buyer, 201)
    assert not call("orders", f"/public/vendors/{vendor}/reviews")
    call("orders", f"/admin/seller-reviews/{review['id']}/approve-comment", "POST", {}, admin)
    assert call("orders", f"/public/vendors/{vendor}/reviews")[0]["stars"] == 4
    # Evaluate after both delivery deadlines, without changing system or application clocks.
    subprocess.run([python("orders"), "-c", """
from datetime import datetime, timedelta, timezone
from app.db import SessionLocal
from app.seller_rating import run_batch
from app.vendor_orders import deliver_pending
from app.models import Order, VendorOrder
from app.seller_reviews import check_historical_identities
import os
with SessionLocal() as db:
    stamp = datetime.now(timezone.utc)
    historical = Order(user_id=int(os.environ["QA_OWNER"]), paid_at=stamp - timedelta(days=30))
    db.add(historical)
    db.flush()
    shipment = VendorOrder(order_id=historical.id, vendor_id=int(os.environ["QA_VENDOR"]), status="delivered",
                          delivered_at=stamp - timedelta(days=21))
    db.add(shipment)
    db.commit()
    assert not shipment.self_dealing
    check_historical_identities(db, stamp)
    db.refresh(shipment)
    assert shipment.self_dealing and not shipment.review_prompt_at
    run_batch(db, datetime.now(timezone.utc) + timedelta(days=8))
    deliver_pending(db)
"""], env={**environments["orders"], "QA_VENDOR": str(vendor),
               "QA_OWNER": str(wholesale.jwt.decode(seller["Authorization"][7:], options={"verify_signature": False})["sub"])}, cwd=ROOT/"services/orders", check=True)
    public = call("orders", f"/public/vendors/{vendor}/score")
    assert not public["is_new"] and public["reviews_n"] == 1
    assert public["on_time_pct"] == 50 and public["cancel_pct"] == 33, public
    prompts = call("orders", "/me/reviews/prompts", headers=buyer)
    assert [prompt["id"] for prompt in prompts] == [late]
    assert public["distribution"] == [0, 0, 0, 1, 0]
    print("PASS historical owner excluded without submitting a review; single review reminder and distribution")
    panel = wholesale.poll(lambda: (call("vendor", "/me/score", headers=seller) or {}).get("score"))
    assert panel == public["score"]
    summary = call("catalog", f"/products/{data['item']['product_id']}/offers?channel=wholesale")
    assert any(row["vendor"]["rating_score"] == public["score"] for row in summary)
    print("PASS on-time and late dispatch, vendor cancellation, verified review, seller and catalog scores")


if __name__ == "__main__":
    wholesale.run_smoke(rating_journey)
