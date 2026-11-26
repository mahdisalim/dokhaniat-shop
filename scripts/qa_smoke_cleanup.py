#!/usr/bin/env python3
"""Inspect or delete QA smoke/regression leftovers on the shop host.

Guarded: only users whose email matches the QA patterns, products with SKU QA-%,
and rows owned by those users. Never touches admin or user id 1.
Prints counts and QA emails/SKUs only — no password hashes or tokens.

Usage (on the shop server, from the repo or anywhere with docker):
  python3 scripts/qa_smoke_cleanup.py --inspect
  python3 scripts/qa_smoke_cleanup.py --apply

Optional env (from smoke.sh): QA_EMAIL, QA_ORDER_ID, QA_GUEST_TOKEN, QA_SKU
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys

EMAIL_RE = re.compile(
    r"^(qa[.\-][a-z0-9._%+\-]+|smoke[-.][a-z0-9._%+\-]+)@example\.(com|org)$",
    re.I,
)
SKU_RE = re.compile(r"^QA[-_].+", re.I)
TOKEN_RE = re.compile(r"^[A-Za-z0-9_\-]{8,200}$")


def psql(db: str, sql: str) -> str:
    p = subprocess.run(
        ["docker", "exec", "-i", "shop-postgres", "sh", "-c",
         f'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d {db} -tA'],
        input=sql, capture_output=True, text=True, timeout=120,
    )
    if p.returncode != 0:
        print(f"[{db}] ERROR {p.stderr.strip()[:400]}", file=sys.stderr)
        raise SystemExit(1)
    return p.stdout.strip()


def lit(xs) -> str:
    out = []
    for x in xs:
        s = str(x).strip().replace("'", "")
        if s:
            out.append("'" + s + "'")
    return ",".join(out) or "NULL"


def ints(xs) -> str:
    v = sorted({int(x) for x in xs if str(x).strip().lstrip("-").isdigit() and int(x) > 0})
    return ",".join(map(str, v)) or "NULL"


def env_emails() -> list[str]:
    raw = (os.environ.get("QA_EMAIL") or "").strip().lower()
    return [raw] if raw and EMAIL_RE.match(raw) else []


def discover() -> dict:
    extra = env_emails()
    # users by QA email pattern, plus an explicit smoke env email
    clause = r"id > 1 and role <> 'admin' and email is not null and ("
    clause += r"lower(email) ~ '^(qa[.-]|smoke[-.])[a-z0-9._%+-]*@example\.(com|org)$'"
    if extra:
        clause += f" or lower(email) in ({lit(extra)})"
    clause += ")"
    user_rows = psql("auth", f"select id || '\t' || coalesce(email,'') || '\t' || coalesce(phone,'') || '\t' || coalesce(full_name,'') from users where {clause};")
    users = []
    for line in user_rows.splitlines():
        if not line.strip():
            continue
        uid, email, phone, name = (line.split("\t") + ["", "", "", ""])[:4]
        if not uid.isdigit():
            continue
        if email and not EMAIL_RE.match(email.lower()) and email.lower() not in extra:
            continue
        users.append({"id": int(uid), "email": email.lower(), "phone": phone, "name": name})
    uids = [u["id"] for u in users]
    U = ints(uids)

    sku = (os.environ.get("QA_SKU") or "QA-SMOKE-BUY").strip()
    if not SKU_RE.match(sku):
        sku = "QA-SMOKE-BUY"
    prod_rows = psql(
        "catalog",
        "select id || '\t' || coalesce(sku,'') || '\t' || coalesce(slug,'') || '\t' || coalesce(stock,0) || '\t' || coalesce(reserved,0) "
        f"from products where sku ilike 'QA-%' or sku = '{sku.replace(chr(39), '')}' or slug in ('qa-smoke-buy');",
    )
    products = []
    for line in prod_rows.splitlines():
        if not line.strip():
            continue
        pid, psku, slug, stock, reserved = (line.split("\t") + ["", "", "", "0", "0"])[:5]
        if not pid.isdigit():
            continue
        if not (SKU_RE.match(psku) or slug == "qa-smoke-buy"):
            continue
        products.append({"id": int(pid), "sku": psku, "slug": slug, "stock": int(stock or 0), "reserved": int(reserved or 0)})
    P = ints(p["id"] for p in products)

    env_oid = os.environ.get("QA_ORDER_ID") or ""
    hinted_oids = [env_oid] if env_oid.strip().isdigit() else []
    Ohint = ints(hinted_oids)
    order_rows = psql(
        "orders",
        "select id || '\t' || coalesce(user_id,0) || '\t' || coalesce(status,'') "
        f"from orders where user_id in ({U}) or (id in ({Ohint}) and user_id in ({U}));"
        if U != "NULL" or Ohint != "NULL" else "select '' where false;",
    )
    # If a hinted order exists but is not owned by a QA user, list it under 'skipped'
    skipped_orders = []
    if Ohint != "NULL":
        extra_ord = psql("orders", f"select id || '\t' || coalesce(user_id,0) || '\t' || coalesce(status,'') from orders where id in ({Ohint}) and (user_id is null or user_id not in ({U if U != 'NULL' else '0'}));")
        for line in extra_ord.splitlines():
            if line.strip():
                skipped_orders.append(line)

    orders = []
    for line in order_rows.splitlines():
        if not line.strip():
            continue
        oid, uid, status = (line.split("\t") + ["", "", ""])[:3]
        if oid.isdigit():
            orders.append({"id": int(oid), "user_id": int(uid or 0), "status": status})
    O = ints(o["id"] for o in orders)

    items = []
    if O != "NULL":
        item_rows = psql("orders", f"select order_id || '\t' || product_id || '\t' || coalesce(qty,0) from order_items where order_id in ({O});")
        for line in item_rows.splitlines():
            if not line.strip():
                continue
            oid, pid, qty = (line.split("\t") + ["", "", "0"])[:3]
            if oid.isdigit() and pid.isdigit():
                items.append({"order_id": int(oid), "product_id": int(pid), "qty": int(qty or 0)})

    real_product_ids = sorted({it["product_id"] for it in items} - {p["id"] for p in products})
    real_products = []
    if real_product_ids:
        rp = psql(
            "catalog",
            "select id || '\t' || coalesce(sku,'') || '\t' || coalesce(stock,0) || '\t' || coalesce(reserved,0) "
            f"from products where id in ({ints(real_product_ids)});",
        )
        for line in rp.splitlines():
            if not line.strip():
                continue
            pid, psku, stock, reserved = (line.split("\t") + ["", "", "0", "0"])[:4]
            if pid.isdigit():
                real_products.append({"id": int(pid), "sku": psku, "stock": int(stock or 0), "reserved": int(reserved or 0)})

    consults = []
    if U != "NULL":
        crows = psql("orders", f"select id from consultation_requests where user_id in ({U});")
        consults = [int(x) for x in crows.split() if x.isdigit()]

    tickets = []
    if U != "NULL":
        trows = psql("orders", f"select id from support_tickets where user_id in ({U});")
        tickets = [int(x) for x in trows.split() if x.isdigit()]

    quotes = []
    if U != "NULL":
        qrows = psql("orders", f"select id from quotes where user_id in ({U});")
        quotes = [int(x) for x in qrows.split() if x.isdigit()]

    carts = 0
    if U != "NULL":
        carts = int(psql("orders", f"select count(*) from carts where user_id in ({U});") or "0")

    guest_token = (os.environ.get("QA_GUEST_TOKEN") or "").strip()
    guest_tokens = [guest_token] if TOKEN_RE.match(guest_token) else []
    guest_carts = 0
    if guest_tokens:
        guest_carts = int(psql("orders", f"select count(*) from guest_carts where guest_token in ({lit(guest_tokens)});") or "0")

    payments = 0
    if O != "NULL":
        payments = int(psql("payments", f"select count(*) from payments where order_id in ({O});") or "0")

    return {
        "users": users,
        "products": products,
        "orders": orders,
        "order_items": items,
        "real_products_to_restock": real_products,
        "consultations": consults,
        "tickets": tickets,
        "quotes": quotes,
        "carts": carts,
        "guest_tokens": guest_tokens,
        "guest_carts": guest_carts,
        "payments": payments,
        "skipped_orders_not_qa": skipped_orders,
    }


def restock_real(products: list[dict], items: list[dict], qa_product_ids: set[int]) -> list[dict]:
    """Add purchased qty back to non-QA products via the catalog inventory backend."""
    add: dict[int, int] = {}
    for it in items:
        if it["product_id"] in qa_product_ids:
            continue
        add[it["product_id"]] = add.get(it["product_id"], 0) + int(it["qty"] or 0)
    done = []
    if not add:
        return done
    payload = json.dumps(add, separators=(",", ":"))
    py = f"""
