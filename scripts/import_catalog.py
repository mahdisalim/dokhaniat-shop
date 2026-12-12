#!/usr/bin/env python3
"""Import catalog from repo content/ folder (CSV + optional images).

Usage:
  python scripts/import_catalog.py --csv content/templates/catalog-import.csv [--dry-run]
  python scripts/import_catalog.py --csv content/my.csv --images content/images --api http://shop.local/api --token $ADMIN_JWT
  python scripts/import_catalog.py --clear-demo --api ... --token ...
"""
from __future__ import annotations
import argparse, csv, json, os, sys, urllib.request, urllib.error
from pathlib import Path

def req(method: str, url: str, token: str | None, data: bytes | None = None, content_type: str | None = None):
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if content_type:
        headers["Content-Type"] = content_type
    r = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(r, timeout=60) as resp:
            return resp.status, resp.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", type=Path)
    ap.add_argument("--images", type=Path, help="folder of images named by sku.ext")
    shop_domain = (os.environ.get("SHOP_DOMAIN") or "shop.local").strip().rstrip("/")
    default_api = f"http://{shop_domain}/api"
    ap.add_argument("--api", default=os.environ.get("MARKETPLACE_API") or os.environ.get("ISENSE_API") or default_api)
    ap.add_argument("--token", default=os.environ.get("MARKETPLACE_ADMIN_TOKEN") or os.environ.get("ISENSE_ADMIN_TOKEN", ""))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--clear-demo", action="store_true")
    args = ap.parse_args()
    api = args.api.rstrip("/")
    if args.clear_demo:
        st, body = req("POST", f"{api}/catalog/admin/clear-demo", args.token)
        print(st, body)
        return 0 if st < 300 else 1
    if not args.csv or not args.csv.exists():
        print("Provide --csv path", file=sys.stderr)
        return 2
    raw = args.csv.read_bytes()
    # multipart-ish: send as file via manual boundary
    boundary = "----marketplaceboundary"
    body = (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{args.csv.name}\"\r\n"
        f"Content-Type: text/csv\r\n\r\n"
    ).encode() + raw + f"\r\n--{boundary}--\r\n".encode()
    url = f"{api}/catalog/admin/import/csv?dry_run={'true' if args.dry_run else 'false'}"
    st, resp = req("POST", url, args.token, body, f"multipart/form-data; boundary={boundary}")
    print(st, resp)
    if args.images and args.images.exists() and not args.dry_run:
        import zipfile, io
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            for p in args.images.iterdir():
                if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".gif"}:
                    zf.write(p, p.name)
        zbody = (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"images.zip\"\r\n"
            f"Content-Type: application/zip\r\n\r\n"
        ).encode() + buf.getvalue() + f"\r\n--{boundary}--\r\n".encode()
        st2, resp2 = req("POST", f"{api}/catalog/admin/import/images-zip", args.token, zbody, f"multipart/form-data; boundary={boundary}")
        print(st2, resp2)
    return 0 if st < 300 else 1

if __name__ == "__main__":
    sys.exit(main())
