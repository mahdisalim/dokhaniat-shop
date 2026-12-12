# creator-panel

Next.js 14 web panel for approved content creators and affiliate partners. It provides profile, article, video, notification, affiliate, and (when enabled) Wallet pages.

## Compose, dependencies, and port

The Compose service is `creator-panel` under profile `creators`. It listens on container port `3000` and is routed by the main `gateway` on `CREATOR_DOMAIN`. It uses the `creator` API; the API, worker, database, and migration service are started through the same profile.

## Configuration and migrations

Compose maps the `NEXT_PUBLIC_BRAND_*` values and `NEXT_PUBLIC_FEATURE_WALLET`, `NEXT_PUBLIC_FEATURE_WALLET_CREATOR`, and `NEXT_PUBLIC_FEATURE_WALLET_OFFERS` from the root `.env.example`; all Wallet switches default off. The panel has no database or migrations. The creator service owns schema and media data.

## Run and verify

```bash
npm ci
npm run dev
npx tsc --noEmit
npm run build
```

## Deployment and routes

Set `COMPOSE_PROFILES=creators` to include this panel, then use the root Compose deployment and run `scripts/predeploy-check.sh`. Back up creator Postgres and media before migrations; see [ops/README.md](../ops/README.md). Routes are in `src/app/`, including `/articles`, `/videos`, `/affiliate`, `/profile`, `/notifications`, `/terms`, and `/wallet`.
