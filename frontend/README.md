# frontend (storefront)

Next.js 14 storefront with Persian RTL pages and server-side catalog reads. Brand configuration is baked into the build through `NEXT_PUBLIC_BRAND_*` variables in `src/lib/brand.ts`; `src/styles/themes/tobacco-lounge.css` is the Tobacco Lounge theme.

## Compose, dependencies, and port

The Compose service is `frontend` in the default stack. It listens on container port `3000`; the `gateway` maps it for `SHOP_DOMAIN`. It depends on `auth`, `catalog`, `orders`, and `payments`; optional features can use `club`, `wallet`, or vendor routes when their profiles are enabled.

## Configuration and migrations

`docker-compose.yml` maps `NEXT_PUBLIC_API_BASE`, brand fields, shop URL, and feature gates from `.env.example`. `FEATURE_WHOLESALE`, `FEATURE_WALLET`, `FEATURE_CLUB`, `FEATURE_SMART_PLANNER`, `FEATURE_PROJECTS`, and `FEATURE_CONSULT_FAB` default off; `FEATURE_CONSULT` defaults on. `CATALOG_INTERNAL_URL` is used for server-side catalog fetches. The frontend has no database or migrations; backend services own schema changes.

Checkout selects a saved address. If none exists, the customer is sent to account addresses and
returned to the same checkout (including a quote identifier) after saving. New and edited addresses
require a 10-digit postal code; older addresses without one remain editable but cannot be used to
place an order until corrected.

## Run and verify

```bash
npm ci
npm run dev
npx tsc --noEmit
npm run build
```

## Deployment and important paths

Build the `frontend` Compose service with the feature flags set before the build. Run `scripts/predeploy-check.sh` before deployment and back up databases before migrations; see [ops/README.md](../ops/README.md). Main pages are under `src/app/`; reusable shop, home, and section components are under `src/components/`.