import json
from app.db import SessionLocal
from app.inventory import get_backend
from app.inventory.local import REASON_MANUAL
from app.models import Product
add = json.loads({payload!r})
db = SessionLocal()
out = []
try:
    backend = get_backend()
    for pid, qty in add.items():
        p = db.query(Product).filter(Product.id == int(pid)).first()
        if not p:
            out.append({{"id": int(pid), "restored": 0, "missing": True}})
            continue
        target = int(p.stock or 0) + int(qty)
        backend.set_on_hand(db, p.id, target, reason=REASON_MANUAL, note="qa smoke cleanup restore")
        out.append({{"id": p.id, "sku": p.sku, "added": int(qty), "on_hand": target}})
    print(json.dumps(out))
finally:
    db.close()
"""
    p = subprocess.run(
        ["docker", "exec", "-i", "-w", "/app", "-e", "PYTHONPATH=/app", "shop-catalog", "python", "-"],
        input=py, capture_output=True, text=True, timeout=120,
    )
    if p.returncode != 0:
        print("restock ERROR", (p.stderr or p.stdout)[:400], file=sys.stderr)
        raise SystemExit(1)
    line = [ln for ln in p.stdout.splitlines() if ln.strip().startswith("[")]
    return json.loads(line[-1]) if line else []


def apply(data: dict) -> dict:
    U = ints(u["id"] for u in data["users"])
    O = ints(o["id"] for o in data["orders"])
    Q = ints(data["quotes"])
    C = ints(data["consultations"])
    T = ints(data["tickets"])
    P = ints(p["id"] for p in data["products"])
    emails = [u["email"] for u in data["users"] if u.get("email")]
    phones = [u["phone"] for u in data["users"] if u.get("phone")]
    G = lit(data["guest_tokens"])

    restocked = restock_real(data["real_products_to_restock"], data["order_items"], {p["id"] for p in data["products"]})

    if T != "NULL":
        psql("orders", f"""
