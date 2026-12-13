"""Phase 3b money invariants: Σ vendor + Σ platform + Σ customer refunds = paid, for every scenario,
plus payable timing, idempotent rebuilds, adjustments after payout, payout batches + CSV, refunds."""
import json
from datetime import datetime, timedelta, timezone

import jwt
import pytest

import test_payments as base
from test_payments import client
from app import finance as finance_api
from app import ledger as L
from app.config import settings
from app.models import LedgerEntry, Payment, Payout, PayoutItem
from conftest import INTERNAL_HEADERS as IH

ADM = {"Authorization": "Bearer " + jwt.encode({"sub": "1", "role": "super_admin", "type": "access", "name": "مدیر"}, "test-secret", algorithm="HS256")}
NOW = datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc)
_seq = iter(range(5000, 99999))

CUSTOMER = {"Authorization": "Bearer " + jwt.encode(
    {"sub": "73", "role": "customer", "type": "access"}, "test-secret", algorithm="HS256"
)}


def _db():
    return next(base.app.dependency_overrides[base.get_db]())


def test_legacy_payout_writes_are_blocked_only_when_vendor_wallet_is_enabled(monkeypatch):
    monkeypatch.setattr(settings, "feature_wallet", True)
    monkeypatch.setattr(settings, "feature_wallet_vendor", True)
    assert client.post("/admin/payouts", json={"vendor_ids": [1]}, headers=ADM).status_code == 409
    assert client.post("/admin/payouts/1/cancel", headers=ADM).status_code == 409
    assert client.post("/admin/payouts/1/items/1/paid", json={"bank_reference": "BANK-123"}, headers=ADM).status_code == 409
    # The legacy CSV remains available during the wallet cutover.
    db = _db()
    legacy = Payout(created_by="legacy-csv-test")
    db.add(legacy)
    db.commit()
    assert client.get(f"/admin/payouts/{legacy.id}/csv", headers=ADM).status_code == 200
    db.close()


def test_internal_vendor_balance_feed_is_read_only_and_requires_internal_token():
    db = _db()
    vendor_id = 987_654_321
    key = f"internal-balance-feed-{next(_seq)}"
    db.add_all([
        LedgerEntry(ref_key=f"{key}:pending", order_id=0, party="vendor", vendor_id=vendor_id,
                    kind="sale", amount_toman=120, status="pending"),
        LedgerEntry(ref_key=f"{key}:payable", order_id=0, party="vendor", vendor_id=vendor_id,
                    kind="sale", amount_toman=450, status="payable"),
        LedgerEntry(ref_key=f"{key}:payout", order_id=0, party="vendor", vendor_id=vendor_id,
                    kind="sale", amount_toman=30, status="in_payout"),
        LedgerEntry(ref_key=f"{key}:paid", order_id=0, party="vendor", vendor_id=vendor_id,
                    kind="sale", amount_toman=80, status="paid"),
    ])
    db.commit()
    before_count = db.query(LedgerEntry).count()

    assert client.get("/internal/finance/balances").status_code == 403
    response = client.get("/internal/finance/balances", headers=IH)

    assert response.status_code == 200
    vendor = next(row for row in response.json()["vendors"] if row["vendor_id"] == vendor_id)
    assert vendor["balances"] == {"pending": 120, "payable": 450, "in_payout": 30, "paid": 80}
    assert db.query(LedgerEntry).count() == before_count
    db.close()


def test_wallet_customer_refund_is_idempotent_and_cannot_be_paid_again():
    db = _db()
    o = order([vo(73, 20_000, status="cancelled")])
    L.sync_order(db, o, now=NOW)
    db.commit()
    due = db.query(LedgerEntry).filter_by(order_id=o["order_id"], party="customer", status="refund_due").one()

    claim = client.post(f"/internal/ledger/entries/{due.id}/wallet-refunded", json={"txn_id": 987}, headers=IH)
    assert claim.status_code == 200 and claim.json()["reference"] == "wallet:987"
    assert client.post(f"/internal/ledger/entries/{due.id}/wallet-refunded", json={"txn_id": 987}, headers=IH).status_code == 200
    assert client.post(f"/admin/refunds/entries/{due.id}/done", json={"reference": "BANK-REFUND-1"}, headers=ADM).status_code == 409

    db.expire_all()
    current = db.get(LedgerEntry, due.id)
    assert current.status == "refunded" and current.reference == "wallet:987"
    db.close()


