# payments service

One payment per parent order (the customer pays once; the order is then split per vendor in the
orders service). `PaymentGateway` interface (`start` / `verify`); only the `fake` gateway is
enabled until Phase 3 (real gateway, settlement, commission ledger, vendor payouts).

Config: `DATABASE_URL`, `JWT_*`, `ORDERS_SERVICE_URL`, `PUBLIC_BASE_URL` (callbacks),
`INTERNAL_API_TOKEN`, `PAYMENT_GATEWAY`. Tests: `pytest -q`.
