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
