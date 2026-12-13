# vendor panel

Next.js 14 app for sellers. It provides onboarding, profile and document management, offer editing, product requests, and a sub-order inbox. Login and signup routes are served through the core auth API; this panel does not own authentication rules.

## Compose, dependencies, and port

The service is `vendor-panel` in `compose.vendor.yml`, not in the default `docker-compose.yml` stack. It listens on container port `3000`; `vendor-gateway` serves it at `VENDOR_DOMAIN` and maps `/api/vendor` to `vendor` and `/api/auth` to core auth. The separate gateway binds to `VENDOR_GATEWAY_BIND` (default `127.0.0.1:8094`).

## Configuration and migrations

Build-time variables are mapped in `compose.vendor.yml`: `NEXT_PUBLIC_API_BASE`, `NEXT_PUBLIC_BRAND_NAME`, `NEXT_PUBLIC_BRAND_THEME`, `NEXT_PUBLIC_BRAND_KEY`, `NEXT_PUBLIC_SHOP_URL`, and `NEXT_PUBLIC_FEATURE_WALLET*`. Feature switches default off. The panel has no database or migrations; `services/vendor` owns its data and migrations. See `.env.vendor.example` for the vendor stack and `.env.example` for core services.

## Run and verify

```bash
npm ci
npm run dev
npx tsc --noEmit -p .
npx next build
```

## Deployment and main routes

Start the separate stack with `docker compose -f compose.vendor.yml --env-file .env.vendor up -d --build`; back up the vendor database and private media volume before schema changes. The main panel routes include `/signup`, `/apply`, `/offers`, `/requests`, `/orders`, and `/profile`. See [services/vendor/README.md](../services/vendor/README.md) and [ops/README.md](../ops/README.md).
