# vendor service (vendor ecosystem: Phase 1 + Phase 2a onboarding/KYC)

Separate deploy unit (`compose.vendor.yml`) with its **own Postgres database** and a private file
volume. It owns vendor onboarding/KYC (wizard → review → approve / needs changes / reject → suspend /
reactivate), licences with expiry, private documents, the payout account, an audit log, new-product
requests and a sub-order inbox **projection**. It never reads a core database: it calls core internal
APIs over HTTP (`X-Internal-Token`) and receives `suborder.upsert` events from orders.

New onboarding requires a normalized 10-digit postal code for the store and warehouse. A pickup
postal code is required only when in-person pickup is enabled. These fields are added as nullable
columns; an existing approved vendor with missing postal data stays active and sees a completion
reminder until the information is updated.

`VENDOR_PICKUP_ENABLED` defaults to false independently in this service and Orders. Check both runtime configurations when diagnosing pickup. The current seller-panel UI hides pickup regardless of the flag; the planned change is tracked in PR #71 and is not part of this main revision. Existing order snapshots are not controlled by the new-order flag.

| Route | Who |
|---|---|
| `POST /applications` (start a draft), `GET/PATCH /me` | logged-in user (core JWT) |
| `GET /me/onboarding`, `PUT /me/onboarding/{identity,store,finance,operations}`, `POST /me/onboarding/submit` | applicant |
| `POST /me/logo`, `POST/PUT/DELETE /me/licenses[/{id}]`, `GET/POST/DELETE /me/documents[/{id}]`, `GET /me/documents/{id}/file` | applicant (multipart uploads, private files) |
| `GET /me/notification-settings`, `PUT /me/notification-settings/prefs`, `PUT/DELETE /me/notification-email`, `POST /me/notification-email/{resend,verify}` | applicant / vendor (optional email; sending gated by `VENDOR_EMAIL_ENABLED`) |
| `GET /me/notifications`, `POST /me/notifications/read` | applicant / vendor (in-app inbox) |
| `GET /logos/{name}` | public (logo only) |
| `GET /products/search`, `GET/POST /offers`, `PATCH /offers/{id}` (→ catalog) | approved vendor that may sell (`403 license_expired` when blocked) |
| `GET/POST /product-requests` | approved vendor |
| `GET /suborders`, `GET /suborders/{id}`, `POST /suborders/{id}/status` (→ orders), `POST /suborders/resync` | approved vendor |
| `GET /dashboard`, `GET /meta` | approved vendor / public |
| `/admin/vendors[?status=]`, `/admin/vendors/{id}[/onboarding|/audit|/logo]` | super_admin (via the core admin host) |
| `POST /admin/vendors/{id}/sections/{section}`, `/admin/licenses/{id}/decision`, `PATCH /admin/licenses/{id}`, `/admin/documents/{id}/decision`, `GET /admin/documents/{id}/file` | super_admin (reason required on reject; views audit-logged) |
| `POST /admin/vendors/{id}/{request-changes,approve,reject,suspend,reactivate,reveal}`, `POST /admin/maintenance/license-sweep` | super_admin |
| `/admin/product-requests[...]` | super_admin |
| `POST /internal/events` | orders (internal token; idempotent by `event_id`, newer `version` wins) |

Seller login and registration are owned by the independent seller Auth service and its database.
Approval upserts the catalog vendor (`POST /internal/vendors`) and copies the logo to catalog media
(`PUT /internal/vendors/{id}/logo`); approval, suspension and licence blocks only change the seller's
vendor profile and catalog visibility, never the seller identity or account role.
The catalog vendor is `active` only while the profile is approved and no required licence has expired.
`vendor-worker` (`python -m app.worker`) resyncs sub-orders every `RESYNC_INTERVAL_SEC` and runs the
licence sweep (reminders, auto-block / unblock, catalog reconcile) every `LICENSE_SWEEP_INTERVAL_SEC`.
Notifications: `vendor_new_suborder`, `vendor_onboarding_status`, `vendor_license_expiring`,
`vendor_license_expired` — always stored in the in-app inbox. Non-OTP SMS requires
`NOTIF_SMS_NON_OTP_ENABLED=true` and an approved event-specific Kavenegar template. Email is sent only
when `VENDOR_EMAIL_ENABLED` is on, the vendor verified a notification email and opted in for that group
(`new_order`, `review`, `licence`). `vendor_email_verify` carries the email code by email.

