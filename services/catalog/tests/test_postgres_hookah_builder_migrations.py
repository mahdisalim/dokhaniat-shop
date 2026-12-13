"""Real Alembic + entrypoint seed flow on an explicitly disposable PostgreSQL database."""
import json
import os
import subprocess
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url


CATALOG_DIR = Path(__file__).resolve().parents[1]
LEGACY_REVISION = "034_taste_builder_event_daily"


def _run_catalog(*args: str, env: dict[str, str]) -> str:
    result = subprocess.run(
        list(args),
        cwd=CATALOG_DIR,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, (
        f"Command failed: {' '.join(args)}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )
    return result.stdout


def _slots(engine) -> list[dict]:
    with engine.connect() as connection:
        return [dict(row) for row in connection.execute(text(
            "SELECT key, sort_order FROM builder_slots ORDER BY sort_order, id"
        )).mappings().all()]


def test_empty_postgres_upgrade_seed_and_035_downgrade_upgrade_cycle():
    if os.environ.get("RUN_POSTGRES_CATALOG_TESTS") != "1":
        pytest.skip("Only runs against the workflow's disposable PostgreSQL service")
    if os.environ.get("CI_DISPOSABLE_DATABASE") != "1":
        pytest.fail("Refusing to reset a PostgreSQL schema without the disposable-database guard")

    if os.environ.get("GITHUB_ACTIONS") != "true":
        pytest.fail("Refusing to reset PostgreSQL outside GitHub Actions")

    database_url = os.environ.get("DATABASE_URL", "")
    url = make_url(database_url)
    if url.drivername != "postgresql+psycopg" or url.host not in {"localhost", "127.0.0.1"} or url.database != "migration_test":
        pytest.fail("Refusing to reset anything except the local migration_test PostgreSQL database")

    env = os.environ.copy()
    engine = create_engine(database_url, pool_pre_ping=True)
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql("DROP SCHEMA public CASCADE")
            connection.exec_driver_sql("CREATE SCHEMA public")
            table_count = connection.execute(text(
                "SELECT count(*) FROM information_schema.tables "
                "WHERE table_schema = 'public' AND table_type = 'BASE TABLE'"
            )).scalar_one()
            assert table_count == 0

        seed_output = _run_catalog("sh", "entrypoint.sh", "migrate", env=env)
        seeded = _slots(engine)
        keys = [row["key"] for row in seeded]
        assert keys[0] == "stem"
        assert keys.index("mouthpiece") > keys.index("bowl")
        assert next(row["sort_order"] for row in seeded if row["key"] == "mouthpiece") == 40
        print("Fresh PostgreSQL: entrypoint.sh migrate (Alembic head + app.seed) passed; slot order:", keys)
        for line in seed_output.splitlines():
            if "hookah_builder_seed" in line:
                print(line)

        _run_catalog("alembic", "downgrade", LEGACY_REVISION, env=env)
        with engine.begin() as connection:
            mouthpiece_id = connection.execute(text(
                "SELECT id FROM builder_slots WHERE key = 'mouthpiece'"
            )).scalar_one()
            connection.execute(text(
                "DELETE FROM slot_rules WHERE slot_a_id = :slot_id OR slot_b_id = :slot_id"
            ), {"slot_id": mouthpiece_id})
            connection.execute(text("DELETE FROM builder_slots WHERE id = :slot_id"), {"slot_id": mouthpiece_id})
            bowl_id = connection.execute(text(
                "SELECT id FROM builder_slots WHERE key = 'bowl'"
            )).scalar_one()
            legacy_required = '["bowl_seat"]'
            connection.execute(text(
                "UPDATE builder_slots SET required_interface_keys_json = :value WHERE id = :bowl_id"
            ), {"value": legacy_required, "bowl_id": bowl_id})

        _run_catalog("alembic", "upgrade", "head", env=env)
        upgraded = _slots(engine)
        upgraded_keys = [row["key"] for row in upgraded]
        assert upgraded_keys.index("mouthpiece") > upgraded_keys.index("bowl")
        assert next(row["sort_order"] for row in upgraded if row["key"] == "mouthpiece") == 40
        with engine.connect() as connection:
            required = connection.execute(text(
                "SELECT required_interface_keys_json FROM builder_slots WHERE key = 'bowl'"
            )).scalar_one()
            assert json.loads(required) == ["bowl_seat", "hmd_seat"]
        print("Existing-slot PostgreSQL upgrade: mouthpiece=40 and hmd_seat added passed")

        _run_catalog("alembic", "downgrade", LEGACY_REVISION, env=env)
        with engine.connect() as connection:
            keys_after_downgrade = connection.execute(text(
                "SELECT key FROM builder_slots ORDER BY sort_order, id"
            )).scalars().all()
            required = connection.execute(text(
                "SELECT required_interface_keys_json FROM builder_slots WHERE key = 'bowl'"
            )).scalar_one()
        assert "mouthpiece" not in keys_after_downgrade
        assert required == '["bowl_seat"]'

        _run_catalog("alembic", "upgrade", "head", env=env)
        cycled = _slots(engine)
        cycled_keys = [row["key"] for row in cycled]
        assert cycled_keys.index("mouthpiece") > cycled_keys.index("bowl")
        assert next(row["sort_order"] for row in cycled if row["key"] == "mouthpiece") == 40
        print("Existing-slot PostgreSQL downgrade/upgrade cycle passed")
    finally:
        engine.dispose()