def test_customer_refunds_endpoint_shows_only_the_current_customer_wallet_refunds():
    db = _db()
    o = order([vo(73, 20_000, status="cancelled")])
    L.sync_order(db, o, now=NOW)
    db.commit()
    due = db.query(LedgerEntry).filter_by(order_id=o["order_id"], party="customer", status="refund_due").one()
    due.status, due.reference = "refunded", "wallet:987"
    db.add(Payment(order_id=o["order_id"], purpose="order", user_id=73, amount_toman=20_000,
                   gateway_code="fake", status="paid"))
    wallet_order = order([vo(73, 10_000, status="cancelled")])
    L.sync_order(db, wallet_order, now=NOW)
    db.commit()
    wallet_due = db.query(LedgerEntry).filter_by(
        order_id=wallet_order["order_id"], party="customer", status="refund_due",
    ).one()
    wallet_due.status, wallet_due.reference = "refunded", "wallet:988"
    db.add(Payment(order_id=wallet_order["order_id"], purpose="order", user_id=73, amount_toman=10_000,
                   gateway_code="wallet", status="paid"))
    pending = Payment(order_id=0, purpose="wallet_topup", user_id=73, amount_toman=500,
                      gateway_code="fake", status="paid_needs_refund")
    hidden = Payment(order_id=0, purpose="wallet_topup", user_id=74, amount_toman=700,
                     gateway_code="fake", status="paid_needs_refund")
    db.add_all((pending, hidden))
    db.commit()

    response = client.get("/me/refunds", headers=CUSTOMER)
    assert response.status_code == 200
    body = response.json()
    ledger_by_order = {row["order_id"]: row for row in body["ledger"]}
    assert ledger_by_order[o["order_id"]]["entry_id"] == due.id
    assert ledger_by_order[o["order_id"]]["transaction_id"] == 987
    assert ledger_by_order[o["order_id"]]["can_return_to_card"] is True
    assert ledger_by_order[wallet_order["order_id"]]["entry_id"] == wallet_due.id
    assert ledger_by_order[wallet_order["order_id"]]["transaction_id"] == 988
    assert ledger_by_order[wallet_order["order_id"]]["can_return_to_card"] is False
    assert [row["id"] for row in body["payments"]] == [pending.id]
    db.close()


def test_customer_can_route_paid_needs_refund_to_wallet_and_admin_cannot_pay_again(monkeypatch):
    calls = []

    class Response:
        status_code = 200

        @staticmethod
        def json():
            return {"transaction_id": 4321}

    class Client:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, **kwargs):
            calls.append((url, kwargs["json"]))
            return Response()

    monkeypatch.setattr(finance_api.httpx, "Client", Client)
    monkeypatch.setattr(settings, "feature_wallet", True)
    monkeypatch.setattr(settings, "feature_wallet_customer_topup", True)
    db = _db()
    payment = Payment(order_id=0, purpose="wallet_topup", user_id=73, amount_toman=500,
                      gateway_code="fake", status="paid_needs_refund")
    db.add(payment)
    db.commit()
    result = client.post(f"/me/refunds/payments/{payment.id}/wallet", headers=CUSTOMER)
    assert result.status_code == 200 and result.json()["transaction_id"] == 4321
    assert calls == [(f"http://wallet:8000/internal/holders/customer/73/payment-refunds/{payment.id}",
                      {"amount_toman": 500})]
    replay = client.post(f"/me/refunds/payments/{payment.id}/wallet", headers=CUSTOMER)
    assert replay.status_code == 200 and replay.json()["transaction_id"] == 4321
    assert len(calls) == 1
    db.expire_all()
    current = db.get(Payment, payment.id)
    assert current.status == "refunded" and current.note == "wallet:4321"
    blocked = client.post(f"/admin/refunds/payments/{payment.id}/done", json={"reference": "BANK-123"}, headers=ADM)
    assert blocked.status_code == 409 and blocked.json()["detail"]["code"] == "wallet_refunded"
    db.close()


