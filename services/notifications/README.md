# notifications service

Internal-only outbox for email and SMS (no public gateway route). Other services enqueue events
over `/internal/*` with `X-Internal-Token`; a worker delivers them with retries.

Templates are Persian RTL and brand-neutral: `{shop_name}` comes from `SHOP_NAME_FA`
(compose passes `BRAND_NAME_FA`), `{site_url}` from `PUBLIC_BASE_URL`. Admin overrides live in the
`templates` table. More: [docs/notifications.md](../../docs/notifications.md).

Config: `DATABASE_URL`, `INTERNAL_API_TOKEN`, `AUTH_SERVICE_URL`, `PUBLIC_BASE_URL`,
`ADMIN_BASE_URL`, `SHOP_NAME_FA`, SMTP / SMS provider settings. Tests: `pytest -q`.

## Compose, migrations, and configuration

Compose services are `notifications`, `notifications-worker`, and `notifications-migrate`. The API listens on internal port `8000`; it has no public gateway route. The migration service runs Alembic before the API and worker start. The service uses its own logical database on the core Postgres container.

Provider and brand settings are passed from the root `.env.example` through `docker-compose.yml`; relevant names include `NOTIF_MAIL_PROVIDER`, `NOTIF_SMS_PROVIDER`, `NOTIF_SMS_NON_OTP_ENABLED`, `SMTP_*`, `KAVENEGAR_*`, `PUBLIC_BASE_URL`, and `ADMIN_BASE_URL`. Keep credentials in the server `.env`, never in this repository. Run `pip install -r requirements-dev.txt && pytest -q`; back up the database before migrations. See [docs/notifications.md](../../docs/notifications.md) and [ops/README.md](../../ops/README.md).
