"""Create the notifications database on an existing Postgres volume.

init-databases.sql only runs on a fresh volume, so an existing install has no
`notifications` DB yet. Connects to the maintenance DB with the same
credentials and creates it once. Never prints the URL (it holds a password).
"""
from __future__ import annotations

import sys

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.config import settings


def main() -> int:
    url = make_url(settings.database_url)
    if not url.drivername.startswith("postgresql"):
        return 0
    name = url.database or "notifications"
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT", pool_pre_ping=True)
    with admin.connect() as c:
        exists = c.execute(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": name}).scalar()
        if not exists:
            if not name.replace("_", "").isalnum():
                print("refusing odd database name", file=sys.stderr)
                return 1
            c.execute(text(f'CREATE DATABASE "{name}"'))
            print(f"created database {name}", flush=True)
    admin.dispose()
    return 0


if __name__ == "__main__":
    sys.exit(main())