def test_customer_card_choice_reopens_the_existing_admin_refund_entry():
    db = _db()
    o = order([vo(73, 20_000, status="cancelled")])
    L.sync_order(db, o, now=NOW)
    db.commit()
    due = db.query(LedgerEntry).filter_by(order_id=o["order_id"], party="customer", status="refund_due").one()
    claimed = client.post(f"/internal/ledger/entries/{due.id}/wallet-refunded", json={"txn_id": 765}, headers=IH)
    assert claimed.status_code == 200
    selected = client.post("/internal/ledger/entries/wallet-card-selected",
                           json={"ref_key": due.ref_key, "txn_id": 765}, headers=IH)
    assert selected.status_code == 200 and selected.json()["reference"] == "wallet-card:765"
    replay = client.post("/internal/ledger/entries/wallet-card-selected",
                         json={"ref_key": due.ref_key, "txn_id": 765}, headers=IH)
    assert replay.status_code == 200
    done = client.post(f"/admin/refunds/entries/{due.id}/done", json={"reference": "BANK-765"}, headers=ADM)
    assert done.status_code == 200 and done.json()["reference"] == "BANK-765"
    db.close()


def test_admin_card_refund_finishes_wallet_clearing(monkeypatch):
    calls = []

    class Response:
        status_code = 200

        @staticmethod
        def json():
            return {"status": "paid"}

    class Client:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, **kwargs):
            calls.append((url, kwargs["json"]))
            return Response()

    monkeypatch.setattr(finance_api.httpx, "Client", Client)
    db = _db()
    payment = Payment(order_id=0, purpose="wallet_topup", user_id=73, amount_toman=500,
                      gateway_code="fake", status="paid_needs_refund", note="wallet-card:765")
    db.add(payment)
    db.commit()
    result = client.post(f"/admin/refunds/payments/{payment.id}/done", json={"reference": "BANK-765"}, headers=ADM)
    assert result.status_code == 200 and result.json()["status"] == "refunded"
    assert calls == [(f"http://wallet:8000/internal/holders/customer/73/payment-refunds/{payment.id}/card-paid",
                      {"txn_id": 765})]
    db.close()


def test_ledger_export_applies_a_commit_lag(monkeypatch):
    db = _db()
    o = order([vo(74, 15_000, status="delivered", delivered=NOW - timedelta(days=30))])
    L.sync_order(db, o, now=NOW)
    db.commit()
    row = db.query(LedgerEntry).filter_by(order_id=o["order_id"], party="vendor").first()
    row.updated_at = datetime.now(timezone.utc) - timedelta(seconds=30)
    db.commit()
    monkeypatch.setattr(settings, "ledger_export_lag_sec", 60)
    recent = client.get("/internal/ledger/export", headers=IH, params={"after_id": 0, "limit": 500}).json()
    assert row.ref_key not in {entry["ref_key"] for entry in recent["entries"]}

    row.updated_at = datetime.now(timezone.utc) - timedelta(seconds=120)
    db.commit()
    stable = client.get("/internal/ledger/export", headers=IH, params={"after_id": 0, "limit": 500}).json()
    exported = next(entry for entry in stable["entries"] if entry["ref_key"] == row.ref_key)
    assert exported["reference"] == ""
    row.reference = None
    with db.no_autoflush:
        missing_reference = client.get(
            "/internal/ledger/export", headers=IH, params={"after_id": 0, "limit": 500},
        ).json()
    missing_exported = next(entry for entry in missing_reference["entries"] if entry["ref_key"] == row.ref_key)
    assert missing_exported["reference"] == ""
    db.rollback()
    db.close()


def vo(vid, items, *, c=0, f=0, ship=0, mode="vendor_direct", status="delivered", delivered=None, own=False):
    return {"id": next(_seq), "vendor_id": vid, "status": status, "fulfillment_mode": mode, "own": own,
            "vendor_delivers": mode in ("vendor_direct", "in_person_pickup"), "items_toman": items, "commission_toman": c,
            "service_fee_toman": f, "shipping_toman": ship, "delivered_at": delivered.isoformat() if delivered else None}


def order(vos, *, discount=0, vat=0, store_ship=0, returns=None):
    total = sum(v["items_toman"] + v["shipping_toman"] for v in vos) - discount + vat + store_ship
    return {"order_id": next(_seq), "total_toman": total, "discount_toman": discount, "vat_toman": vat, "shipping_toman": store_ship,
            "vendor_orders": vos, "returns": returns or []}


def alloc(rows):
    b = {"vendor": 0, "platform": 0, "customer": 0}
    for r in rows.values():
        b[r["party"]] += r["amount"]
    return b


def check(o):
    b = alloc(L.desired(o))
    assert b["vendor"] + b["platform"] + b["customer"] == o["total_toman"], (b, o["total_toman"])
    return b


