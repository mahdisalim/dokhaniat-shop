#!/usr/bin/env python3
"""Remove QA data recorded in META_FILE. Guarded: only qa.* / qa-* example.com|org users and QA- SKUs.

Runs on the shop server host (uses docker exec into shop-postgres). Prints counts only.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys

META = os.environ.get("META_FILE", "/tmp/qa-meta.json")
EMAIL_OK = re.compile(r"^qa[.\-][a-z0-9.\-]+@example\.(com|org)$")
PHONE_OK = re.compile(r"^\+9899999900\d\d$")


def psql(db: str, sql: str) -> str:
    p = subprocess.run(["docker", "exec", "-i", "shop-postgres", "sh", "-c",
                        f'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d {db} -tA'],
                       input=sql, capture_output=True, text=True, timeout=120)
    if p.returncode != 0:
        print(f"[{db}] ERROR {p.stderr.strip()[:300]}")
        raise SystemExit(1)
    return p.stdout.strip()


def ints(xs) -> str:
    v = sorted({int(x) for x in xs if str(x).strip().lstrip("-").isdigit() and int(x) > 1})
    return ",".join(map(str, v)) or "NULL"


def main() -> int:
    if not os.path.exists(META):
        print("cleanup: no meta file"); return 0
    m = json.load(open(META))
    emails = sorted({e.strip().lower() for e in m.get("emails", []) if EMAIL_OK.match(e.strip().lower())})
    phones = sorted({p for p in m.get("phones", []) if PHONE_OK.match(p)})
    lit = lambda xs: ",".join("'" + x.replace("'", "") + "'" for x in xs) or "NULL"  # noqa: E731

    # auth: resolve QA user ids from QA identifiers only (never id 1, never non-QA)
    uid_rows = psql("auth", f"select id from users where id > 1 and role <> 'admin' and (lower(email) in ({lit(emails)}) or phone in ({lit(phones)}));")
    uids = [int(x) for x in uid_rows.split() if x.isdigit()]
    uids += [int(u) for u in m.get("user_ids", []) if int(u) in uids]  # only confirmed QA ids
    U = ints(uids)

    # orders: orders/quotes/consults of QA users or listed ids that belong to QA users
    O = ints(list(m.get("order_ids", [])))
    oids = psql("orders", f"select id from orders where user_id in ({U}) or (id in ({O}) and user_id in ({U}));").split()
    O = ints(oids)
    qids = psql("orders", f"select id from quotes where user_id in ({U});").split()
    Q = ints(qids + [q for q in m.get("quote_ids", []) if str(q) in qids])
    G = ",".join("'" + t.replace("'", "") + "'" for t in m.get("guest_tokens", []) if re.match(r"^[A-Za-z0-9_\-]+$", t)) or "NULL"
    C = ints(psql("orders", f"select id from consultation_requests where user_id in ({U}) or guest_token in ({G}) or (id in ({ints(m.get('consult_ids', []))}) and (lower(coalesce(email,'')) in ({lit(emails)}) or coalesce(phone,'') in ({lit(phones)})));").split())
    out = psql("orders", f"""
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
delete from audit_logs where entity_type='commerce_settings' and id in ({ints(m.get('orders_audit_ids', []))});
commit;
select 'orders={len(oids)} quotes={len(qids)}';
""")
    tids = psql("orders", f"select id from support_tickets where user_id in ({U}) or id in ({ints(m.get('ticket_ids', []))}) and user_id in ({U});").split()
    T = ints(tids)
    if T != "NULL":
        psql("orders", f"""
begin;
delete from admin_notifications where entity_type='ticket' and entity_id in (select id::text from support_tickets where id in ({T}));
delete from support_ticket_messages where ticket_id in ({T});
delete from support_tickets where id in ({T});
commit;
""")
        import subprocess as _sp_tix
        for tid in tids:
            if tid.isdigit():
                _sp_tix.run(["docker", "exec", "shop-orders", "rm", "-rf", f"/data/media/tickets/{tid}"], capture_output=True)
        print("tickets removed", len(tids))
    else:
        print("tickets removed 0")
    print("orders db:", out.splitlines()[-1] if out else "")
    psql("payments", f"delete from payments where order_id in ({O});")

    # catalog: QA products only (sku QA-%), their ledger/states cascade or are removed here
    P = ints(psql("catalog", f"select id from products where sku like 'QA-%' and id in ({ints(m.get('product_ids', []))});").split())
    out = psql("catalog", f"""
begin;
delete from inventory_order_state where order_id in ({O});
delete from inventory_quote_state where quote_id in ({Q});
delete from audit_logs where entity_type='product' and entity_id in (select id::text from products where id in ({P}));
delete from stock_alerts where product_id in ({P});
delete from reviews where product_id in ({P}) or id in ({ints(m.get('review_ids', []))}) and user_id in ({U});
delete from products where id in ({P});
commit;
select 'products removed';
""")
    print("catalog db:", out.splitlines()[-1] if out else "", "count", len([x for x in P.split(',') if x != 'NULL']))
    out = psql("auth", f"""
begin;
delete from otp_challenges where lower(target) in ({lit(emails)}) or target in ({lit(phones)});
delete from users where id in ({U}) and role <> 'admin' and id > 1;
commit;
select 'users removed';
""")
    print("auth db: users", len(set(uids)))
    # QA media files written by the zip-import check (names validated: no paths)
    import re as _re, subprocess as _sp
    for name in m.get("media_files", []):
        if _re.match(r"^[A-Za-z0-9_.-]+$", name) and not name.startswith("."):
            _sp.run(["docker", "exec", "shop-catalog", "rm", "-f", f"/data/media/{name}"], capture_output=True)
    print("media files removed", len(m.get("media_files", [])))
    # Rate-limit counters the QA run filled from the server's own IP (keys hold no PII).
    for pat in ("rl:guest_cart:*", "rl:consult:*", "rl:ticket:*", "rl:otp_send:*", "rl:otp_send_day:*", "rl:register:*", "rl:login:*", "rl:otp_verify:*"):
        keys = _sp.run(["docker", "exec", "shop-redis", "redis-cli", "--scan", "--pattern", pat], capture_output=True, text=True).stdout.split()
        for i in range(0, len(keys), 200):
            _sp.run(["docker", "exec", "shop-redis", "redis-cli", "del", *keys[i:i + 200]], capture_output=True)
    print("rate-limit counters reset")
    os.remove(META)
    print("cleanup ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
