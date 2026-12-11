"""Provision the least-privilege application role before schema migrations."""
from __future__ import annotations

import os
import re

from psycopg import sql
from sqlalchemy import create_engine, text

from app.config import settings


def ensure_runtime_role() -> None:
    runtime_user = os.environ.get("WALLET_RUNTIME_USER", "wallet_app")
    runtime_password = os.environ.get("WALLET_RUNTIME_PASSWORD", "")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", runtime_user):
        raise RuntimeError("WALLET_RUNTIME_USER must be a simple PostgreSQL role name")
    if not runtime_password or runtime_password.startswith("CHANGE_ME"):
        raise RuntimeError("Set WALLET_RUNTIME_PASSWORD before running wallet migrations")

    engine = create_engine(settings.database_url, pool_pre_ping=True)
    try:
        if engine.dialect.name != "postgresql":
            return
        with engine.begin() as connection:
            exists = connection.execute(
                text("SELECT 1 FROM pg_roles WHERE rolname = :role"), {"role": runtime_user}
            ).scalar()
            raw_connection = connection.connection.driver_connection
            if exists:
                statement = sql.SQL("ALTER ROLE {} LOGIN PASSWORD {}").format(
                    sql.Identifier(runtime_user), sql.Literal(runtime_password)
                )
            else:
                statement = sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                    sql.Identifier(runtime_user), sql.Literal(runtime_password)
                )
            raw_connection.execute(statement)
    finally:
        engine.dispose()


if __name__ == "__main__":
    ensure_runtime_role()
