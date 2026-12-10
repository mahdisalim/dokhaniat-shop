"""Create the club database on an existing shared Postgres volume."""
import sys
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from app.config import settings


def main() -> int:
    url = make_url(settings.database_url)
    if not url.drivername.startswith("postgresql"):
        return 0
    name = url.database or "club"
    if not name.replace("_", "").isalnum():
        print("refusing odd database name", file=sys.stderr)
        return 1
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT", pool_pre_ping=True)
    with admin.connect() as conn:
        exists = conn.execute(text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": name}).scalar()
        if not exists:
            conn.execute(text(f'CREATE DATABASE "{name}"'))
    admin.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
