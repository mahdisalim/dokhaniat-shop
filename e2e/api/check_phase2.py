#!/usr/bin/env python3
"""Live checks for phase 2 (#4, #8, #10, #11, #19-#21). Run on the shop server host via run-api.sh.

QA identities only (qa.*@example.com); everything recorded in META_FILE for cleanup.
Never prints tokens, codes or passwords. Never touches the admin's own session version.
"""
from __future__ import annotations

import io
import json
import os
import re
import sys
import uuid
import zipfile
from urllib.parse import quote, urlsplit

sys.path.insert(0, os.path.dirname(__file__))
from qa_lib import ADMIN_HOST, SHOP_HOST, detail_fa, load_meta, rec, req, save_meta, summary  # noqa: E402

ADMIN_FILE = os.environ.get("ADMIN_FILE", "/tmp/qa-admin.json")
TAG = uuid.uuid4().hex[:8]


def hdr(h: dict, name: str) -> str:
    for k, v in h.items():
        if k.lower() == name.lower():
            return v
    return ""


def html(path, host=None):
    c, out, h = req(path, headers={"Accept": "text/html"}, host=host)
    return c, out if isinstance(out, str) else json.dumps(out or ""), h


def multipart(field, filename, data, ctype="application/zip"):
    b = "----qa" + uuid.uuid4().hex
    body = (f"--{b}\r\nContent-Disposition: form-data; name=\"{field}\"; filename=\"{filename}\"\r\n"
            f"Content-Type: {ctype}\r\n\r\n").encode() + data + f"\r\n--{b}--\r\n".encode()
    return body, {"Content-Type": f"multipart/form-data; boundary={b}"}


def signup(meta, label):
    email = f"qa.p2{label}.{TAG}@example.com"
    pw = uuid.uuid4().hex + "Aa1!"
    c, out, _ = req("/api/auth/register", "POST", {"email": email, "password": pw, "full_name": f"QA فاز۲ {label}"})
    meta["emails"].append(email); save_meta(meta)
    dev = out.get("dev_code") if isinstance(out, dict) else None
    c, tok, _ = req("/api/auth/register/verify", "POST", {"email": email, "code": dev or "000000"})
    if isinstance(tok, dict) and tok.get("user_id"):
        meta["user_ids"].append(tok["user_id"]); save_meta(meta)
    return email, pw, (tok if isinstance(tok, dict) else {})


