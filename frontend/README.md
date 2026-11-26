# frontend (storefront)

Next.js 14 storefront, Persian RTL. Branding is config, baked at build time from
`NEXT_PUBLIC_BRAND_NAME`, `NEXT_PUBLIC_BRAND_TAGLINE`, `NEXT_PUBLIC_BRAND_THEME`,
`NEXT_PUBLIC_BRAND_KEY`, `NEXT_PUBLIC_SHOP_URL`, `NEXT_PUBLIC_BRAND_LOGO` (see `src/lib/brand.ts`;
compose maps them from `BRAND_*` in `.env`). Theme: `src/styles/themes/tobacco-lounge.css`
(default), applied via `<html data-brand-theme>`.

Dev: `npm ci && npm run dev`. Check: `npx tsc --noEmit && npm run build`.
Server-side catalog fetches use `CATALOG_INTERNAL_URL` (config, any host).
