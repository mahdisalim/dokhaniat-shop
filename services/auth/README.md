# auth service

Users, roles, OTP (email/SMS via the notifications service), sessions and JWT issuing for the
marketplace. Own database (`AUTH_DATABASE_URL`) + Redis (`REDIS_URL`) for rate limits and the
refresh-token deny list.

**Roles** (`app/roles.py`, identical copy in every service): `super_admin`, `vendor`,
`content_creator`, `customer`. `admin` is accepted as a legacy alias of `super_admin`
(migration `005_marketplace_roles` renames stored values). The `role` claim in the access token is
the only contract other services rely on.

Key routes: `/register`, `/login`, `/refresh`, `/logout`, `/me`, `/admin/users` (super admin:
list, export, change role / active), `/internal/*` (service-to-service, `X-Internal-Token`).

Config: `DATABASE_URL`, `REDIS_URL`, `JWT_*`, `OTP_PEPPER`, `INTERNAL_API_TOKEN`,
`NOTIFICATIONS_SERVICE_URL`, `ADMIN_EMAIL` (first super admin), `BRAND_NAME_FA`, `CORS_ORIGINS`
or `PUBLIC_BASE_URL`/`ADMIN_BASE_URL`.

Run: `./entrypoint.sh migrate` (alembic + seed super admin) then `./entrypoint.sh serve`.
Tests: `pip install -r requirements-dev.txt && pytest -q`.

## Compose, feature gates, and operations

Compose service `auth` listens on the internal container port `8000`; it is not published directly to the host. `auth-migrate` runs Alembic and the initial admin seed before the API starts. The service uses its own logical database (`AUTH_DATABASE_URL`) in the shared core Postgres service and Redis for rate limits and refresh-token deny-list state.

`FEATURE_CREATORS` is off by default. `OTP_DEV_ECHO` is also off by default; enable it only for QA with explicit test identifiers in `OTP_DEV_ECHO_ALLOWLIST`, and keep it off for real users and production. Full environment names and Compose defaults are in the root `.env.example` and `docker-compose.yml`. Back up the database before applying migrations; see [ops/README.md](../../ops/README.md). The login and OTP endpoints are documented here for service callers, but changes to those flows belong in this service only when explicitly scoped.
