# payments service

One payment per parent order (the customer pays once; the order is then split per vendor in the
orders service). The `PaymentGateway` interface exposes `start` / `verify`; only the `fake`
gateway adapter is wired in this repository. A real payment provider requires separate integration.
Ledger and payout-related code exists; its presence does not establish a live settlement service.

Config: `DATABASE_URL`, `JWT_*`, `ORDERS_SERVICE_URL`, `PUBLIC_BASE_URL` (callbacks),
`INTERNAL_API_TOKEN`, `PAYMENT_GATEWAY`. Tests: `pytest -q`.

## Compose, migrations, and configuration

Compose services are `payments` and `payments-migrate`; the API listens on internal port `8000` and is reached through the gateway or service-to-service HTTP. The one-shot migration service runs Alembic before startup. The service uses the `PAYMENTS_DATABASE_URL` logical database in core Postgres.

`PAYMENT_GATEWAY` and `FAKE_GATEWAY_AUTO_APPROVE` are read from the root `.env.example`. The currently wired gateway is the fake test gateway; no real payment provider is configured by this repository. Wallet-related behavior is gated by `FEATURE_WALLET*` values, which default off in Compose. Run `pip install -r requirements-dev.txt && pytest -q`; back up the payments database before migrations. See [ops/README.md](../../ops/README.md).
