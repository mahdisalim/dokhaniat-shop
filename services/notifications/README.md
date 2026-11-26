# notifications service

Internal-only outbox for email and SMS (no public gateway route). Other services enqueue events
over `/internal/*` with `X-Internal-Token`; a worker delivers them with retries.

Templates are Persian RTL and brand-neutral: `{shop_name}` comes from `SHOP_NAME_FA`
(compose passes `BRAND_NAME_FA`), `{site_url}` from `PUBLIC_BASE_URL`. Admin overrides live in the
`templates` table. More: [docs/notifications.md](../../docs/notifications.md).

Config: `DATABASE_URL`, `INTERNAL_API_TOKEN`, `AUTH_SERVICE_URL`, `PUBLIC_BASE_URL`,
`ADMIN_BASE_URL`, `SHOP_NAME_FA`, SMTP / SMS provider settings. Tests: `pytest -q`.