begin;
delete from admin_notifications where entity_type='ticket' and entity_id in (select id::text from support_tickets where id in ({T}));
delete from support_ticket_messages where ticket_id in ({T});
delete from support_tickets where id in ({T});
commit;
""")
        for tid in data["tickets"]:
            subprocess.run(["docker", "exec", "shop-orders", "rm", "-rf", f"/data/media/tickets/{tid}"], capture_output=True)

    if U != "NULL" or O != "NULL" or Q != "NULL" or C != "NULL" or G != "NULL":
        psql("orders", f"""
begin;
delete from admin_notifications where (entity_type='order' and entity_id in (select id::text from orders where id in ({O})))
  or (entity_type='quote' and entity_id in (select id::text from quotes where id in ({Q})))
  or (entity_type in ('consultation','consult') and entity_id in (select id::text from consultation_requests where id in ({C})));
delete from order_status_history where order_id in ({O});
delete from audit_logs where (entity_type='order' and entity_id in (select id::text from orders where id in ({O})));
delete from discount_redemptions where order_id in ({O}) or quote_id in ({Q}) or user_id in ({U});
delete from order_items where order_id in ({O});
delete from orders where id in ({O});
delete from quote_lines where quote_id in ({Q});
delete from quotes where id in ({Q});
delete from consultation_requests where id in ({C});
delete from cart_items where cart_id in (select id from carts where user_id in ({U}));
delete from carts where user_id in ({U});
delete from wishlist_items where user_id in ({U});
delete from addresses where user_id in ({U});
delete from saved_packages where user_id in ({U});
delete from guest_cart_items where guest_cart_id in (select id from guest_carts where guest_token in ({G}));
delete from guest_carts where guest_token in ({G});
commit;
""")

    if O != "NULL":
        psql("payments", f"delete from payments where order_id in ({O});")
        psql("catalog", f"delete from inventory_order_state where order_id in ({O});")
    if Q != "NULL":
        psql("catalog", f"delete from inventory_quote_state where quote_id in ({Q});")

    if P != "NULL":
        psql("catalog", f"""
begin;
delete from stock_alerts where product_id in ({P});
delete from stock_notify where product_id in ({P});
delete from inventory_order_state where order_id in ({O});
delete from products where id in ({P}) and (sku ilike 'QA-%' or slug = 'qa-smoke-buy');
commit;
""")

    if U != "NULL":
        psql("auth", f"""
begin;
delete from otp_challenges where user_id in ({U}) or lower(target) in ({lit(emails)}) or target in ({lit(phones)});
delete from users where id in ({U}) and role <> 'admin' and id > 1;
commit;
""")

    return {
        "users": len(data["users"]),
        "orders": len(data["orders"]),
        "consultations": len(data["consultations"]),
        "tickets": len(data["tickets"]),
        "quotes": len(data["quotes"]),
        "products": len(data["products"]),
        "payments": data["payments"],
        "carts": data["carts"],
        "guest_carts": data["guest_carts"],
        "restocked": restocked,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--inspect", action="store_true", help="print what would be removed (default)")
    ap.add_argument("--apply", action="store_true", help="actually delete the inspected QA rows")
    args = ap.parse_args()
    data = discover()
    summary = {
        "users": len(data["users"]),
        "user_emails": [u["email"] for u in data["users"]],
        "orders": [o["id"] for o in data["orders"]],
        "consultations": data["consultations"],
        "tickets": data["tickets"],
        "quotes": data["quotes"],
        "products": [{"id": p["id"], "sku": p["sku"]} for p in data["products"]],
        "real_products_to_restock": [{"id": p["id"], "sku": p["sku"]} for p in data["real_products_to_restock"]],
        "carts": data["carts"],
        "guest_carts": data["guest_carts"],
        "payments": data["payments"],
        "skipped_orders_not_qa": data["skipped_orders_not_qa"],
    }
    print(json.dumps({"inspect": summary}, ensure_ascii=False, indent=2))
    if not args.apply:
        return 0
    result = apply(data)
    print(json.dumps({"deleted": result}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