Config: `DATABASE_URL`, `JWT_SECRET` / `JWT_ALGORITHM` (same as core), `INTERNAL_API_TOKEN` (same as
core), `CATALOG_SERVICE_URL`, `ORDERS_SERVICE_URL`, `AUTH_SERVICE_URL`, `NOTIFICATIONS_SERVICE_URL`,
`VENDOR_PANEL_URL`, `CORS_ORIGINS`, and for 2a: `NOTIF_SMS_NON_OTP_ENABLED` (false),
`VENDOR_DATA_KEY` (required, ≥16 chars; encrypts
national IDs and IBANs — back it up), `VENDOR_MEDIA_DIR`, `VENDOR_DOC_MAX_MB` (8), `VENDOR_LOGO_MAX_MB`
(2), `LICENSE_TYPES_JSON` (⚖ which licences are required needs legal review), `LICENSE_REMINDER_DAYS`
(`30,7,1`), `LICENSE_SWEEP_INTERVAL_SEC` (3600), `VENDOR_EMAIL_ENABLED` (false). The image needs `cryptography` (overlay builds install
it from `vendor-wheels/vendor/`). Tests: `pytest -q`.


## Phase 2b (delivery terms, returns)

- `GET/PUT /me/delivery` — modes the vendor offers (`vendor_direct`, `in_person_pickup`,
  `platform_fulfilment` if the platform enabled it) and the vendor-written terms per mode; pushed to the
  catalog when approved.
- `GET /returns`, `GET /returns/{id}`, `POST /returns/{id}/decision` (approve / reject / received /
  complete), `POST /returns/resync` — projection of the orders returns (`return.upsert` events);
  decisions are forwarded to orders `/internal/returns/{id}/decision`.
- Notification groups `returns` and `fulfilment` (collection scheduled, hub rejected, handover failed).
- Migration `004_delivery_returns` (back up first). See docs/architecture.md §13.10.

## Phase 2b.1 (shipping methods)

- `PUT /me/delivery` → `vendor_direct.methods`: 1–4 store-level methods, each `{id, name_fa, pricing: flat|weight,
  flat_toman | bands[{max_grams, fee_toman}] (ascending, last open-ended), free_over_toman, eta_days_min/max,
  coverage: vendor_city|nationwide}`; Persian validation codes `bands_incomplete`, `bands_not_ascending`,
  `method_name_required`, `method_name_duplicate`, `too_many_methods`, `vendor_city_required`, `eta_required`,
  `bad_eta`, `rate_required`. Old clients sending `rate_toman` get one flat `default` method.
- `POST/PATCH /offers` accept `weight_grams` (the seller's packed weight; `null` clears it → product weight).
- Migration `005_shipping_methods` (back up first). See docs/architecture.md §13.11.

## Compose, migrations, and configuration

This service runs in the separate `compose.vendor.yml` project as `vendor`, `vendor-worker`, and `vendor-migrate`. The API listens on internal port `8000`; `vendor-gateway` is the only service with a host binding (default `127.0.0.1:8094`). `vendor-migrate` applies Alembic before the API and worker start. The stack owns a separate Postgres service and private media volume.

Use `docker compose -f compose.vendor.yml --env-file .env.vendor up -d --build`. `.env.vendor.example` and `compose.vendor.yml` define the stack's names and defaults; required values include `VENDOR_POSTGRES_USER`, `VENDOR_POSTGRES_PASSWORD`, `VENDOR_DATA_KEY`, `JWT_SECRET`, and `INTERNAL_API_TOKEN`. Wallet and wholesale integrations are controlled by feature switches and default off. Run `pip install -r requirements-dev.txt && pytest -q` from `services/vendor`. Back up the vendor database and `VENDOR_MEDIA_VOLUME` before migrations; see [ops/README.md](../../ops/README.md).
