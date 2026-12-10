# Club service

The club service owns its database and processes orders asynchronously. It is intentionally
disabled unless the Compose `club` profile is selected and its `club_settings.enabled` value is
turned on by the future admin flow. Checkout never waits for this service.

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