def main() -> int:
    meta = load_meta()
    meta.setdefault("media_files", [])
    adm = json.load(open(ADMIN_FILE))
    ah = {"Authorization": f"Bearer {adm['access_token']}"}

    # ---------- #8 security headers ----------
    c, _, h = html("/")
    csp = hdr(h, "Content-Security-Policy")
    rec("#8 shop: CSP present (frame-ancestors self, object-src none)", "frame-ancestors 'self'" in csp and "object-src 'none'" in csp, csp[:80])
    rec("#8 shop: X-Frame-Options SAMEORIGIN", hdr(h, "X-Frame-Options") == "SAMEORIGIN")
    rec("#8 shop: nosniff + Referrer-Policy + Permissions-Policy",
        hdr(h, "X-Content-Type-Options") == "nosniff" and hdr(h, "Referrer-Policy") and "camera=()" in hdr(h, "Permissions-Policy"))
    c, _, h = html("/login", host=ADMIN_HOST)
    csp = hdr(h, "Content-Security-Policy")
    rec("#8 admin: strict CSP (frame-ancestors none, form-action self)", "frame-ancestors 'none'" in csp and "form-action 'self'" in csp, csp[:80])
    rec("#8 admin: X-Frame-Options DENY", hdr(h, "X-Frame-Options") == "DENY")
    c, _, h = req("/api/catalog/health")
    rec("#8 API responses carry nosniff", hdr(h, "X-Content-Type-Options") == "nosniff", f"http {c}")
    c, body, h = html("/")
    m = re.search(r'/_next/static/[^"\']+\.js', body or "")
    if m:
        c2, _, h2 = req(m.group(0), headers={"Accept": "*/*"})
        rec("#8 static assets keep headers + immutable cache", hdr(h2, "X-Content-Type-Options") == "nosniff" and "immutable" in hdr(h2, "Cache-Control"), f"http {c2}")

    # ---------- #21 robots / sitemap / favicon ----------
    c, body, h = req("/robots.txt", headers={"Accept": "text/plain"})
    body = body if isinstance(body, str) else ""
    rec("#21 robots.txt served", c == 200 and "Disallow: /cart" in body and "Disallow: /account" in body and "Sitemap:" in body, f"http {c}")
    c, body, h = req("/sitemap.xml", headers={"Accept": "application/xml"})
    body = body if isinstance(body, str) else ""
    rec("#21 sitemap lists products and categories", c == 200 and "/product/" in body and "/category/" in body, f"urls={body.count('<url>')}")
    rec("#21 sitemap has no auth pages", "/login" not in body and "/register" not in body)
    c, _, h = req("/favicon.ico", headers={"Accept": "image/*"})
    rec("#21 /favicon.ico is a real image", c == 200 and hdr(h, "Content-Type").startswith("image/"), f"http {c} {hdr(h, 'Content-Type')}")

    # ---------- #19 / #20 metadata + SSR ----------
    c, prods, _ = req("/api/catalog/products")
    prods = prods if isinstance(prods, list) else []
    p = next((x for x in prods if x.get("slug") and not str(x["slug"]).isdigit()), prods[0] if prods else None)
    if p:
        c, _, h = req(f"/product/{p['id']}", headers={"Accept": "text/html"}, follow=False)
        loc = hdr(h, "Location")
        if p.get("slug"):
            rec("#20 numeric product URL 308 → slug URL", c in (301, 308) and (loc.endswith(f"/product/{p['slug']}") or loc.endswith("/product/" + quote(p["slug"]))), f"http {c} -> {loc}")
        c, body, _ = html(f"/product/{quote(p.get('slug') or str(p['id']))}")
        t = re.search(r"<title>(.*?)</title>", body or "", re.S)
        title = t.group(1) if t else ""
        rec("#19 product page title is the product name", c == 200 and p["name_fa"].split()[0] in title and title != "آی‌سنس", title[:60])
        rec("#19 product page has og:title, og:image, canonical", 'property="og:title"' in body and 'property="og:image"' in body and 'rel="canonical"' in body)
        c, sp, _ = req(f"/api/catalog/products/by-slug/{quote(p.get('slug') or 'x')}")
        rec("#20 catalog by-slug lookup", (c == 200 and sp.get("id") == p["id"]) if p.get("slug") else True, f"http {c}")
    c, body, _ = html("/shop")
    names = [x["name_fa"] for x in prods[:3]]
    rec("#20 /shop server-renders product names", c == 200 and all(n in (body or "") for n in names), f"{sum(n in (body or '') for n in names)}/{len(names)}")
    t = re.search(r"<title>(.*?)</title>", body or "", re.S)
    rec("#19 /shop has its own title", t and "فروشگاه" in t.group(1), t.group(1)[:60] if t else "")
    c, body, _ = html("/faq")
    rec("#20 /faq server-renders questions + FAQPage JSON-LD", c == 200 and "<summary" in (body or "") and "FAQPage" in (body or ""))
    if os.environ.get("QA_EXPECT_PROJECTS", "1") == "0":
        c, _, headers = req("/projects", headers={"Accept": "text/html"}, follow=False)
        destination = urlsplit(hdr(headers, "Location")).path
        rec("#20 disabled projects redirect to shop", c == 307 and destination == "/shop", f"http {c} to {destination}")
    else:
        c, body, _ = html("/projects")
        rec("#20 /projects server-renders h1", c == 200 and "<h1" in (body or "") and "پروژه‌های اجراشده" in (body or ""))
    c, body, _ = html("/login")
    rec("#19 login is noindex", 'name="robots" content="noindex' in (body or ""))
    c, body, _ = html("/")
    imgs = re.findall(r"<img [^>]*>", body or "")
    empty = [i for i in imgs if 'alt=""' in i]
    rec("#22 home images have alt text", len(imgs) > 0 and len(empty) <= max(1, len(imgs) // 5), f"empty={len(empty)}/{len(imgs)}")
    rec("#19 home has og + metadataBase-absolute og:image", 'property="og:image" content="http' in (body or ""))

    # ---------- #10 refresh revocation ----------
    email, pw, tok = signup(meta, "s")
    rec("#10 QA user signed up", bool(tok.get("refresh_token")))
    if tok.get("refresh_token"):
        c, _, _ = req("/api/auth/refresh", "POST", {"refresh_token": tok["refresh_token"]})
        rec("#10 refresh works", c == 200, f"http {c}")
        c, _, _ = req("/api/auth/logout", "POST", {"refresh_token": tok["refresh_token"]})
        c2, out, _ = req("/api/auth/refresh", "POST", {"refresh_token": tok["refresh_token"]})
        rec("#10 logout revokes that refresh token", c == 200 and c2 == 401, f"logout {c} refresh {c2}")
        c, t2, _ = req("/api/auth/login", "POST", {"email": email, "password": pw})
        t2 = t2 if isinstance(t2, dict) else {}
        h2 = {"Authorization": f"Bearer {t2.get('access_token', '')}"}
        newpw = uuid.uuid4().hex + "Bb2!"
        c, out, _ = req("/api/auth/account/password", "POST", {"current_password": pw, "new_password": newpw}, headers=h2)
        out = out if isinstance(out, dict) else {}
        c3, _, _ = req("/api/auth/refresh", "POST", {"refresh_token": t2.get("refresh_token", "")})
        c4, _, _ = req("/api/auth/me", headers=h2)
        rec("#10 password change revokes old sessions, keeps this device", c == 200 and c3 == 401 and c4 == 401 and bool(out.get("access_token")), f"change {c} oldrefresh {c3} oldme {c4}")
        h3 = {"Authorization": f"Bearer {out.get('access_token', '')}"}
        c5, _, _ = req("/api/auth/me", headers=h3)
        c, _, _ = req("/api/auth/logout-all", "POST", headers=h3)
        c6, _, _ = req("/api/auth/me", headers=h3)
        rec("#10 new token works, logout-all ends it", c5 == 200 and c == 200 and c6 == 401, f"me {c5} all {c} after {c6}")

    # ---------- #4 OTP cooldown + consult limit ----------
    e2 = f"qa.p2c.{TAG}@example.com"
    c, out, _ = req("/api/auth/register", "POST", {"email": e2, "password": uuid.uuid4().hex + "Aa1!", "full_name": "QA cooldown"})
    meta["emails"].append(e2); save_meta(meta)
    c2, out2, h = req("/api/auth/register/resend", "POST", {"email": e2})
    rec("#4 OTP resend within 60 s → 429 with Persian wait", c == 200 and c2 == 429 and "ثانیه" in detail_fa(out2) and hdr(h, "Retry-After"), f"{c}/{c2} {detail_fa(out2)[:40]}")
    _, _, tok2 = signup(meta, "k")
    if tok2.get("access_token"):
        uh = {"Authorization": f"Bearer {tok2['access_token']}"}
        body = {"contact_name": "QA مشاوره", "phone": "+989999990077", "project_type": "general",
                "details": {"topic": "QA rate limit", "city": "تهران"}}
        codes = []
        for _ in range(6):
            c, out, _ = req("/api/orders/consultations", "POST", body, headers=uh)
            codes.append(c)
            if isinstance(out, dict) and out.get("id"):
                meta["consult_ids"].append(out["id"]); save_meta(meta)
        rec("#4 consultations: 6th request in an hour → 429", codes[:5] == [200] * 5 and codes[5] == 429, f"{codes}")
    # guest cart: new carts are limited per IP (60/h); a known token never counts
    c, g, _ = req("/api/orders/guest/cart", "POST")
    gt = g.get("guest_token") if isinstance(g, dict) else None
    if gt:
        meta["guest_tokens"].append(gt); save_meta(meta)
    same = [req("/api/orders/guest/cart", "POST", headers={"X-Guest-Token": gt})[0] for _ in range(3)] if gt else []
    rec("#4 guest cart reuse is not limited", c == 200 and same == [200, 200, 200], f"{c} {same}")

    # ---------- #11 zip import ----------
    png = b"\x89PNG\r\n\x1a\n" + bytes(64)
    stem = f"qa-zip-{TAG}"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(f"{stem}.png", png)
        z.writestr(f"{stem}.html", b"plain text")
        z.writestr(f"{stem}-fake.png", b"plain text with a picture extension")
        z.writestr(f"{stem}.svg", b"<svg/>")
    body, mh = multipart("file", "qa.zip", buf.getvalue())
    c, out, _ = req("/api/catalog/admin/import/images-zip", "POST", raw_body=body, headers={**ah, **mh}, host=ADMIN_HOST)
    out = out if isinstance(out, dict) else {}
    saved = [x.get("saved") or x.get("image") for x in out.get("matched", [])]
    for s_ in saved:
        if s_:
            meta["media_files"].append(s_.rsplit("/", 1)[-1]); save_meta(meta)
    skipped = {x.get("file") for x in out.get("skipped", [])}
    rec("#11 zip import keeps only real images", c == 200 and out.get("files") == 1 and {f"{stem}.html", f"{stem}-fake.png", f"{stem}.svg"} <= skipped, f"http {c} files={out.get('files')} skipped={len(skipped)}")
    rec("#11 saved under a fresh name (no overwrite)", bool(saved) and saved[0] != f"/media/{stem}.png", str(saved[:1]))
    if saved and saved[0]:
        c, _, h = req(saved[0], headers={"Accept": "image/*"})
        rec("#11 /media image served inline with nosniff + sandbox CSP", c == 200 and hdr(h, "X-Content-Type-Options") == "nosniff" and "sandbox" in hdr(h, "Content-Security-Policy") and not hdr(h, "Content-Disposition"), f"http {c}")
    return summary()


if __name__ == "__main__":
    sys.exit(main())
