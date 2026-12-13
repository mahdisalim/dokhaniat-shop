# wallet service

Owns the Wallet ledger, balances, holds, refunds, gifts, vendor debt, offers, and payout operations. It uses a dedicated Postgres service and communicates with orders, payments, vendors, creators, and notifications over HTTP.

## Compose, dependencies, and port

Compose services are `wallet`, `wallet-worker`, `wallet-migrate`, and `wallet-postgres`, all under profile `wallet`. The API listens on internal port `8000`, with `/health` for health checks. It is not published directly to the host; the main `gateway` proxies `/api/wallet/` only when `FEATURE_WALLET` is enabled. `wallet-migrate` runs Alembic before API and worker startup.

## Configuration and feature switches

The root `.env.example` and `docker-compose.yml` define `WALLET_DATABASE_URL`, the runtime and migration database users, `WALLET_PGDATA_VOLUME`, and `WALLET_WAL_ARCHIVE_VOLUME`. Wallet behavior is gated by `FEATURE_WALLET` and more specific `FEATURE_WALLET_*` switches; Compose defaults them off. Limits, debt policy, gift windows, settlement timing, and synchronization overlap are environment settings rather than fixed UI defaults. Set only values that are present in the environment example and Compose configuration.

## Run, test, and back up

```bash
pip install -r requirements-dev.txt
pytest -q
```

Set `COMPOSE_PROFILES=wallet` to start the API, worker, migration job, and separate database. Back up the Wallet database, base-backup/WAL archive volumes, and markers before migration or recovery work; follow the procedures in `docs/wallet/` and [ops/README.md](../../ops/README.md). Key API areas include `/admin/overview`, `/admin/withdrawals`, `/admin/gift-campaigns`, `/me/finance`, `/me/offers`, and internal holder ledger/payment routes.