def test_internal_club_ledger_pair_is_idempotent_and_uses_order_zero():
    payload = {"ref_key": "club:rebate:4401:140509", "vendor_id": 4401, "kind": "club_rebate",
               "amount_toman": 1250, "direction": "credit", "note_fa": "بازپرداخت کمیسیون", "channel": "retail"}
    first = client.post("/internal/ledger/club-entries", json=payload, headers=IH)
    again = client.post("/internal/ledger/club-entries", json=payload, headers=IH)
    assert first.status_code == 200 and first.json()["created"] is True
    assert again.status_code == 200 and again.json()["created"] is False
    db = _db()
    rows = db.query(LedgerEntry).filter(LedgerEntry.ref_key.like("club:rebate:4401:140509:%")).all()
    assert len(rows) == 2
    by_party = {row.party: row for row in rows}
    assert by_party["vendor"].order_id == by_party["platform"].order_id == 0
    assert by_party["vendor"].amount_toman == 1250 and by_party["vendor"].status == "payable"
    assert by_party["platform"].amount_toman == -1250
    db.close()


def test_phase3b_invariants_across_scenarios():
    d = NOW - timedelta(days=10)
    # 1. two sellers + platform own line, discount, VAT, store shipping, fixed fee on the fulfilment seller
    a = vo(21, 100_000, c=8_500, ship=20_000, delivered=d)
    b = vo(22, 50_000, c=6_000, f=7_000, ship=15_000, mode="platform_fulfilment", delivered=d)
    p = vo(1, 30_000, ship=10_000, mode="platform_warehouse", own=True)
    o = order([a, b, p], discount=12_000, vat=9_000, store_ship=5_000)
    bal = check(o)
    # seller A: items − commission + own shipping ; seller B: items − commission − fixed fee (platform ships)
    assert bal["vendor"] == (100_000 - 8_500 + 20_000) + (50_000 - 6_000 - 7_000)
    assert bal["platform"] == 8_500 + 6_000 + 7_000 + 15_000 + 30_000 + 10_000 + (9_000 - 12_000 + 5_000)
    assert bal["customer"] == 0
    # 2. one seller sub-order cancelled after payment → refund incl. its share of the order-level amount
    a2 = vo(21, 60_000, c=3_000, ship=10_000, status="cancelled")
    b2 = vo(22, 40_000, c=2_000, ship=0, delivered=d)
    o2 = order([a2, b2], discount=10_000, vat=0)
    bal = check(o2)
    assert bal["customer"] == 60_000 + 10_000 + (-10_000 * 60_000) // 100_000
    assert bal["vendor"] == 40_000 - 2_000
    # 3. return: seller fault, refund = items only → seller debited, commission given back
    a3 = vo(21, 200_000, c=20_000, ship=30_000, delivered=d)
    r = {"id": next(_seq), "vendor_order_id": a3["id"], "vendor_id": 21, "status": "refunded", "resolution": "refund", "at_fault": "vendor",
         "cost_bearer": "vendor", "refund_toman": 100_000, "refund_status": "refunded", "refund_reference": "BANK-1",
         "items": [{"order_item_id": 1, "qty": 1, "unit_price_toman": 100_000, "commission_rate_bp": 1000}]}
    o3 = order([a3], returns=[r])
    bal = check(o3)
    assert bal["customer"] == 100_000 and bal["vendor"] == 200_000 - 20_000 + 30_000 - 100_000 + 10_000
    # 4. refund above item value (shipping refunded too): extra charged to cost_bearer
    r4 = dict(r, id=next(_seq), refund_toman=130_000, cost_bearer="platform")
    o4 = order([vo(21, 200_000, c=20_000, ship=30_000, delivered=d)], returns=[dict(r4, vendor_order_id=None)])
    o4["returns"][0]["vendor_order_id"] = o4["vendor_orders"][0]["id"]
    bal = check(o4)
    assert bal["customer"] == 130_000
    # 5. platform at fault → platform bears the whole refund, seller untouched
    a5 = vo(21, 80_000, c=8_000, mode="platform_fulfilment", f=5_000, delivered=d)
    r5 = dict(r, id=next(_seq), vendor_order_id=a5["id"], at_fault="platform", refund_toman=80_000)
    bal = check(order([a5], returns=[r5]))
    assert bal["vendor"] == 80_000 - 8_000 - 5_000
    # 6. replacement or rejected return → no money moves
    r6 = dict(r, id=next(_seq), vendor_order_id=a5["id"], resolution="replace")
    check(order([vo(21, 10_000, c=1_000, delivered=d)], returns=[r6]))
    # 7. everything cancelled → whole payment refunded
    bal = check(order([vo(21, 10_000, c=500, ship=2_000, status="rejected"), vo(22, 5_000, status="cancelled")], vat=1_500))
    assert bal["customer"] == 18_500 and bal["vendor"] == 0


