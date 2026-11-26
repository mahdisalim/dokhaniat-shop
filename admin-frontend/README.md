# admin-frontend (super-admin panel)

Next.js 14 panel for the platform operator (`super_admin`; legacy `admin` tokens accepted).
Users page manages all marketplace roles (`super_admin`, `vendor`, `content_creator`,
`customer`). The vendor panel joins in Phase 1. Branding/theme: same `NEXT_PUBLIC_BRAND_*`
variables as the storefront (`src/lib/brand.ts`, `src/styles/themes/`).

Dev: `npm ci && npm run dev`. Check: `npx tsc --noEmit && npm run build`.
