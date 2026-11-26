#!/usr/bin/env python3
"""Live checks for phase 3 (#23, #25-#37, back-in-stock). Run on the shop server host via run-api.sh.

QA data only (qa.*@example.com, QA- SKUs); recorded in META_FILE for cleanup. Never prints secrets.
"""
from __future__ import annotations

import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(__file__))
import qa_lib  # noqa: E402
from qa_lib import ADMIN_HOST, SHOP_HOST, load_meta, rec, req, summary  # noqa: E402

ADMIN_FILE = os.environ.get("ADMIN_FILE", "/tmp/qa-admin.json")


def hdr(h: dict, name: str) -> str:
    vals = [v for k, v in (h or {}).items() if k.lower() == name.lower()]
    return ", ".join(vals)


def hdr_count(_h, name: str) -> int:
    raw = qa_lib.LAST_RAW["h"]
    return len(raw.get_all(name) or []) if raw is not None else 0


def main() -> int:
    meta = load_meta()
    adm = json.load(open(ADMIN_FILE))
    ah = {"Authorization": f"Bearer {adm['access_token']}"}

    # ---------- #25 CORS ----------
    pre = {"Access-Control-Request-Method": "GET", "Access-Control-Request-Headers": "content-type"}
    c, _, h = req("/api/catalog/products", "OPTIONS", headers={**pre, "Origin": "http://evil.example"})
    rec("#25 foreign origin gets no CORS allow", not hdr(h, "Access-Control-Allow-Origin"), f"http {c}")
    c, _, h = req("/api/catalog/products", "OPTIONS", headers={**pre, "Origin": f"http://{SHOP_HOST}"})
    rec("#25 shop origin allowed, no credentials", hdr(h, "Access-Control-Allow-Origin") == f"http://{SHOP_HOST}"
        and hdr(h, "Access-Control-Allow-Credentials") != "true", f"http {c}")

    # ---------- #26 admin API only on the admin host ----------
    for path in ("/api/catalog/admin/stats", "/api/orders/admin/orders", "/api/auth/admin/users"):
        c, _, _ = req(path, headers=ah)
        rec(f"#26 shop host hides {path}", c == 404, f"http {c}")
    c, _, _ = req("/api/catalog/admin/stats", headers=ah, host=ADMIN_HOST)
    rec("#26 admin host still serves admin API", c == 200, f"http {c}")
    c, _, _ = req("/api/catalog/products")
    rec("#26 public catalog API unaffected", c == 200, f"http {c}")

    # ---------- #31 caching ----------
    c, body, h = req("/", headers={"Accept": "text/html"})
    body = body if isinstance(body, str) else ""
    m = re.search(r'/_next/static/[^"\']+\.js', body)
    if m:
        c2, _, h2 = req(m.group(0), headers={"Accept": "*/*"})
        rec("#31 static: one Cache-Control, immutable, nosniff",
            hdr_count(h2, "Cache-Control") == 1 and "immutable" in hdr(h2, "Cache-Control")
            and hdr(h2, "X-Content-Type-Options") == "nosniff", f"{hdr(h2, 'Cache-Control')}")
    else:
        rec("#31 static asset found in home HTML", False)
    c, _, h = req("/images/logo.png", headers={"Accept": "*/*"})
    rec("#31 /images cached 30 days", c == 200 and "max-age=2592000" in hdr(h, "Cache-Control")
        and hdr_count(h, "Cache-Control") == 1, hdr(h, "Cache-Control"))
    m = re.search(r'/fonts/[^"\')]+\.woff2', body)
    if m:
        c, _, h = req(m.group(0), headers={"Accept": "*/*"})
        rec("#31 fonts: single Cache-Control", hdr_count(h, "Cache-Control") == 1, hdr(h, "Cache-Control"))

    return summary()


if __name__ == "__main__":
    sys.exit(main())
