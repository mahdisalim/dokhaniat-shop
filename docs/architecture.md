# Marketplace architecture (dokhaniat)

> Source of truth for the multi-vendor marketplace. Every phase must move toward the end state
> described here. The code is **vertical-agnostic** (`marketplace / vendor / offer`); "dokhaniat"
> (tobacco) is only a configuration + theme + content pack.

## 1. Vision

A Digikala-style **multi-vendor marketplace**:

* **Model B — reference product + per-vendor offers.** One `Product` row is the shared reference
  page (title, photos, spec sheet, reviews). Every vendor that sells it has its own `Offer`
  (price, stock, sale mode, fulfillment modes). The storefront shows a "buy box" (best offer) and
  the list of other sellers.
* **Roles:** `super_admin` (platform operator), `vendor` (seller), `content_creator` (approved
  product content, Phase 4), `customer`.
* **Platform warehouse = Vendor #1** (`kind=platform`). It is a vendor like any other: it sees and
  fulfils its own sub-orders.
* **Orders are split per vendor:** the customer pays once for an `Order`; each vendor gets a
  `VendorOrder` (sub-order) and only ever sees its own. The super admin sees everything (oversight,
  commission, settlement).
* **Vendors choose how they deliver** (unlike Digikala): platform shipping, own shipping, in-person
  pickup only, and/or wholesale. Responsibility transfer and the returns path depend on the mode
  (section 6).
* **True microservices**, deployable on ~10 hosts that may not share a network (section 4).
* **White-label:** a new vertical = config + seed/content pack + theme (section 9).

## 2. Phased roadmap

| Phase | Scope | Status |
|---|---|---|
| **0** | Architecture doc; roles (`super_admin/vendor/content_creator/customer`); `vendors` + `offers` (Model B), Vendor #1 + migration of existing products; `vendor_orders` sub-order schema + split at checkout; Tobacco Lounge theme; white-label config (brand, domains, names, theme, vertical packs); multi-host-ready config | **this PR** |
| 1 | MVP marketplace: vendor signup + super-admin approval, vendor panel (own offers, own sub-orders, status/tracking), buy box + "other sellers" on product page, cart lines bound to `offer_id`, per-vendor stock/reservations on offers, per-sub-order lifecycle, per-vendor shipping fee, fulfillment mode chosen per sub-order, simple commission rate | next |
| 2 | Price ladders (quantity tiers / wholesale price lists), shipping zones per vendor, pickup locations | |
| 3 | Real payment gateway, settlement & commission ledger, payouts, legal/compliance layer for the vertical (age gate, licences, restricted-sale rules) | |
| 4 | Vendor storefront pages, content-creator role & approved content under products, AI review analysis (infrastructure first, provider later) | |

## 3. Service map

| Service | Owns (its own DB) | Marketplace responsibilities |
|---|---|---|
| `auth` | users, roles, OTP, sessions | issues JWT with `role` claim (`super_admin/vendor/content_creator/customer`) |
| `catalog` | categories, reference products, **vendors, offers**, inventory ledger, content | buy box (`default_offer`), vendor CRUD, public offers, `/vendor/me` |
| `orders` | carts, orders, **vendor_orders**, quotes, tickets | split orders per vendor; Phase 1 vendor sub-order panel |
| `payments` | payments, gateways | one payment per parent order; settlement later (Phase 3) |
| `notifications` | outbox, templates | sends with `{shop_name}` from config |
| `frontend` | — | storefront (Next.js), theme via `data-brand-theme` |
| `admin-frontend` | — | super-admin panel; vendor panel joins in Phase 1 |
| `gateway` | — | nginx: public routing, rate limits, security headers (templated) |

Services never share a database or import each other's code. Cross-service references are plain
ids (`vendor_id`, `offer_id`, `user_id`) with no foreign keys across services.

## 4. Microservice & multi-host rules (non-negotiable)

1. **Every address is config.** Service URLs (`AUTH_SERVICE_URL`, `CATALOG_SERVICE_URL`,
   `ORDERS_SERVICE_URL`, `PAYMENTS_SERVICE_URL`, `NOTIFICATIONS_SERVICE_URL`), database URLs (one
   per service), `REDIS_URL`, gateway upstreams (`UPSTREAM_*`) and the gateway DNS resolver
   (`GATEWAY_RESOLVER`). Defaults use Compose service names only as a convenience.
