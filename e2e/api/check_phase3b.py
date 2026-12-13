#!/usr/bin/env python3
"""Live checks for phase 3 business features: #23 shipping/VAT/official invoice, #27 timing,
#36 paging/date filters/exports/legacy upload removed, #37 bulk status + CSV, back-in-stock alerts.

QA data only (qa.*@example.com, QA- SKUs). The commerce settings are switched to QA test values
for a few seconds and ALWAYS restored to what they were. Never prints secrets.
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(__file__))
import qa_lib  # noqa: E402
from qa_lib import ADMIN_HOST, complete_signup, detail_fa, load_meta, rec, req, save_meta, summary  # noqa: E402

ADMIN_FILE = os.environ.get("ADMIN_FILE", "/tmp/qa-admin.json")
TAG = uuid.uuid4().hex[:8]
TODAY = (datetime.now(timezone.utc) + timedelta(hours=3, minutes=30)).strftime("%Y-%m-%d")


def H(name: str) -> str:
    raw = qa_lib.LAST_RAW["h"]
    return (raw.get(name) or "") if raw is not None else ""


def raw_get(path, headers, host=ADMIN_HOST):
    import urllib.request
    r = urllib.request.Request(f"{qa_lib.BASE}{path}", headers={"Host": host, **headers})
    try:
        with urllib.request.urlopen(r, timeout=30) as resp:
            return resp.status, resp.read(), dict(resp.headers)
    except Exception as e:  # noqa: BLE001
        return getattr(e, "code", 0), b"", {}


def signup(meta, label):
    email = f"qa.p3b{label}.{TAG}@example.com"
    pw = uuid.uuid4().hex + "Aa1!"
    c, out, _ = req("/api/auth/register/verified/request", "POST", {"identifier": email})
    meta["emails"].append(email); save_meta(meta)
    dev = out.get("dev_code") if isinstance(out, dict) else None
    c, tok, _ = complete_signup(email, dev or "000000", pw)
    if isinstance(tok, dict) and tok.get("user_id"):
        meta["user_ids"].append(tok["user_id"]); save_meta(meta)
    tok = tok if isinstance(tok, dict) else {}
    return email, pw, {"Authorization": f"Bearer {tok.get('access_token', '')}"}, tok.get("user_id")


def pay(oid, uh) -> bool:
    c, pay, _ = req("/api/payments/pay", "POST", {"order_id": oid, "gateway_code": "fake"}, uh)
    if c != 200 or not isinstance(pay, dict) or not pay.get("authority"):
        return False
    req(f"/api/payments/callback?Authority={pay['authority']}&Status=OK&order_id={oid}", follow=False)
    c, o, _ = req(f"/api/orders/orders/{oid}", headers=uh)
    return isinstance(o, dict) and bool(o.get("paid_at"))


def main() -> int:
    meta = load_meta()
    adm = json.load(open(ADMIN_FILE))
    ah = {"Authorization": f"Bearer {adm['access_token']}"}

    email, pw, uh, uid = signup(meta, "c")
    rec("setup QA customer", bool(uid))

    # ---------- #27 login miss uses a dummy hash (timing) ----------
    t0 = time.monotonic(); c1, _, _ = req("/api/auth/login", "POST", {"identifier": f"qa.nouser.{TAG}@example.com", "password": "x" * 12}); t_miss = time.monotonic() - t0
    t0 = time.monotonic(); c2, _, _ = req("/api/auth/login", "POST", {"identifier": email, "password": "wrong-" + TAG}); t_bad = time.monotonic() - t0
    rec("#27 unknown user and wrong password both 401", c1 == 401 and c2 == 401, f"{c1}/{c2}")
    rec("#27 unknown-user login is not measurably faster", t_miss > 0.4 * t_bad, f"miss={t_miss*1000:.0f}ms bad={t_bad*1000:.0f}ms")
    c, tok, _ = req("/api/auth/login", "POST", {"identifier": email, "password": pw})
    rec("#27 correct login still works", c == 200 and isinstance(tok, dict) and tok.get("access_token"), f"http {c}")

    # ---------- QA product ----------
    c, cats, _ = req("/api/catalog/categories")
    sub_id = next((s["id"] for cat in (cats or []) for s in (cat.get("subcategories") or []) if s.get("id")), None)
    c, prod, _ = req("/api/catalog/admin/products", "POST", {
        "sku": f"QA-P3B-{TAG}", "name_fa": "کالای آزمایشی فاز۳", "price_toman": 100000, "stock": 2,
        "subcategory_id": sub_id, "is_active": True}, ah, host=ADMIN_HOST)
    if not rec("setup QA product", c in (200, 201) and isinstance(prod, dict) and prod.get("id"), f"http {c}"):
        return summary()
    pid = prod["id"]; meta["product_ids"].append(pid); save_meta(meta)

    # ---------- #36 legacy upload endpoint removed ----------
    c, _, _ = req(f"/api/catalog/admin/products/{pid}/image", "POST", raw_body=b"x", headers={**ah, "Content-Type": "application/octet-stream"}, host=ADMIN_HOST)
    rec("#36 legacy /admin/products/{id}/image removed", c in (404, 405), f"http {c}")

    # ---------- #23 commerce settings ----------
    c, orig, _ = req("/api/orders/admin/commerce-settings", headers=ah, host=ADMIN_HOST)
    ok = rec("#23 admin can read commerce settings", c == 200 and isinstance(orig, dict) and "vat" in orig, f"http {c}")
    if not ok:
        return summary()
    live_off = not orig["shipping"]["enabled"] and not orig["vat"]["enabled"] and not orig["official_invoice"]["enabled"]
    rec("#23 live defaults are OFF (no invented rates)", live_off, "already configured by admin" if not live_off else "")
    c, cfg, _ = req("/api/orders/checkout-config")
    rec("#23 public checkout-config", c == 200 and isinstance(cfg, dict), f"http {c}")
    c, q0, _ = req("/api/orders/checkout-quote", "POST", {"items_total_toman": 100000, "discount_toman": 0})
    if live_off:
        rec("#23 with defaults total = items (unchanged)", c == 200 and q0.get("total_toman") == 100000 and q0.get("vat_toman") == 0 and q0.get("shipping_toman") == 0, json.dumps(q0)[:160])

    qa_cfg = {
        "shipping": {"enabled": True, "methods": [{"code": "qa-post", "label_fa": "QA پست", "fee_toman": 50000, "free_over_toman": None, "note_fa": "", "active": True}]},
        "vat": {"enabled": True, "percent": 10, "apply_to_shipping": False, "label_fa": "مالیات بر ارزش افزوده"},
        "official_invoice": {"enabled": True, "seller": {"company_name": f"QA فروشنده {TAG}", "national_id": "", "economic_code": "", "registration_no": "", "address": "", "postal_code": ""}},
    }
    oid1 = oid2 = None
    try:
        c, saved_address, _ = req("/api/orders/addresses", "POST", {
            "full_name": "گیرندهٔ QA", "phone": "09121230000", "city": "تهران",
            "line1": "نشانی آزمایشی", "postal_code": "1234567890", "is_default": True,
        }, uh)
        if not rec("#07-L saved checkout address", c == 200 and isinstance(saved_address, dict) and saved_address.get("id"), f"http {c}"):
            return summary()
        checkout_address = {"address_id": saved_address["id"]}
        c, _, _ = req("/api/orders/admin/commerce-settings", "PUT", qa_cfg, ah, host=ADMIN_HOST)
        rec("#23 admin saves shipping/VAT/invoice settings", c == 200, f"http {c}")
        c, q1, _ = req("/api/orders/checkout-quote", "POST", {"items_total_toman": 100000, "discount_toman": 0, "shipping_method": "qa-post"})
        rec("#23 breakdown: 100000 + 50000 ship + 10% VAT on items = 160000",
            c == 200 and q1.get("shipping_toman") == 50000 and q1.get("vat_toman") == 10000 and q1.get("total_toman") == 160000, json.dumps(q1)[:200])
        c, _, _ = req("/api/orders/cart/items", "POST", {"product_id": pid, "qty": 1}, uh)
        c, bad, _ = req("/api/orders/checkout", "POST", {**checkout_address, "shipping_method": "qa-post",
                                                         "buyer": {"buyer_type": "company", "company_name": "QA", "national_id": "123"}}, uh)
        rec("#23 invalid official-invoice buyer rejected in Persian", c == 422 and "شناسه ملی" in detail_fa(bad), f"http {c} {detail_fa(bad)[:80]}")
        c, o1, _ = req("/api/orders/checkout", "POST", {**checkout_address, "shipping_method": "qa-post",
                                                       "buyer": {"buyer_type": "company", "company_name": f"QA خریدار {TAG}", "national_id": "10101010101", "postal_code": "1234567890"}}, uh)
        ok = rec("#23 checkout applies shipping + VAT", c == 200 and isinstance(o1, dict) and o1.get("total_toman") == 160000
                 and o1.get("vat_toman") == 10000 and o1.get("shipping_toman") == 50000 and o1.get("buyer_type") == "company", f"http {c} {detail_fa(o1) if c != 200 else o1.get('total_toman')}")
        if ok:
            oid1 = o1["id"]; meta["order_ids"].append(oid1); save_meta(meta)
            rec("#23 fake payment of the VAT order", pay(oid1, uh))
            c, body, _ = raw_get(f"/api/orders/orders/{oid1}/invoice.html", uh, host=qa_lib.SHOP_HOST)
            text = body.decode(errors="replace")
            rec("#23 invoice shows seller, buyer, VAT and shipping", c == 200 and f"QA فروشنده {TAG}" in text and f"QA خریدار {TAG}" in text and "مالیات" in text and "ارسال" in text, f"http {c}")
    finally:
        c, _, _ = req("/api/orders/admin/commerce-settings", "PUT", orig, ah, host=ADMIN_HOST)
        c2, back, _ = req("/api/orders/admin/commerce-settings", headers=ah, host=ADMIN_HOST)
        rec("#23 commerce settings restored", c == 200 and back == orig, f"http {c}")
    c, _, _ = req("/api/orders/cart/items", "POST", {"product_id": pid, "qty": 1}, uh)
    c, o2, _ = req("/api/orders/checkout", "POST", checkout_address, uh)
    if rec("#23 after restore: checkout total back to items-only", c == 200 and isinstance(o2, dict) and (not live_off or o2.get("total_toman") == 100000), f"http {c} {(o2 or {}).get('total_toman') if isinstance(o2, dict) else ''}"):
        oid2 = o2["id"]; meta["order_ids"].append(oid2); save_meta(meta)
        rec("fake payment of the 2nd order", pay(oid2, uh))

    # ---------- back-in-stock (both units now reserved -> out of stock) ----------
    c, p, _ = req(f"/api/catalog/products/{pid}")
    rec("stock reserved by the 2 paid orders -> out", isinstance(p, dict) and p.get("stock_status") == "out", str((p or {}).get("stock_status")))
    ae = f"qa.p3balert.{TAG}@example.com"; meta["emails"].append(ae); save_meta(meta)
    c, r1, _ = req(f"/api/catalog/products/{pid}/notify-me", "POST", {"email": ae})
    rec("خبرم کن: email subscribe", c == 200 and isinstance(r1, dict) and r1.get("ok") and not r1.get("duplicate"), f"http {c} {detail_fa(r1)[:60]}")
    c, r2, _ = req(f"/api/catalog/products/{pid}/notify-me", "POST", {"email": ae.upper()})
    rec("خبرم کن: duplicate deduped", c == 200 and r2.get("duplicate"), f"http {c}")
    c, r3, _ = req(f"/api/catalog/products/{pid}/notify-me", "POST", {"phone": "۰۹۹۹۹۹۹۰۰۷۷"})
    rec("خبرم کن: phone (Persian digits) subscribe", c == 200 and r3.get("ok"), f"http {c} {detail_fa(r3)[:60]}")
    c, r4, _ = req(f"/api/catalog/products/{pid}/notify-me", "POST", {"email": "not-an-email"})
    rec("خبرم کن: bad contact -> 422 Persian", c == 422 and detail_fa(r4), f"http {c}")
    c, r5, _ = req("/api/catalog/stock-notify", "POST", {"email": f"qa.p3blegacy.{TAG}@example.com", "product_id": pid})
    meta["emails"].append(f"qa.p3blegacy.{TAG}@example.com"); save_meta(meta)
    rec("خبرم کن: legacy /stock-notify stores in the same table", c == 200 and r5.get("ok"), f"http {c}")
    c, lst, _ = req("/api/catalog/admin/stock-alerts?status=pending", headers=ah, host=ADMIN_HOST)
    mine = [a for a in (lst or {}).get("items", []) if a.get("product_id") == pid]
    rec("خبرم کن: admin sees 3 pending for the product", c == 200 and len(mine) == 3, f"http {c} n={len(mine)}")
    rec("خبرم کن: admin list shows the stored contacts", {a.get("contact") for a in mine} >= {ae, "09999990077"}, str(sorted({a.get("channel") for a in mine})))

    # ---------- #37 bulk status (cancel 1 order -> stock back -> alerts sent) ----------
    ids = [i for i in (oid1, oid2) if i]
    c, br, _ = req("/api/orders/admin/orders/bulk-status", "POST", {"ids": ids, "status": "accepted"}, ah, host=ADMIN_HOST)
    rec("#37 bulk accept 2 orders", c == 200 and sorted(br.get("ok", [])) == sorted(ids) and not br.get("failed"), f"http {c} {json.dumps(br)[:120]}")
    c, br, _ = req("/api/orders/admin/orders/bulk-status", "POST", {"ids": ids, "status": "shipped"}, ah, host=ADMIN_HOST)
    rec("#37 bulk illegal transition reported per order", c == 200 and len(br.get("failed", [])) == len(ids) and not br.get("ok"), f"http {c}")
    since = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    c, br, _ = req("/api/orders/admin/orders/bulk-status", "POST", {"ids": ids[:1], "status": "cancelled", "note": "QA لغو"}, ah, host=ADMIN_HOST)
    rec("#37 bulk cancel with reason", c == 200 and br.get("ok") == ids[:1], f"http {c}")
    time.sleep(1.5)
    c, lst, _ = req("/api/catalog/admin/stock-alerts?status=notified", headers=ah, host=ADMIN_HOST)
    sent = [a for a in (lst or {}).get("items", []) if a.get("product_id") == pid]
    rec("خبرم کن: restock (order cancel) marks all 3 notified", len(sent) == 3, f"n={len(sent)}")
    catalog_log = os.environ.get("QA_CATALOG_LOG")
    if catalog_log:
        logs = Path(catalog_log).read_text()
    else:
        logged = subprocess.run(["docker", "logs", "--since", since, "shop-catalog"], capture_output=True, text=True)
        logs = logged.stdout + logged.stderr
    lines = [ln for ln in logs.splitlines() if "BACK_IN_STOCK" in ln and f"QA-P3B-{TAG}" in ln or ("BACK_IN_STOCK" in ln and f"product={pid}" in ln)]
    rec("خبرم کن: devlog notifier logged, contact masked", len(lines) >= 3 and not any(ae in ln for ln in lines), f"lines={len(lines)}")

    # ---------- #36 paging + date filters, #37 exports ----------
    c, rows, h = req(f"/api/orders/admin/orders?limit=1&date_from={TODAY}&date_to={TODAY}", headers=ah, host=ADMIN_HOST)
    total = int(H("X-Total-Count") or 0)
    rec("#36 orders: limit + date filter + X-Total-Count", c == 200 and isinstance(rows, list) and len(rows) == 1 and total >= 2, f"http {c} total={total}")
    if rows:
        c, rows2, _ = req(f"/api/orders/admin/orders?limit=1&before_id={rows[0]['id']}&date_from={TODAY}", headers=ah, host=ADMIN_HOST)
        rec("#36 orders: before_id cursor pages", c == 200 and (not rows2 or rows2[0]["id"] < rows[0]["id"]), f"http {c}")
    c, rows, _ = req("/api/orders/admin/orders?date_from=2000-01-01&date_to=2000-01-02", headers=ah, host=ADMIN_HOST)
    rec("#36 orders: old date range is empty", c == 200 and rows == [], f"http {c}")
    c, rows, _ = req("/api/orders/admin/orders?date_from=bad", headers=ah, host=ADMIN_HOST)
    rec("#36 bad date -> 422", c == 422, f"http {c}")
    for path, must in (("/api/orders/admin/orders/export.csv", str(oid1 or "")), ("/api/orders/admin/quotes/export.csv", ""), ("/api/auth/admin/users/export.csv", email)):
        c, body, h = raw_get(f"{path}?date_from={TODAY}" if "users" not in path else path, ah)
        txt = body.decode("utf-8", errors="replace")
        rec(f"#37 export {path.split('/')[-2]} CSV (BOM, utf-8)", c == 200 and body[:3] == b"\xef\xbb\xbf" and "csv" in (h.get("Content-Type") or h.get("content-type") or "")
            and (must in txt) and "password" not in txt.lower() and "$2b$" not in txt, f"http {c} {len(body)}B")
    c, rows, _ = req("/api/orders/admin/quotes?limit=2", headers=ah, host=ADMIN_HOST)
    rec("#36 quotes paging header", c == 200 and isinstance(rows, list) and H("X-Total-Count") != "", f"http {c}")
    c, rows, _ = req("/api/orders/admin/consultations?limit=2", headers=ah, host=ADMIN_HOST)
    rec("#36 consultations paging header", c == 200 and isinstance(rows, list) and H("X-Total-Count") != "", f"http {c}")
    c, rows, _ = req("/api/auth/admin/users?limit=2", headers=ah, host=ADMIN_HOST)
    rec("#36 users paging header", c == 200 and isinstance(rows, list) and len(rows) <= 2 and H("X-Total-Count") != "", f"http {c}")
    c, lk, _ = req(f"/api/auth/admin/users/lookup?ids={uid}", headers=ah, host=ADMIN_HOST)
    rec("#36 audit/name lookup returns the customer", c == 200 and str(uid) in json.dumps(lk) and email in json.dumps(lk), f"http {c}")
    c, au, _ = req("/api/orders/admin/audit?page_size=20", headers=ah, host=ADMIN_HOST)
    mine = [a for a in ((au or {}).get("items", []) if isinstance(au, dict) else []) if a.get("entity_type") == "commerce_settings"][:2]
    rec("#36 audit records actor email for the settings change", c == 200 and len(mine) == 2 and all(a.get("actor_email") for a in mine), f"http {c} n={len(mine)}")
    meta.setdefault("orders_audit_ids", []).extend(a["id"] for a in mine); save_meta(meta)
    c, _, _ = req("/api/orders/admin/orders/export.csv", host=ADMIN_HOST)
    rec("exports need admin", c in (401, 403), f"http {c}")
    return summary()


if __name__ == "__main__":
    sys.exit(main())
