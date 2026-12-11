#!/bin/sh
# Migrations run once in wallet-migrate; API and worker containers only start their commands.
set -e
case "${1:-serve}" in
  migrate)
    python -m app.bootstrap_runtime_role
    alembic upgrade head ;;
  serve)
    [ "${RUN_MIGRATIONS:-0}" = "1" ] && alembic upgrade head
    exec uvicorn app.main:app --host 0.0.0.0 --port 8000 ;;
  *) exec "$@" ;;
esac