2. **No shared network assumed.** Each service must work when every other service is on a
   different host / network, reached over HTTP(S) via its configured URL. `localhost` is never a
   hard dependency.
3. **One database per service**, reachable only by that service. Single-host installs may put
   them in one Postgres instance; that is an optimisation, not a contract.
4. **Contracts are HTTP + JWT.** Shared secret for JWT verification (`JWT_SECRET`) and the
   service-to-service token (`INTERNAL_API_TOKEN`, header `X-Internal-Token`, `/internal/*`
   routes, never exposed by the gateway).
5. **Tiny duplicated modules over shared libraries** (e.g. `app/roles.py` in each service): no
   service depends on another's package at build or run time.
6. **Stateless APIs**, horizontally scalable; state lives in each service's DB / Redis / media volume.
7. **Compose is optional.** `docker-compose.yml` is the single-host bundle (local / VM). On
   multi-host, each service image runs on its own with its own env.

## 5. Data model (Phase 0)

### catalog

```
vendors(id, slug UNIQUE, name_fa, kind[platform|third_party], status[pending|active|suspended],
        owner_user_id -> auth.users.id (no FK), fulfillment_modes_json, returns_policy_fa,
        contact_json, commission_percent, created_at)
offers(id, product_id -> products.id, vendor_id -> vendors.id, price_toman, stock, reserved,
       mirrors_product, sale_mode[retail|wholesale|both], min_order_qty,
       fulfillment_modes_json, is_active, created_at, updated_at,
       UNIQUE(product_id, vendor_id))
```

* Migration `015_marketplace_vendors_offers` creates both tables, inserts **Vendor #1**
  (`PLATFORM_VENDOR_ID/SLUG/NAME_FA`, `kind=platform`, `status=active`) and one offer per existing
  product.
* Phase 0 platform offers have `mirrors_product=true`: their effective price/stock are read from
  the product row, so the existing inventory ledger keeps working unchanged. New products get a
  platform offer automatically. **Phase 1** moves stock/reservations onto offers for all vendors.
* Buy box (Phase 0): in-stock first, then cheapest, then platform first.

### orders

```
vendor_orders(id, order_id -> orders.id, vendor_id, status, fulfillment_mode, subtotal_toman,
              shipping_toman, commission_toman, tracking_code, responsibility_transferred_at,
              created_at, updated_at, UNIQUE(order_id, vendor_id))
order_items  + vendor_id, offer_id, vendor_order_id -> vendor_orders.id
```

* Migration `012_vendor_orders` backfills every existing order with one platform sub-order.
* Checkout and quote conversion call `split_order()`; the catalog's internal product payload now
  carries `vendor_id` / `offer_id` of the buy-box offer.

### auth

* Migration `005_marketplace_roles`: `admin` → `super_admin`. `admin` stays accepted in JWTs as a
  legacy alias so no session is revoked.

### APIs added

| Method & path | Who | Purpose |
|---|---|---|
| `GET /api/catalog/vendors`, `/vendors/{slug}` | public | active vendors |
| `GET /api/catalog/products/{id}/offers` | public | offers for a product (no exact stock) |
| `GET /api/catalog/vendor/me` | vendor | own vendor + offers |
| `GET/POST /api/catalog/admin/vendors`, `PATCH /admin/vendors/{id}` | super_admin | vendor management / approval |
| `GET /api/catalog/admin/products/{id}/offers` | super_admin | all offers incl. stock |
| `GET /internal/products/{id}/offers` | services | resolve offers |
| `OrderOut.vendor_orders[]`, `items[].vendor_id` | customer/admin | sub-orders on every order |

## 6. Fulfillment & returns matrix

| Mode | Who ships | Responsibility transfers | Tracking | Returns path | Platform role |
|---|---|---|---|---|---|
| `platform_shipping` | platform logistics (vendor hands over to platform) | to platform at handover from vendor; to customer on delivery | platform tracking code on the sub-order | through platform support; platform return policy; platform collects & routes to vendor | responsible until delivery; arbitrates returns |
| `vendor_shipping` | vendor (own courier/post) | to customer on delivery by the vendor | vendor enters tracking code | directly with the vendor under the vendor's published policy; platform ticket as escalation | intermediary; steps in on formal complaint |
| `in_person_pickup` | none (customer collects) | at handover at the vendor's location | status "ready for pickup" → "picked up" | at the vendor's location under the vendor's policy | not responsible for transport; records the handover |
| `wholesale` | per agreement (vendor or platform) | at bulk handover per the contract | per contract | per contract between buyer and vendor | records and mediates only |

