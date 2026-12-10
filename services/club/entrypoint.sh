#!/bin/sh
set -e
case "${1:-serve}" in
  migrate)
    python -m app.ensure_db
    alembic upgrade head
    ;;
  serve)
    [ "${RUN_MIGRATIONS:-0}" = "1" ] && { python -m app.ensure_db; alembic upgrade head; }
    exec uvicorn app.main:app --host 0.0.0.0 --port 8000
    ;;
  *) exec "$@" ;;
esac