def test_phase3b_sync_idempotent_payable_and_adjustment_after_payout(monkeypatch):
    db = _db()
    a = vo(31, 100_000, c=10_000, ship=20_000, delivered=NOW - timedelta(days=3))
    o = order([a])
    assert L.sync_order(db, o, now=NOW) > 0
    db.commit()
    assert L.sync_order(db, o, now=NOW) == 0                      # idempotent
    rows = db.query(LedgerEntry).filter(LedgerEntry.order_id == o["order_id"], LedgerEntry.party == "vendor").all()
    assert {r.status for r in rows} == {"pending"}                # delivered 3 days ago < 7-day window
    assert L.order_balance(db, o["order_id"])["total"] == o["total_toman"]
    assert L.promote(db, now=NOW + timedelta(days=5)) == len(rows)
    db.commit()
    # open return holds the money again (payable_at cleared) until it is decided
    o["returns"] = [{"id": 9001, "vendor_order_id": a["id"], "vendor_id": 31, "status": "requested", "resolution": "", "at_fault": "",
                     "cost_bearer": "", "refund_toman": 0, "refund_status": "none", "items": []}]
    L.sync_order(db, o, now=NOW + timedelta(days=5)); db.commit()
    assert {r.status for r in db.query(LedgerEntry).filter(LedgerEntry.order_id == o["order_id"], LedgerEntry.party == "vendor")} == {"pending"}
    o["returns"][0].update(status="rejected")
    L.sync_order(db, o, now=NOW + timedelta(days=5)); db.commit()
    assert {r.status for r in db.query(LedgerEntry).filter(LedgerEntry.order_id == o["order_id"], LedgerEntry.party == "vendor")} == {"payable"}
    # payout batch → CSV → bank reference
    monkeypatch.setattr("app.finance.vendor_accounts", lambda ids: {31: {"shop_name_fa": "=فروشگاه تست", "holder_name": "علی", "iban": "IR000000000000000000000031"}})
    p = client.post("/admin/payouts", json={"note": "هفتگی", "vendor_ids": [31]}, headers=ADM)
    assert p.status_code == 200, p.text
    p = p.json(); item = p["items"][0]
    assert item["amount_toman"] == 110_000 and item["breakdown"] == {"sales": 100_000, "commission": -10_000, "service_fees": 0, "shipping": 20_000, "refunds": 0, "adjustments": 0}
    assert client.post("/admin/payouts", json={"vendor_ids": [31]}, headers=ADM).status_code == 409   # nothing left
    csv = client.get(f"/admin/payouts/{p['id']}/csv", headers=ADM)
    assert csv.status_code == 200 and csv.text.startswith("\ufeff") and "IR000000000000000000000031" in csv.text and "'=فروشگاه تست" in csv.text
    assert client.post(f"/admin/payouts/{p['id']}/items/{item['id']}/paid", json={"bank_reference": "x"}, headers=ADM).status_code == 422
    r = client.post(f"/admin/payouts/{p['id']}/items/{item['id']}/paid", json={"bank_reference": "PAYA-123"}, headers=ADM).json()
    assert r["status"] == "paid" and r["items"][0]["bank_reference"] == "PAYA-123"
    db.expire_all()
    assert {e.status for e in db.query(LedgerEntry).filter(LedgerEntry.order_id == o["order_id"], LedgerEntry.party == "vendor")} == {"paid"}
    # a return refunded after payout → new payable debit rows (balance may go negative, carried to next batch)
    o["returns"][0].update(status="refunded", resolution="refund", at_fault="customer", cost_bearer="vendor", refund_toman=50_000,
                           refund_status="refunded", refund_reference="R-1",
                           items=[{"order_item_id": 1, "qty": 1, "unit_price_toman": 50_000, "commission_rate_bp": 1000}])
    L.sync_order(db, o, now=NOW + timedelta(days=9)); db.commit()
    assert L.order_balance(db, o["order_id"])["total"] == o["total_toman"]
    fin = client.get("/internal/vendors/31/finance", headers=base.IH if hasattr(base, "IH") else {"X-Internal-Token": "test-internal-token"}).json()
    assert fin["balances"]["paid"] == 110_000 and fin["balances"]["payable"] == -50_000 + 5_000
    assert fin["totals"]["refunds"] == -45_000 and "روز" in fin["rules"]["note_fa"]
    # sub-order cancelled after its rows were paid → adjustments, never edits of paid rows
    a["status"] = "cancelled"
    L.sync_order(db, o, now=NOW + timedelta(days=10)); db.commit()
    adj = db.query(LedgerEntry).filter(LedgerEntry.order_id == o["order_id"], LedgerEntry.kind == "adjustment").all()
    assert adj and all(e.status == "payable" for e in adj)
    assert L.order_balance(db, o["order_id"])["total"] == o["total_toman"]
    db.close()