`app/vendor_split.py: RESPONSIBILITY_TRANSFER` encodes the transfer point per mode; Phase 1 sets
`responsibility_transferred_at` when a sub-order reaches it and drives returns from this table.

## 7. Theme: Tobacco Lounge (default)

| Token | Light | Dark |
|---|---|---|
| background `--bg` | `#F5F0E6` | `#1A120C` |
| surface `--bg-elevated` | `#FFFBF3` | `#2C1E14` |
| text `--text` | `#2C1810` | `#F5F0E6` |
| brand `--primary` | `#3D2817` | `#C59949` |
| muted `--text-muted` | `#5C4A3A` | `#C9B79C` |
| gold CTA `--cta` | `#C59949` | `#C59949` |
| CTA text `--cta-text` | `#1A120C` | `#1A120C` |
| border `--color-border` | `#E4D8C4` | `#4A3424` |

Rules: gold ≈10% (CTAs, prices); body text is dark brown on cream, never gold on cream
(Persian/RTL contrast); product photos sit on cream or charcoal. Implemented in
`*/src/styles/themes/tobacco-lounge.css`, selected by `<html data-brand-theme>` from
`NEXT_PUBLIC_BRAND_THEME` (`BRAND_THEME` in `.env`).

## 8. Configuration reference (white-label + multi-host)

See `.env.example`. Groups: branding (`BRAND_*`, `PLATFORM_VENDOR_*`), runtime object names
(`COMPOSE_PROJECT_NAME`, `IMAGE_PREFIX`, `CONTAINER_PREFIX`, `PGDATA_VOLUME`, `MEDIA_VOLUME`,
`INTERNAL_NETWORK`, `PROXY_NETWORK`), domains (`SHOP_DOMAIN`, `ADMIN_DOMAIN`, `PUBLIC_BASE_URL`,
`ADMIN_BASE_URL`), per-service DB URLs, service URLs, gateway upstreams, secrets (no defaults).
Content packs: `SITE_CONTENT_PATH` (identity + category tree) and `PRODUCT_SCHEMA_PATH`
(vertical attribute schema: product types + typed fields — vertical attributes are data, never
core columns).

## 9. Re-branding / new vertical in 6 steps

1. **Copy `.env.example` → `.env`** and set `BRAND_NAME`, `BRAND_NAME_FA`, `BRAND_TAGLINE_FA`,
   `BRAND_KEY`, `PLATFORM_VENDOR_NAME_FA`, domains and URLs.
2. **Name runtime objects**: `COMPOSE_PROJECT_NAME`, `IMAGE_PREFIX`, `CONTAINER_PREFIX`,
   `PGDATA_VOLUME`, `MEDIA_VOLUME`, `INTERNAL_NETWORK` (keep old volume names to keep data).
3. **Theme**: copy `styles/themes/tobacco-lounge.css` to `<id>.css` in both frontends, change the
   tokens and the `data-brand-theme` id, import it in `styles/globals.css`, set `BRAND_THEME=<id>`.
4. **Content pack**: create `content/verticals/<vertical>/site.yaml` (site identity, all storefront
   copy, footer, pages, category tree) and point `SITE_CONTENT_PATH` at it; optional blog seed via
   `ARTICLES_PATH`; pick public request forms with `CONSULT_TYPES` and features with `FEATURE_*`.
5. **Attribute schema**: create `services/catalog/content/verticals/<vertical>/product-schema.yaml`
   (product types + typed fields) and point `PRODUCT_SCHEMA_PATH` at it.
6. **Logo & images**: replace `public/images/logo.png` (or set `NEXT_PUBLIC_BRAND_LOGO`), rebuild
   the frontends (`NEXT_PUBLIC_*` values are baked at build time) and redeploy.

No Python/TypeScript change is needed for a new vertical.

## 10. Phase 0 checklist

- [x] `docs/architecture.md` (this file)
- [x] Roles `super_admin | vendor | content_creator | customer` across auth, catalog, orders, payments, admin UI
- [x] `vendors` + `offers` (Model B), Vendor #1 = platform warehouse, existing products migrated
- [x] Auto platform offer for new products; buy-box resolution; vendor/admin/public/internal APIs
- [x] `vendor_orders` + `order_items.vendor_id/offer_id/vendor_order_id`; split at checkout & quote conversion; backfill
- [x] Tobacco Lounge default theme (light + dark)
- [x] White-label config: brand, domains, names, theme, content & schema packs; no brand strings in code
- [x] Gateway templated (domains, upstream URLs, resolver); compose names from `.env`
- [x] Tests: roles, vendors/offers, sub-order split
- [x] `.env.example` updated; no secrets committed

