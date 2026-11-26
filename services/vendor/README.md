# vendor service (Phase 1 vendor ecosystem)

Separate deploy unit (`compose.vendor.yml`) with its **own Postgres database**. It owns vendor
onboarding (application → approval → suspend/reactivate), document metadata (placeholder),
new-product requests and a sub-order inbox **projection**. It never reads a core database: it calls
core internal APIs over HTTP (`X-Internal-Token`) and receives `suborder.upsert` events from orders.

| Route | Who |
|---|---|
| `POST /applications`, `GET/PATCH /me`, `GET/POST /me/documents` | logged-in user (core JWT) |
| `GET /products/search`, `GET/POST /offers`, `PATCH /offers/{id}` (→ catalog) | approved vendor |
| `GET/POST /product-requests` | approved vendor |
| `GET /suborders`, `GET /suborders/{id}`, `POST /suborders/{id}/status` (→ orders), `POST /suborders/resync` | approved vendor |
| `GET /dashboard`, `GET /meta` | approved vendor / public |
| `/admin/vendors[/{id}[/approve|suspend|reactivate|reject]]`, `/admin/product-requests[...]` | super_admin (via the core admin host) |
| `POST /internal/events` | orders (internal token; idempotent by `event_id`, newer `version` wins) |

Approval upserts the catalog vendor (`POST /internal/vendors`) and grants the auth role
(`POST /internal/users/{id}/role`). The first time a **paid** sub-order arrives the vendor is notified
(`vendor_new_suborder`, email + SMS through the notifications service). `vendor-worker`
(`python -m app.worker`) resyncs every approved vendor's sub-orders every `RESYNC_INTERVAL_SEC`.

Config: `DATABASE_URL`, `JWT_SECRET` / `JWT_ALGORITHM` (same as core), `INTERNAL_API_TOKEN` (same as
core), `CATALOG_SERVICE_URL`, `ORDERS_SERVICE_URL`, `AUTH_SERVICE_URL`, `NOTIFICATIONS_SERVICE_URL`,
`VENDOR_PANEL_URL`, `CORS_ORIGINS`. Tests: `pytest -q`.
