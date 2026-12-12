"""Tiny HTTP + result helpers for the live API checks. Never prints secrets or tokens."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

BASE = os.environ.get("SHOP_URL") or os.environ.get("E2E_BASE_URL", "http://127.0.0.1")
BASE = BASE.rstrip("/")
SHOP_HOST = os.environ.get("SHOP_HOST", "shop.local")
ADMIN_HOST = os.environ.get("ADMIN_HOST", "admin.shop.local")
META = os.environ.get("META_FILE", "/tmp/qa-meta.json")

RESULTS: list[tuple[str, bool, str]] = []


def rec(name: str, ok: bool, note: str = "") -> bool:
    RESULTS.append((name, bool(ok), note))
    print(("PASS " if ok else "FAIL ") + name + (f"  - {note}" if note else ""), flush=True)
    return bool(ok)


LAST_RAW: dict = {"h": None}  # raw headers of the last response (duplicates kept)


def req(path, method="GET", data=None, headers=None, host=None, timeout=30, raw_body=None, follow=True):
    url = path if path.startswith("http") else f"{BASE}{path}"
    h = {"Accept": "application/json", "Host": host or SHOP_HOST, **(headers or {})}
    body = raw_body
    if data is not None:
        body = json.dumps(data).encode()
        h.setdefault("Content-Type", "application/json")
    r = urllib.request.Request(url, data=body, headers=h, method=method)
    opener = urllib.request.build_opener() if follow else urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(r, timeout=timeout) as resp:
            LAST_RAW["h"] = resp.headers
            return resp.status, _decode(resp.read()), dict(resp.headers)
    except urllib.error.HTTPError as e:
        LAST_RAW["h"] = e.headers
        return e.code, _decode(e.read()), dict(e.headers or {})
    except Exception as e:  # network
        return 0, type(e).__name__, {}


def complete_signup(identifier, code, password):
    status, proof, headers = req("/api/auth/register/verified/verify", "POST", {
        "identifier": identifier, "code": code,
    })
    if status != 200 or not isinstance(proof, dict) or not proof.get("ticket"):
        return status, proof, headers
    return req("/api/auth/register/verified/complete", "POST", {
        "ticket": proof["ticket"], "password": password, "accept_terms": True,
    })


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def _decode(raw: bytes):
    if not raw:
        return None
    try:
        return json.loads(raw.decode())
    except Exception:
        return raw.decode(errors="replace")[:500000]


def detail_fa(out) -> str:
    if isinstance(out, dict):
        d = out.get("detail", out)
        if isinstance(d, dict):
            return str(d.get("message_fa") or d.get("message") or d.get("code") or "")[:200]
        return str(d)[:200]
    return str(out)[:200]


def load_meta() -> dict:
    if os.path.exists(META):
        return json.load(open(META))
    return {"emails": [], "user_ids": [], "product_ids": [], "order_ids": [], "quote_ids": [], "consult_ids": [], "guest_tokens": [], "review_ids": []}


def save_meta(m: dict) -> None:
    tmp = META + ".tmp"
    with open(tmp, "w") as f:
        json.dump(m, f)
    os.replace(tmp, META)
    os.chmod(META, 0o600)


def summary() -> int:
    bad = [r for r in RESULTS if not r[1]]
    print(f"\nSUMMARY passed={len(RESULTS) - len(bad)} failed={len(bad)}")
    for n, _, note in bad:
        print(f"  FAILED: {n} {note}")
    return 1 if bad else 0
