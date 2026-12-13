# admin-frontend (super-admin panel)

Next.js 16 panel for platform operators (`super_admin`; legacy `admin` tokens are accepted). It uses Node.js 24 and React 19, and manages marketplace users, catalog, orders, notifications, vendors, creators, Wallet, and other enabled modules. Brand and theme settings are read by `src/lib/brand.ts` and `src/styles/themes/`.

## Compose, dependencies, and port

The Compose service is `admin-frontend` in the default stack. It listens on container port `3000`; `gateway` serves it for `ADMIN_DOMAIN`. It depends on `auth`, `catalog`, `orders`, and `payments`. Optional panels and API sections depend on the `creators`, `club`, and `wallet` profiles and their feature switches.

## Configuration and migrations

Build-time `NEXT_PUBLIC_*` values are mapped from the root `.env.example` in `docker-compose.yml`: API base, brand name/tagline/theme/key/logo, shop URL, and the `FEATURE_*` gates. `FEATURE_CREATORS`, `FEATURE_WALLET*`, `FEATURE_CLUB`, `FEATURE_WHOLESALE`, `FEATURE_SMART_PLANNER`, and `FEATURE_PROJECTS` default off in Compose; `FEATURE_CONSULT` defaults on and `FEATURE_CONSULT_FAB` off. This frontend has no database or migrations; data changes are owned by the backend services' `*-migrate` containers.

## Run and verify

```bash
npm ci
npm run dev
npm run typecheck
npm run build
```

## Deployment and key areas

Use the root `docker compose` stack and run `scripts/predeploy-check.sh` before deployment. Back up databases before schema changes; see [ops/README.md](../ops/README.md). Notification settings and their staff-recipient list are at `src/app/notifications/page.tsx`; API calls are under `/orders/admin/notify/*` through the gateway. Other admin routes live under `src/app/`.
