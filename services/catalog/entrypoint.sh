#!/bin/sh
# #30: migrations (+ seed) run once in the one-shot "catalog-migrate" service, not on every API start.
#   entrypoint.sh migrate   -> alembic upgrade head + seed, then exit
#   entrypoint.sh serve     -> API only (default). RUN_MIGRATIONS=1 keeps the old behaviour for dev.
#   entrypoint.sh <cmd...>  -> exec the command (e.g. the orders sweep worker)
set -e
migrate() {
  alembic upgrade head
  python -m app.seed
}
case "${1:-serve}" in
  migrate) migrate ;;
  serve)
    [ "${RUN_MIGRATIONS:-0}" = "1" ] && migrate
    exec uvicorn app.main:app --host 0.0.0.0 --port 8000 ;;
  *) exec "$@" ;;
esac
