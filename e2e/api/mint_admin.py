#!/usr/bin/env python3
"""Run inside the auth container: write an admin token bundle to ADMIN_FILE (0600). Prints no token."""
import json, os, sys
from app.db import SessionLocal
from app.models import User
from app.identity import tokens_for

out = os.environ.get("ADMIN_FILE", "/tmp/qa-admin.json")
db = SessionLocal()
try:
    a = db.query(User).filter(User.role == "admin", User.is_active.is_(True)).order_by(User.id.asc()).first()
    if not a:
        print("mint-admin: no active admin"); sys.exit(1)
    b = tokens_for(a)
    d = b.model_dump() if hasattr(b, "model_dump") else dict(b)
    with open(out + ".tmp", "w") as f:
        json.dump({"access_token": d["access_token"], "refresh_token": d["refresh_token"], "full_name": d.get("full_name") or "ادمین", "role": "admin", "user_id": a.id}, f)
    os.replace(out + ".tmp", out); os.chmod(out, 0o600)
    print(f"mint-admin: ok admin_id={a.id}")
finally:
    db.close()
