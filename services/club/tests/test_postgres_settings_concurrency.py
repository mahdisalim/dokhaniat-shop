"""PostgreSQL regression for concurrent first reads of club settings."""
from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.points.core import get_settings
from app.points.models import ClubSettings

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_POSTGRES_PERK_TESTS") != "1",
    reason="requires the dedicated migrated PostgreSQL CI database",
)


def test_postgres_concurrent_first_settings_read_creates_one_row(monkeypatch):
    with SessionLocal() as db:
        db.query(ClubSettings).filter_by(id=1).delete()
        db.commit()

    both_observed_missing = Barrier(2)
    original_get = Session.get

    def synchronized_get(self, entity, ident, **kwargs):
        value = original_get(self, entity, ident, **kwargs)
        if entity is ClubSettings and ident == 1 and value is None:
            both_observed_missing.wait(timeout=15)
        return value

    monkeypatch.setattr(Session, "get", synchronized_get)

    def read_settings() -> tuple[int, bool, bool]:
        with SessionLocal() as db:
            row = get_settings(db)
            value = (row.id, row.enabled, row.b2b_points_enabled)
            db.commit()
            return value

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(read_settings) for _ in range(2)]
            assert [future.result(timeout=30) for future in futures] == [(1, False, False)] * 2
        with SessionLocal() as db:
            assert db.query(ClubSettings).filter_by(id=1).count() == 1
    finally:
        with SessionLocal() as db:
            db.query(ClubSettings).filter_by(id=1).delete()
            db.commit()