def test_phase3b_admin_views_cancel_batch_and_refunds(monkeypatch):
    db = _db()
    o = order([vo(41, 70_000, c=7_000, f=3_000, mode="platform_fulfilment", delivered=NOW - timedelta(days=30)),
               vo(42, 20_000, status="cancelled")])
    L.sync_order(db, o, now=datetime.now(timezone.utc)); db.commit()
    s = client.get("/admin/finance/summary", headers=ADM).json()
    assert any(v["vendor_id"] == 41 and v["payable"] == 60_000 for v in s["vendors"]) and s["refunds_due_count"] >= 1
    assert client.get("/admin/finance/summary").status_code in (401, 403)
    monkeypatch.setattr("app.finance.vendor_accounts", lambda ids: {})
    p = client.post("/admin/payouts", json={"vendor_ids": [41]}, headers=ADM).json()
    c = client.post(f"/admin/payouts/{p['id']}/cancel", headers=ADM).json()
    assert c["status"] == "cancelled"
    db.expire_all()
    assert {e.status for e in db.query(LedgerEntry).filter(LedgerEntry.vendor_id == 41, LedgerEntry.party == "vendor")} == {"payable"}
    rf = client.get("/admin/refunds", headers=ADM).json()
    due = next(e for e in rf["ledger"] if e["order_id"] == o["order_id"])
    assert due["amount_toman"] == 20_000 and due["status"] == "refund_due"
    assert client.post(f"/admin/refunds/entries/{due['id']}/done", json={"reference": "SATNA-9"}, headers=ADM).json()["status"] == "refunded"
    assert client.post(f"/admin/refunds/entries/{due['id']}/done", json={"reference": "SATNA-9"}, headers=ADM).status_code == 409
    # re-sync keeps the refund marked done
    L.sync_order(db, o); db.commit(); db.expire_all()
    assert db.get(LedgerEntry, due["id"]).status == "refunded"
    al = client.get(f"/admin/finance/orders/{o['order_id']}", headers=ADM).json()
    assert al["balance"]["total"] == o["total_toman"]
    db.close()


def test_wholesale_channel_preserves_allocations_and_csv(monkeypatch):
    with _db() as db:
        warehouse = vo(1, 200_000, mode="platform_warehouse", own=True)
        seller = vo(141, 100_000, c=5000, f=3000, mode="platform_fulfilment", delivered=NOW - timedelta(days=30))
        payload = {**order([warehouse, seller]), "channel": "wholesale"}
        check(payload)
        assert L.sync_order(db, payload, now=NOW) > 0
        db.commit()
        assert L.sync_order(db, payload, now=NOW) == 0
        assert L.order_balance(db, payload["order_id"])["total"] == payload["total_toman"]
        entries = db.query(LedgerEntry).filter_by(order_id=payload["order_id"]).all()
        assert {entry.channel for entry in entries} == {"wholesale"}
        assert {entry.amount_toman for entry in entries if entry.kind == "service_fee"} == {3000, -3000}

    assert client.get("/admin/finance/entries", headers=ADM, params={
        "channel": "retail", "order_id": payload["order_id"],
    }).json()["entries"] == []
    monkeypatch.setattr("app.finance.vendor_accounts", lambda ids: {
        141: {"shop_name_fa": "فروشگاه آزمون", "iban": "IR000000000000000000000141"},
    })
    batch = client.post("/admin/payouts", json={"vendor_ids": [141]}, headers=ADM).json()
    report = client.get(f"/admin/payouts/{batch['id']}/csv", headers=ADM)
    assert report.status_code == 200 and "کانال فروش" in report.text and "wholesale" in report.text

