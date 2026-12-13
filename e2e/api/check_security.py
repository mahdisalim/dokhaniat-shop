#!/usr/bin/env python3
"""Live security checks (review #1, #2, #3, #5, #9, B-1, #12, #13). Run on the shop server host.

Creates only qa.* users and QA- products, records them in META_FILE for cleanup.
Never prints tokens, codes, passwords or env values.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import uuid

sys.path.insert(0, os.path.dirname(__file__))
from qa_lib import ADMIN_HOST, complete_signup, SHOP_HOST, detail_fa, load_meta, rec, req, save_meta, summary  # noqa: E402

ADMIN_FILE = os.environ.get("ADMIN_FILE", "/tmp/qa-admin.json")
TAG = uuid.uuid4().hex[:8]
SECRET_NAMES = {"JWT_SECRET", "ADMIN_PASSWORD", "POSTGRES_PASSWORD", "AUTH_DATABASE_URL", "CATALOG_DATABASE_URL",
                "ORDERS_DATABASE_URL", "PAYMENTS_DATABASE_URL", "OTP_PEPPER", "INTERNAL_API_TOKEN", "SMTP_PASSWORD"}


def sh(*args, timeout=60) -> tuple[int, str]:
    p = subprocess.run(list(args), capture_output=True, text=True, timeout=timeout)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def env_names(container: str) -> set[str]:
    rc, out = sh("docker", "inspect", "-f", "{{range .Config.Env}}{{println .}}{{end}}", container)
    return {line.split("=", 1)[0] for line in out.splitlines() if "=" in line}


def code_from_logs(target: str, since="5m") -> str | None:
    rc, out = sh("docker", "logs", "--since", since, "shop-auth")
    code = None
    for line in out.splitlines():
        if target in line and ("DevLog" in line):
            m = re.findall(r"(\d{6})", line.split(target, 1)[1])
            if m:
                code = m[-1]
    return code


def internal_probe(container: str, url: str, with_token: bool) -> int:
    py = (
        "import os,urllib.request,urllib.error\n"
        f"r=urllib.request.Request({url!r})\n"
        + ("r.add_header('X-Internal-Token', os.environ.get('INTERNAL_API_TOKEN',''))\n" if with_token else "")
        + "try:\n print(urllib.request.urlopen(r,timeout=10).status)\n"
        "except urllib.error.HTTPError as e:\n print(e.code)\n"
    )
    rc, out = sh("docker", "exec", container, "python", "-c", py)
    try:
        return int(out.strip().splitlines()[-1])
    except Exception:
        return -1


def main() -> int:
    meta = load_meta()
    admin = json.load(open(ADMIN_FILE)) if os.path.exists(ADMIN_FILE) else {}
    ah = {"Authorization": f"Bearer {admin.get('access_token', '')}"}

    # ---------- #1 internal routes ----------
    probes = [
        ("POST", "/api/orders/internal/mark-paid/999999999"),
        ("POST", "/api/orders/internal/adopt-legacy-inventory"),
        ("GET", "/api/orders/internal/fbt/1"),
        ("GET", "/api/catalog/internal/products/1"),
        ("POST", "/api/catalog/internal/inventory/reserve"),
        ("GET", "/api/auth/internal/verify"),
        ("GET", "/api/payments/internal/x"),
    ]
    for host in (SHOP_HOST, ADMIN_HOST):
        for m, p in probes:
            c, out, _ = req(p, m, raw_body=b"" if m == "POST" else None, host=host)
            # nginx 404 is HTML, the app's 404 would be JSON {"detail":"Not Found"}
            rec(f"#1 public {m} {p} on {host} -> 404 (gateway)", c == 404 and not isinstance(out, dict), f"http {c}")
    c, out, _ = req("/api/orders/public/fbt/1")
    rec("#1 public fbt still works", c == 200 and isinstance(out, dict) and "product_ids" in out, f"http {c}")
    rec("#1 orders->catalog internal without token = 403",
        internal_probe("shop-orders", "http://catalog:8000/internal/products/1", False) == 403)
    code = internal_probe("shop-orders", "http://catalog:8000/internal/products/1", True)
    rec("#1 orders->catalog internal with token works", code in (200, 404), f"http {code}")
    rec("#1 payments->orders mark-paid without token = 403",
        internal_probe("shop-payments", "http://orders:8000/internal/fbt/1", False) == 403)
    rec("#1 payments->orders internal with token works",
        internal_probe("shop-payments", "http://orders:8000/internal/fbt/1", True) == 200)

    # ---------- #2 per-service env (names only) ----------
    for fe in ("shop-frontend", "shop-admin-frontend", "shop-gateway", "shop-redis"):
        leaked = sorted(env_names(fe) & SECRET_NAMES)
        rec(f"#2 {fe} has no secrets", not leaked, f"leaked names: {leaked}" if leaked else "")
    need = {
        "shop-auth": {"JWT_SECRET", "AUTH_DATABASE_URL" if False else "DATABASE_URL", "OTP_PEPPER", "INTERNAL_API_TOKEN"},
        "shop-catalog": {"JWT_SECRET", "DATABASE_URL", "INTERNAL_API_TOKEN"},
        "shop-orders": {"JWT_SECRET", "DATABASE_URL", "INTERNAL_API_TOKEN"},
        "shop-payments": {"JWT_SECRET", "DATABASE_URL", "INTERNAL_API_TOKEN"},
    }
    for cn, req_names in need.items():
        names = env_names(cn)
        rec(f"#2 {cn} has what it needs", req_names <= names, f"missing {sorted(req_names - names)}")
        foreign = sorted(names & {"ADMIN_PASSWORD", "POSTGRES_PASSWORD", "AUTH_DATABASE_URL", "CATALOG_DATABASE_URL",
                                  "ORDERS_DATABASE_URL", "PAYMENTS_DATABASE_URL"} - ({"ADMIN_PASSWORD"} if cn == "shop-auth" else set()))
        rec(f"#2 {cn} has no other services' secrets", not foreign, f"{foreign}")

    # ---------- #9 docs ----------
    for svc in ("auth", "catalog", "orders", "payments"):
        for p in ("docs", "openapi.json", "redoc"):
            c, _, _ = req(f"/api/{svc}/{p}")
            rec(f"#9 /api/{svc}/{p} closed", c == 404, f"http {c}")

    # ---------- B-1 / #5 OTP echo + pepper ----------
    qa_email = f"qa.p1.{TAG}@example.com"
    pw = uuid.uuid4().hex + "Aa1!"
    c, out, _ = req("/api/auth/register/verified/request", "POST", {"identifier": qa_email})
    meta["emails"].append(qa_email); save_meta(meta)
    rec("B-1 allowlisted QA signup echoes code", c == 200 and isinstance(out, dict) and bool(out.get("dev_code")), f"http {c}")
    dev = out.get("dev_code") if isinstance(out, dict) else None
    c, tok, _ = complete_signup(qa_email, dev or "000000", pw)
    rec("#5 HMAC code verifies", c == 200 and isinstance(tok, dict) and tok.get("access_token"), f"http {c}")
    uh = {"Authorization": f"Bearer {(tok or {}).get('access_token', '')}"} if isinstance(tok, dict) else {}
    if isinstance(tok, dict) and tok.get("user_id"):
        meta["user_ids"].append(tok["user_id"]); save_meta(meta)

    other = f"qa-notallow-{TAG}@example.org"   # does not match qa.*@example.com
    c, out, _ = req("/api/auth/register/verified/request", "POST", {"identifier": other})
    meta["emails"].append(other); save_meta(meta)
    rec("B-1 non-allowlisted signup does not echo", c == 200 and isinstance(out, dict) and not out.get("dev_code"), f"http {c}")

    c, out, h = req("/api/auth/password/forgot", "POST", {"identifier": qa_email})
    if c == 429:  # #4: 60 s resend cooldown after the signup code; wait it out once
        time.sleep(min(65, int((h or {}).get("Retry-After", "60")) + 2))
        c, out, _ = req("/api/auth/password/forgot", "POST", {"identifier": qa_email})
    rec("B-1 password reset never echoes", c == 200 and isinstance(out, dict) and "dev_code" not in out, f"http {c}")
    time.sleep(1)
    rcode = code_from_logs(qa_email)
    new_pw = uuid.uuid4().hex + "Bb2!"
    c, out, _ = req("/api/auth/password/reset", "POST", {"identifier": qa_email, "code": rcode or "000000", "new_password": new_pw})
    rec("B-1 reset works with the delivered (devlog) code", c == 200, f"http {c} {detail_fa(out)}")
    pw = new_pw if c == 200 else pw
    rc, out_s = sh("docker", "exec", "shop-postgres", "sh", "-c",
                   "psql -U \"$POSTGRES_USER\" -d auth -tAc \"select count(*) from otp_challenges where target='" + qa_email + "' and code_hash not like 'h2$%'\"")
    rec("#5 new OTP rows use HMAC (h2$)", out_s.strip().splitlines()[-1:] == ["0"], out_s.strip()[-20:])

    # ---------- #3 login rate limit ----------
    for i in range(5):
        req("/api/auth/login", "POST", {"identifier": qa_email, "password": "wrong-" + str(i)})
    c, out, hdr = req("/api/auth/login", "POST", {"identifier": qa_email, "password": pw})
    rec("#3 6th login after 5 failures -> 429 Persian", c == 429 and "تلاش" in detail_fa(out), f"http {c} {detail_fa(out)}")
    rec("#3 429 carries Retry-After", any(k.lower() == "retry-after" for k in hdr))
    # nginx limit_req (burst) on auth endpoints: invalid bodies never reach app counters
    codes = []
    for _ in range(40):
        c, out, _ = req("/api/auth/register", "POST", raw_body=b"{}", headers={"Content-Type": "application/json"})
        codes.append(c)
    n429 = codes.count(429)
    rec("#3 nginx limit_req returns 429 on bursts", n429 > 0 and 422 in codes, f"422={codes.count(422)} 429={n429}")
    c, out, _ = req("/api/auth/register", "POST", raw_body=b"{}", headers={"Content-Type": "application/json"})
    if c == 429:
        rec("#3 nginx 429 body is Persian JSON", isinstance(out, dict) and "بیش از حد" in detail_fa(out), detail_fa(out))

    # ---------- #12 / #13 checkout, warranty, bell after payment ----------
    c, cats, _ = req("/api/catalog/categories")
    sub_id = next((s["id"] for cat in (cats or []) for s in (cat.get("subcategories") or []) if s.get("id")), None)
    sku = f"QA-P1-{TAG}"
    c, prod, _ = req("/api/catalog/admin/products", "POST", {
        "sku": sku, "name_fa": "کالای آزمایشی امنیت", "price_toman": 12345, "stock": 3,
        "subcategory_id": sub_id, "is_active": True}, ah, host=ADMIN_HOST)
    ok = rec("setup QA product", c in (200, 201) and isinstance(prod, dict) and prod.get("id"), f"http {c}")
    if ok:
        meta["product_ids"].append(prod["id"]); save_meta(meta)
        # login again (rate-limit for this identifier was hit on purpose): use the token from verify
        c, _, _ = req("/api/orders/cart/items", "POST", {"product_id": prod["id"], "qty": 1}, uh)
        rec("cart add", c == 200, f"http {c}")
        c, address, _ = req("/api/orders/addresses", "POST", {
            "full_name": "گیرندهٔ امنیت", "phone": "09121230000", "city": "تهران",
            "line1": "نشانی آزمایش امنیت", "postal_code": "1234567890", "is_default": True,
        }, uh)
        addr_ok = rec("saved address", c == 200 and isinstance(address, dict) and address.get("id"), f"http {c}")
        if not addr_ok:
            return summary()
        c, order, _ = req("/api/orders/checkout", "POST", {
            "address_id": address["id"], "warranty_note": "گارانتی ساختگی",
        }, uh)
        ok = rec("checkout", c == 200 and isinstance(order, dict) and order.get("id"), f"http {c} {detail_fa(order)}")
        if ok:
            oid = order["id"]
            meta["order_ids"].append(oid); save_meta(meta)
            rec("#12 customer warranty text ignored", (order.get("warranty_note") or "") == "", repr(order.get("warranty_note")))

            def bell_has(oid):
                c, notes, _ = req("/api/orders/admin/notifications", headers=ah, host=ADMIN_HOST)
                items = notes.get("items", []) if isinstance(notes, dict) else []
                return any(str(n.get("entity_id")) == str(oid) and n.get("kind") == "new_order" for n in items)
            rec("#13 no admin alert before payment", not bell_has(oid))
            c, pay, _ = req("/api/payments/pay", "POST", {"order_id": oid, "gateway_code": "fake"}, uh)
            ok = rec("fake payment start", c == 200 and isinstance(pay, dict) and pay.get("authority"), f"http {c} {detail_fa(pay)}")
            if ok:
                c, _, h = req(f"/api/payments/callback?Authority={pay['authority']}&Status=OK&order_id={oid}", follow=False)
                rec("fake payment callback redirects", c in (302, 307), f"http {c}")
                c, o2, _ = req(f"/api/orders/orders/{oid}", headers=uh)
                rec("payment marked order paid (service-to-service token works)", isinstance(o2, dict) and bool(o2.get("paid_at")), f"paid_at={bool((o2 or {}).get('paid_at'))}")
                rec("#13 admin alert after payment", bell_has(oid))
                c, p2, _ = req(f"/api/catalog/products/{prod['id']}")
                rec("paid order reserved stock (available 3->2)", isinstance(p2, dict) and p2.get("stock_status") == "low" and p2.get("remaining") == 2, f"{(p2 or {}).get('stock_status')} rem={(p2 or {}).get('remaining')}")
    return summary()


if __name__ == "__main__":
    sys.exit(main())
