#!/usr/bin/env python3
"""CLI wrapper around catalog.app.builder.seed."""
from __future__ import annotations
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "services" / "catalog"))
from app.db import SessionLocal
from app.builder.seed import seed_builder_rules

def main():
    db = SessionLocal()
    try:
        print(json.dumps({"ok": True, "counts": seed_builder_rules(db)}, ensure_ascii=False))
    finally:
        db.close()

if __name__ == "__main__":
    main()
