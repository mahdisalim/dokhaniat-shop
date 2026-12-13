# creator service

Owns creator profiles, affiliate activity, content submissions and moderation, notifications, and private media metadata. It calls core services over HTTP and keeps its own database and media storage.

## Compose, dependencies, and port

Compose services are `creator`, `creator-worker`, `creator-migrate`, and `creator-postgres`, all under profile `creators`. The API listens on internal port `8000`; the main gateway routes the creator host to `creator-panel` and its API requests to this service. There is no direct host port for the API.

## Configuration and migrations

`creator-migrate` runs Alembic before the API and worker. `CREATOR_DATABASE_URL` and `CREATOR_POSTGRES_PASSWORD` are configured by the root `.env.example` and `docker-compose.yml`. Other settings include `CREATOR_DATA_KEY`, `MEDIA_STORAGE`, `MEDIA_LOCAL_DIR`, `MEDIA_PUBLIC_BASE_URL`, `MEDIA_S3_*`, video limits, and storage quotas. Wallet routes are gated by `FEATURE_WALLET`, `FEATURE_WALLET_CREATOR`, and `FEATURE_WALLET_OFFERS`, all off by default. See Compose for exact defaults; do not put credentials in this repository.

## Run and verify

```bash
pip install -r requirements-test.txt
pytest -q
```

For local development, run the service entrypoint with a configured database; in Compose, set `COMPOSE_PROFILES=creators`. Back up the creator database and media volume before migrations. Key routes include `/me/profile`, `/me/affiliate/*`, `/articles`, `/videos`, `/admin/creators`, and `/admin/moderation`. See [ops/README.md](../../ops/README.md).
