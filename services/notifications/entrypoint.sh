#!/bin/sh
# Same layout as the other services:
#   entrypoint.sh migrate   -> create the database if missing, alembic upgrade head, exit
#   entrypoint.sh serve     -> API only (default)
#   entrypoint.sh <cmd...>  -> exec the command (e.g. the delivery worker)
set -e
migrate() {
  python -m app.ensure_db
  alembic upgrade head
}
case "${1:-serve}" in
  migrate) migrate ;;
  serve)
    [ "${RUN_MIGRATIONS:-0}" = "1" ] && migrate
    exec uvicorn app.main:app --host 0.0.0.0 --port 8000 ;;
  *) exec "$@" ;;
esac
