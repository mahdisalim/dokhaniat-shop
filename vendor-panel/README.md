# vendor panel (Phase 1)

Next.js 14 app for sellers, served on its own host (`VENDOR_DOMAIN`) by the vendor gateway:
`/` → this app, `/api/vendor` → vendor service, `/api/auth` → core auth (login / signup only).

Pages: `/signup` (core account + email code) → `/apply` (shop profile, sales mode, delivery modes,
pickup address) → admin approval → `/` dashboard, `/offers` (search a reference product, own price /
stock / delivery modes, active toggle), `/requests` (new reference product), `/orders` +
`/orders/[id]` (inbox, lifecycle actions, tracking code), `/profile` (profile + documents).

White-label: `NEXT_PUBLIC_BRAND_NAME`, `NEXT_PUBLIC_BRAND_THEME` (Tobacco Lounge by default),
`NEXT_PUBLIC_BRAND_KEY`, `NEXT_PUBLIC_SHOP_URL`. Checks: `npx tsc --noEmit -p .` and `npx next build`.
