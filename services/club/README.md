# Club service

The club service owns its database and processes orders asynchronously. It is intentionally
disabled unless the Compose `club` profile is selected and its `club_settings.enabled` value is
turned on. The admin panel includes a Club settings control; its availability in a particular
deployment depends on that deployment's profiles and feature flags. Points processing is asynchronous;
checkout can also make time-limited synchronous requests for Club pricing and perks when configured.

```sh
docker compose --profile club up -d --build club club-worker
```

The gateway exposes the service under `/api/club/`; internal endpoints are rejected by the
gateway and also require `X-Internal-Token` at the service boundary. The worker polls the private
orders feed, finalizes points after the configured return window, applies reversals, and expires
balances oldest-expiring first.

Migration `001_foundation` creates only schema; it does not seed fake customers, orders, tiers,
rewards, or business settings.

For offline overlay builds, `PIP_NO_INDEX=1` requires the selected `PYTHON_BASE_IMAGE` to already
contain the runtime packages listed in `requirements.txt`. The repository does not include a
`vendor/` wheelhouse; the CI workflow prepares the dependency base before building the overlay.

## Compose, migrations, and configuration

The optional Compose services are `club`, `club-worker`, and `club-migrate`, all under profile `club`; the API listens on internal port `8000` and is reachable through `/api/club/`. `club-migrate` applies Alembic before the API and worker start. No service port is published directly to the host.

Use `COMPOSE_PROFILES=club` to start these containers. `club_settings.enabled` remains a separate service setting. The root `.env.example` and `docker-compose.yml` list the environment values, including `CLUB_SERVICE_URL`, `CLUB_WORKER_INTERVAL_SEC`, and `CLUB_ORDER_FEED_LAG_SEC`. Tests: `pip install -r requirements-dev.txt && pytest -q`. Back up the shared core Postgres data before migrations; see [ops/README.md](../../ops/README.md).
