"""Phase 3b: settlement feed (orders → payments ledger). Paid orders only, every money-moving change
re-stamps the order, cursor never skips ties."""
from conftest import INTERNAL_HEADERS as IH
import test_phase3a_payments as p3  # noqa: F401  (fixtures + fakes)
from test_phase3a_payments import _cart, _db, _h, client
from app.models import Order, VendorOrder

_setup = p3._setup  # autouse fixture


def _feed(after=None):
    r = client.get("/internal/settlement-feed", params={"after": after} if after else {}, headers=IH)
    assert r.status_code == 200, r.text
    return r.json()


def test_phase3b_settlement_feed():
    assert client.get("/internal/settlement-feed").status_code == 403
    start = _feed()
    while start["more"]:
        start = _feed(start["next"])
    cur = start["next"]
    h = _h("351")
    _cart(h, qty=2)
    o = p3.checkout_with_saved_address(client, "/checkout", json={"shipping_address": "تهران", "vendor_modes": {"21": "vendor_direct"}}, headers=h).json()
    assert all(x["order_id"] != o["id"] for x in _feed(cur)["orders"])          # unpaid → not in the feed
    assert client.post(f"/internal/mark-paid/{o['id']}", headers=IH).status_code == 200
    f = _feed(cur)
    row = next(x for x in f["orders"] if x["order_id"] == o["id"])
    assert row["total_toman"] == o["total_toman"] and row["paid_at"]
    seller = next(v for v in row["vendor_orders"] if v["vendor_id"] == 21)
    assert seller["items_toman"] == 2 * 1999 and seller["commission_toman"] == 340 and seller["vendor_delivers"] is True
    assert seller["shipping_toman"] == 50 and seller["service_fee_toman"] == 0 and not seller["own"]
    assert any(v["own"] for v in row["vendor_orders"])
    cur2 = f["next"]
    assert all(x["order_id"] != o["id"] for x in _feed(cur2)["orders"])         # consumed
    # a sub-order status change re-stamps the order
    db = _db()
    vo = db.query(VendorOrder).filter(VendorOrder.order_id == o["id"], VendorOrder.vendor_id == 21).one()
    vo.status = "rejected"
    db.commit(); db.close()
    again = next(x for x in _feed(cur2)["orders"] if x["order_id"] == o["id"])
    assert next(v for v in again["vendor_orders"] if v["vendor_id"] == 21)["status"] == "rejected"
    # ties on the same timestamp: limit=1 pages through both
    db = _db()
    o_row = db.query(Order).filter(Order.id == o["id"]).one()
    ts = o_row.settlement_touched_at
    other = db.query(Order).filter(Order.paid_at.isnot(None), Order.id != o["id"]).first()
    if other is not None:
        other.settlement_touched_at = ts
        db.query(Order).filter(Order.id == other.id).update({"settlement_touched_at": ts})
        db.query(Order).filter(Order.id == o["id"]).update({"settlement_touched_at": ts})
        db.commit()
        seen, c = [], cur2
        for _ in range(5):
            r = client.get("/internal/settlement-feed", params={"after": c, "limit": 1}, headers=IH).json()
            seen += [x["order_id"] for x in r["orders"]]
            c = r["next"]
            if not r["orders"]:
                break
        assert o["id"] in seen and other.id in seen
    db.close()
    assert client.get(f"/internal/settlement-feed/{o['id']}", headers=IH).json()["order_id"] == o["id"]
    assert client.get("/internal/settlement-feed/999999", headers=IH).status_code == 404