## 10b. Phase 0.5 — the storefront becomes a real tobacco marketplace

**Content pack (all copy is data).** `content/verticals/tobacco/site.yaml` (`SITE_CONTENT_PATH`) holds
every storefront string: hero, homepage blocks (category showcase, brands, new/bestseller rails,
why-us, vendor CTA, guides teaser, 18+ notice, trust/Enamad badges), header nav, footer columns,
newsletter (UI only), social/contact, static pages (`/about`, `/pages/<slug>`), the vendor page
(`/become-vendor`), support page, FAQ groups, SEO, and the **category tree** (5 categories, 34
subcategories). The blog seed lives in `services/catalog/content/verticals/tobacco/articles.yaml`
(`ARTICLES_PATH`). `FORCE_CONTENT_SEED=1` on a catalog migrate re-applies the pack.

**Filters per category.** `product-schema.yaml` binds each product type to a category
(`category: <slug>`). `/catalog/products/facets?category_slug=…` returns the common fields
(brand first, origin country) plus the fields of that category's types — **even with zero
products** (enum/bool options with count 0, number fields as min–max ranges, `spec.<key>=min..max`).

**Feature flags (build time, `.env` → `NEXT_PUBLIC_FEATURE_*`).**

| Flag | Default | Hides when false |
|---|---|---|
| `FEATURE_SMART_PLANNER` | `false` | package builder (`/builder`, `/demo`, `/downloads`), «خانهٔ هوشمند من» links, builder embeds on subcategory pages, legacy home, admin «قوانین سازنده» |
| `FEATURE_PROJECTS` | `false` | `/projects`, `/solutions`, project blocks, admin «پروژه‌ها» |
| `FEATURE_CONSULT` | `true` | `/consult` (also used for vendor leads, wholesale and product inquiries) |
| `FEATURE_CONSULT_FAB` | `false` | floating consult button |

Disabled routes redirect to `/shop` (`frontend/src/middleware.ts`). Orders reads `CONSULT_TYPES`
(comma list) to choose which request forms are public; dokhaniat uses
`product_inquiry,wholesale,vendor_lead,general`.

**Smart-home code kept for reuse.** Nothing was deleted: `components/home/LegacyHome.tsx`, the
builder (`app/builder`, `components/builder`, catalog `plan.py` / `builder_rules`), projects and
the smart-mirror widget all compile and come back by flipping the flags. Ideas for this vertical:
- *Humidor / storage planner* — reuse the builder rules engine: room size + cigar count → humidor
  size, humidifier and hygrometer bundle.
- *Hookah setup quiz* — the builder's step UI picks bowl, hose, charcoal and tobacco by taste.
- *Starter-kit bundles* — the package/quote flow turns a picked pod + liquid + coils into one
  pre-invoice (wholesale buyers).
- *Projects* → showcase of lounges/cafés supplied by vendors (B2B references).

**Images.** `frontend/public/images/verticals/tobacco/` — AI-generated WebP placeholders (no
logos/faces/text, < 120 KB each), `logo-mark.svg` (gold on brown, `BRAND_LOGO`), `pattern.svg`
(footer/hero texture). Paths are referenced from the content pack, so a new vertical brings its
own folder. All hard-coded blues were recoloured to the theme hue.

## 11. Phase 1 — next

1. Vendor signup + approval flow (super admin approves `pending` vendors; user role → `vendor`).
2. Vendor panel (admin-frontend area or separate app): own offers CRUD, own sub-orders only,
   status transitions, tracking code, pickup handover.
3. Offer-level inventory: move stock/reservations from products onto offers (`mirrors_product`
   → false for the platform vendor), ledger keyed by offer.
4. Cart/checkout bound to `offer_id`; product page buy box + "other sellers" list.
5. Per-sub-order lifecycle + fulfillment mode chosen at checkout from the offer's modes;
   per-vendor shipping fee; parent order status derived from sub-orders.
6. Responsibility transfer & returns driven by section 6; notifications per vendor.
7. Orders → catalog lookup of the vendor owned by the caller (`/internal/vendors/by-owner/{uid}`)
   for vendor-scoped order APIs.
8. Activate the tobacco content pack on a fresh catalogue after review.
