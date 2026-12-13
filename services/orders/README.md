# orders service

Carts (user + guest), checkout, orders, **per-vendor sub-orders**, quotes, discount codes,
consultations, support tickets. Own database (`ORDERS_DATABASE_URL`); talks to catalog
(`CATALOG_SERVICE_URL`), payments and notifications only over HTTP.

## Marketplace (Phase 0) — `app/vendor_split.py`

* `vendor_orders`: one row per (order, vendor). The customer pays the parent order once; each
  vendor will see only its own sub-order (vendor panel: Phase 1).
* `order_items.vendor_id / offer_id / vendor_order_id` are filled from the catalog's buy-box
  offer at checkout; `split_order()` runs at checkout and when a quote becomes an order.
* Fulfilment modes are `vendor_direct`, `in_person_pickup`, `platform_warehouse`, and `platform_fulfilment`; legacy shipping names are normalized. Wholesale is a sales channel, not a fulfilment mode. `RESPONSIBILITY_TRANSFER` records where responsibility passes (see docs/architecture.md §13).
* `VENDOR_PICKUP_ENABLED` defaults to false for new seller-pickup orders. Orders filters that option and rejects an explicit choice while disabled; existing order snapshots and their lifecycle remain supported.
* Migration `012_vendor_orders` backfills one platform sub-order for every existing order.

Config: `DATABASE_URL`, `REDIS_URL`, `JWT_*`, `CATALOG_SERVICE_URL`, `PAYMENTS_SERVICE_URL`,
`AUTH_SERVICE_URL`, `NOTIFICATIONS_SERVICE_URL`, `PUBLIC_BASE_URL`, `ADMIN_BASE_URL`,
`INTERNAL_API_TOKEN`, `PLATFORM_VENDOR_ID`, `BRAND_NAME_FA`.
The quote-hold sweep runs as the separate `orders-worker` (`python -m app.sweep_worker`).
Tests: `pytest -q`.

## Saved-address checkout

Customer and quote checkout accepts `address_id` only. Create the saved address first with
`POST /addresses`; its recipient name, mobile, city, street address, and normalized 10-digit postal
code are validated by Orders. The client `shipping_address` text is ignored. Orders keeps the
legacy combined field for compatibility and snapshots the recipient and address into separate
nullable `ship_*` columns so old orders remain readable. Address list responses deliberately allow
older rows with missing postal codes; checkout rejects those rows until the customer edits them.

## Compose, migrations, and configuration

Compose services are `orders`, `orders-worker`, and `orders-migrate`; the API listens on internal port `8000` and is not published directly. `orders-migrate` applies Alembic before the API and worker start. The worker owns quote-hold expiry work so scaling the API does not run duplicate sweeps.

Compose maps `ORDERS_DATABASE_URL`, `REDIS_URL`, service URLs, `FEATURE_WHOLESALE`, and delivery/B2B settings from the root `.env.example`; full defaults are in `docker-compose.yml`. `FEATURE_WHOLESALE` defaults off. Run `pip install -r requirements-dev.txt && pytest -q`; back up the orders database and private media volume before migrations. See [ops/README.md](../../ops/README.md).
