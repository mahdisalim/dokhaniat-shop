# Marketplace architecture (dokhaniat)

> This document contains the architectural vision and historical phase plans. It does not assert
> that every planned phase is implemented or deployed. For an inventory based on the current code,
> see [operations-current.md](operations-current.md) and verify behavior against the relevant service.
> The marketplace is designed to be vertical-agnostic; "dokhaniat" is one configuration and theme.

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
* **Vendors choose how they deliver** (unlike Digikala): exactly three fulfillment modes —
  platform shipping, own (vendor) shipping, in-person pickup. Responsibility transfer and the
  returns path depend on the mode (section 6).
* **Wholesale is a business model, not a delivery mode:** a vendor sells retail, wholesale or both;
  wholesale offers carry a minimum order quantity and quantity price tiers, optionally visible only
  to B2B customers (section 6b). Any wholesale order is still delivered by one of the delivery modes
  (three today; four from Phase 2, §13.3).
* **True microservices**, deployable on ~10 hosts that may not share a network (section 4).
* **White-label:** a new vertical = config + seed/content pack + theme (section 9).

## 2. Phased roadmap

| Phase | Scope | Status |
|---|---|---|
| **0** | Architecture doc; roles (`super_admin/vendor/content_creator/customer`); `vendors` + `offers` (Model B), Vendor #1 + migration of existing products; `vendor_orders` sub-order schema + split at checkout; Tobacco Lounge theme; white-label config (brand, domains, names, theme, vertical packs); multi-host-ready config | done |
| 1 | MVP marketplace: vendor signup + super-admin approval, vendor panel (own offers, own sub-orders, status/tracking), buy box + "other sellers" on product page, cart lines bound to `offer_id`, per-vendor stock/reservations on offers, per-sub-order lifecycle, per-vendor shipping fee, fulfillment mode chosen per sub-order, simple commission rate | done (PR #4) |
| 2 | Vendor onboarding/KYC upgrade, delivery & returns & disputes, shipping zones/SLA, wholesale pricing (§6b) — plan in §13 | plan (awaiting go) |
| 3 | Real payment gateway, settlement & commission ledger, payouts, legal/compliance layer for the vertical (age gate, licences, restricted-sale rules) | |
| 4 | Vendor storefront pages, content-creator role & approved content under products, multi-type author panel (author roles, self-service author profiles / avatars, `/authors/<slug>` pages; builds on §11.8), AI review analysis (infrastructure first, provider later) | |

## 3. Service map

| Service | Owns (its own DB) | Marketplace responsibilities |
|---|---|---|
| `auth` | users, roles, OTP, sessions | issues JWT with `role` claim (`super_admin/vendor/content_creator/customer`) |
| `catalog` | categories, reference products, **vendors, offers**, inventory ledger, content | buy box (`default_offer`), vendor CRUD, public offers, `/vendor/me` |
| `orders` | carts, orders, **vendor_orders**, quotes, tickets | split orders per vendor; Phase 1 vendor sub-order panel |
| `payments` | payments, gateways | one payment per parent order; settlement later (Phase 3) |
| `notifications` | outbox, templates | sends with `{shop_name}` from config |
| `frontend` | — | storefront (Next.js), theme via `data-brand-theme` |
| `admin-frontend` | — | super-admin panel (vendor approval, vendor offers / sub-orders) |
| `vendor` *(vendor ecosystem)* | vendor profiles, applications, product requests, sub-order inbox projection | onboarding source of truth; Phase 1 (§11) |
| `vendor-panel` *(vendor ecosystem)* | — | seller UI at `VENDOR_DOMAIN` |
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
       mirrors_product, sale_mode[retail|wholesale|both] (sales channel, not delivery), min_order_qty,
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

> Phase 0/1 (implemented). Phase 2 replaces these three modes with four (`vendor_direct`,
> `in_person_pickup`, `platform_warehouse`, `platform_fulfilment`) — see §13.3.

| Mode | Who ships | Responsibility transfers | Tracking | Returns path | Platform role |
|---|---|---|---|---|---|
| `platform_shipping` | platform logistics (vendor hands over to platform) | to platform at handover from vendor; to customer on delivery | platform tracking code on the sub-order | through platform support; platform return policy; platform collects & routes to vendor | responsible until delivery; arbitrates returns |
| `vendor_shipping` | vendor (own courier/post) | to customer on delivery by the vendor | vendor enters tracking code | directly with the vendor under the vendor's published policy; platform ticket as escalation | intermediary; steps in on formal complaint |
| `in_person_pickup` | none (customer collects) | at handover at the vendor's location | status "ready for pickup" → "picked up" | at the vendor's location under the vendor's policy | not responsible for transport; records the handover |

`app/vendor_split.py: RESPONSIBILITY_TRANSFER` encodes the transfer point per mode; Phase 1 sets
`responsibility_transferred_at` when a sub-order reaches it and drives returns from this table.
`FULFILLMENT_MODES` (catalog `marketplace.py`, orders `vendor_split.py`) contains only these three
values; the admin API rejects anything else (e.g. `wholesale`) with 422.

## 6b. Pricing & wholesale (sales channel, not fulfillment)

Wholesale changes **who may buy and at what price**, never **how goods move**. A bulk order for a
café is shipped by the platform, shipped by the vendor or picked up in person, like any other order.

The vendor decides, **per vendor (default) and per offer (override)**:

1. **Sales mode** — `retail_only` (single units, any quantity), `wholesale_only`, or `both`.
2. **Quantity price tiers** — the vendor's own ladder, e.g. 1–9 units: P1, 10–49: P2, 50+: P3.
3. **Pack unit** — what one "unit" of a wholesale line is: `pack` (بسته), `carton` (کارتن / باکس),
   `box`, with `units_per_pack` (e.g. 10 packs per carton).
4. **MOQ** — minimum order quantity for the wholesale side, counted in pack units.
5. **Flavor / variant mix policy** (wholesale) —
   `mix_free` (buyer mixes flavors freely within the carton / order),
   `fixed_per_unit` (each carton is a single flavor), or
   `mix_with_min` (mixing allowed, but at least `min_per_variant` units of each chosen flavor).

| Concept | Schema plan | Status |
|---|---|---|
| Vendor default sales mode | `vendors.sales_mode` = `retail_only` \| `wholesale_only` \| `both` (+ defaults for pack unit, MOQ, mix policy) | Phase 1 (signup asks for it; today the «همکاری با ما» lead captures `sales_channel` and `business_kind`) |
| Offer sales mode | `offers.sale_mode` — Phase 0 column holds `retail` \| `wholesale` \| `both`; Phase 1 migration renames values to `retail_only` / `wholesale_only` / `both` | column exists; enforced Phase 1 |
| MOQ | `offers.min_order_qty` (in pack units) | column exists (Phase 0); cart validation Phase 1 |
| Pack unit | `offers.pack_unit` = `piece` \| `pack` \| `carton` \| `box`, `offers.units_per_pack` | Phase 1 |
| Quantity price tiers | `offer_price_tiers(offer_id, min_qty, price_toman, channel)`; unit price = tier with the largest `min_qty` ≤ quantity, else `offers.price_toman` | Phase 2 |
| Variant / flavor mix policy | `offers.mix_policy` = `mix_free` \| `fixed_per_unit` \| `mix_with_min`, `offers.min_per_variant`; variants = child products or a `variant` spec (e.g. `flavor`) grouped under one offer | Phase 2 |
| Wholesale-only offers | `sale_mode=wholesale_only` hidden from retail buyers / buy box, shown to B2B customers | Phase 2 |
| Customer type (B2C / B2B) | per-vendor wholesale-buyer approval in the vendor service (§13.4, owner decision t1185u); not in auth | Phase 2 |
| Wholesale price lists / quotes | existing quote (پیش‌فاکتور) flow per vendor sub-order | Phase 2 |

Cart rules (Phase 1/2): a wholesale line is valid only if quantity ≥ MOQ, quantity is a whole number
of pack units, the buyer may buy that channel, and the flavor split satisfies the mix policy.

Buy-box rule (Phase 1/2): compare offers at the buyer's quantity and customer type (tier price,
MOQ satisfied, channel allowed). Until tiers exist, «خرید عمده» on the storefront is a request
form (`/consult?type=wholesale`) that reaches the vendors as a lead.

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

Theme gotcha: the theme's light block (`html[data-brand-theme=…]`) out-ranks the generic
`[data-theme=dark]` tokens, so every token the light block sets (surface, accent, ink, muted…) must be
set again in the theme's dark block, or dark mode shows cream patches with pale text.

**Mobile rules (Phase 1 mobile QA).** Checked at 320/360/390/412/768 in light and dark:
- No page-level horizontal overflow; wide data tables scroll inside their card.
- Tap targets ≥ 44px on screens < 900px; inputs use 16px text (no iOS zoom) and the right keyboard
  (`type=tel|email|search`, `inputMode=numeric`, `autoComplete=one-time-code`).
- Overlays (mobile menu, search) render through `components/ui/Portal` into `<body>`: the sticky
  header uses `backdrop-filter`, which makes it the containing block for `position: fixed` children.
- The mobile header keeps the logo fixed and puts the actions in a swipeable row (hidden scrollbar,
  scroll-snap, brown/gold edge fade, most-used first). The bottom nav and page padding include
  `env(safe-area-inset-bottom)`.
- Smoke/QA data never stays public: the VM smoke script (kept with the deploy scripts, not in the repo, because it carries host names) deactivates its test product/offer and suspends its
  test vendor when it finishes (`--keep` to inspect, `--cleanup-only` to re-run the cleanup).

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

## 11. Phase 1 — vendor ecosystem (separate deploy unit)

Vendor features are a **second ecosystem that runs beside the core**. It has its own services, its
own database, its own frontend and host name, and its own Compose project. It can run on another
host and network. It talks to the core **only** through HTTP APIs (config URLs + `X-Internal-Token`)
and **events** (an outbox in `orders` that delivers webhooks). Nothing reads another service's database.

```
            core (project: dokhaniat)                      vendor ecosystem (project: dokhaniat-vendor)
 ┌──────────────────────────────────────────┐        ┌──────────────────────────────────────────────┐
 │ gateway (shop / admin hosts)              │        │ vendor-gateway (VENDOR_DOMAIN, e.g. seller.*) │
 │  /api/vendor/* (admin host) ──────────────┼──HTTP─▶│  /           → vendor-panel (Next.js)         │
 │ auth  catalog  orders  payments  notif.  │        │  /api/vendor → vendor (FastAPI)               │
 │   ▲      ▲  ▲     │ outbox ──webhook──────┼──────▶ │  /api/auth   → core auth (CORE_AUTH_URL)      │
 │   │      │  └─────┼─────── HTTP ◀─────────┼─────── │ vendor ──▶ catalog / orders / auth / notif.   │
 │   └──────┴────────┴──── HTTP ◀────────────┼─────── │ vendor-postgres (own DB: vendor)              │
 └──────────────────────────────────────────┘        └──────────────────────────────────────────────┘
```

### 11.1 Service boundaries & data ownership

| Service | Owns (own DB) | Does not own |
|---|---|---|
| `vendor` (new) | vendor applications & profiles (shop name, slug, contact, address, `sales_mode`, delivery modes, pickup address, status `pending/approved/suspended`), documents (placeholder metadata), new-product requests, **sub-order inbox projection** (read model fed by events), processed-event log | identity (auth), reference products / offers / stock (catalog), orders & sub-orders (orders) |
| `vendor-panel` (new) | — (UI only) | — |
| `vendor-gateway` (new) | — | — |
| `auth` | users, roles | grants role `vendor` when the vendor service asks (`/internal/users/{id}/role`) |
| `catalog` | reference products, **catalog vendor record** (public projection used by the buy box: id, slug, name, status, delivery modes), **offers with real price/stock**, inventory ledger | vendor onboarding data |
| `orders` | carts (line → `offer_id`), orders, **vendor_orders** (sub-orders, status lifecycle, tracking), event outbox | vendor profiles |
| `notifications` | message outbox, templates (`vendor_new_suborder`) | — |

The vendor service is the **source of truth for onboarding**. On approval it creates or updates
the catalog vendor (`catalog_vendor_id`) and grants the auth role. Orders is the **source of truth
for sub-orders**; the vendor service keeps an idempotent projection for the panel and writes status
changes back through orders' API.

### 11.2 APIs

**vendor service** (public via vendor-gateway `/api/vendor/`; admin routes also via the core admin
host `/api/vendor/admin/*`):

| Route | Who | What |
|---|---|---|
| `POST /applications` | logged-in user (JWT from auth) | apply / update own pending application |
| `GET /me` | owner | profile + status (+ catalog vendor id when approved) |
| `PATCH /me` | owner | edit profile (slug and status are locked) |
| `POST /me/documents`, `GET /me/documents` | owner | documents placeholder (metadata only) |
| `GET /products/search?q=` | approved vendor | reference products (proxied from catalog) |
| `GET/POST /offers`, `PATCH /offers/{id}` | approved vendor | own offers → catalog internal API |
| `GET/POST /product-requests` | approved vendor | request a new reference product |
| `GET /suborders`, `GET /suborders/{id}` | approved vendor | inbox (projection) |
| `POST /suborders/{id}/status` | approved vendor | lifecycle step / tracking code → orders internal API |
| `GET /dashboard` | approved vendor | counts |
| `GET /admin/vendors`, `GET /admin/vendors/{id}` | super_admin | list / detail (+ offers and sub-orders through core APIs) |
| `POST /admin/vendors/{id}/approve`, `/suspend`, `/reactivate` | super_admin | status changes (catalog + auth sync) |
| `GET /admin/product-requests`, `POST /admin/product-requests/{id}/approve|reject` | super_admin | link a request to a reference product |
| `POST /internal/events` | orders (internal token) | event intake (idempotent by `event_id`) |

**core additions:** auth `POST /internal/users/{id}/role` (only `customer` ↔ `vendor`).
Catalog `POST /internal/vendors`, `PATCH /internal/vendors/{id}`, `GET/POST /internal/vendors/{id}/offers`,
`PATCH /internal/vendors/{id}/offers/{oid}`, `GET /internal/offers?ids=`, public
`GET /vendors/{slug}/products`, admin `GET /admin/vendors/{id}/offers`.
Orders `GET /internal/vendor-orders?vendor_id=`, `POST /internal/vendor-orders/{id}/status`, admin
`GET /admin/vendor-orders?vendor_id=`. The cart accepts `offer_id`, and the customer order payload
lists sub-orders with vendor name, status and tracking code.

### 11.3 Events

`orders` writes an `event_outbox` row in the **same transaction** as the change, then delivers it
(right after commit and again from the worker sweep, with backoff) as
`POST {VENDOR_EVENTS_URL}` with `X-Internal-Token`. Delivery is at least once; consumers dedupe by
`event_id`. No `VENDOR_EVENTS_URL` → rows stay `pending` (the core works without the vendor stack).

| Event | When | Payload |
|---|---|---|
| `suborder.upsert` | sub-order created, order paid, status / tracking changed | full snapshot: id, order_id, vendor_id, status, payment_status, fulfillment_mode, items, totals, tracking_code, ship-to (for the vendor), timestamps, `version` |

The vendor service upserts its projection only when `version` is newer. It notifies the vendor
(`vendor_new_suborder`) the first time it sees a **paid** sub-order.

### 11.4 Sub-order lifecycle

`new → accepted → preparing → shipped | ready_for_pickup → delivered`, plus `rejected` (from new) and
`cancelled` (before shipped / ready). `ready_for_pickup` is only for `in_person_pickup`; `shipped`
needs a tracking code when the mode is `vendor_shipping`. The vendor may accept only after the
parent order is paid. Orders validates every transition and keeps per-sub-order history. The
customer sees each sub-order's status in the account. The parent order's admin lifecycle is
unchanged in Phase 1.

### 11.5 Offer-level stock & price

Catalog offers carry real `price_toman`, `stock` and `reserved`. The platform vendor's offer keeps
`mirrors_product=true`, so Vendor #1 stock stays on the product and the existing ledger. Inventory
`reserve / commit / release / restock` take items `{product_id, offer_id, qty}`: a non-mirroring offer
is reserved on the offer row with the same atomic conditional update, and anything else is
reserved on the product. Cart lines store `offer_id`. Price and stock are re-read from that offer on
every reconcile and at checkout. A missing or inactive offer marks the line unavailable.

### 11.6 Deploy units

| Unit | Compose | Containers (prefix `VENDOR_CONTAINER_PREFIX`, default `vnd`) | Network |
|---|---|---|---|
| core | `docker-compose.yml` (project `COMPOSE_PROJECT_NAME`) | unchanged + gateway route `/api/vendor/` → `UPSTREAM_VENDOR` | own + `proxy_net` |
| vendor | `compose.vendor.yml` (project `VENDOR_COMPOSE_PROJECT`, env `.env.vendor`) | `vendor-postgres`, `vendor-migrate`, `vendor`, `vendor-worker`, `vendor-panel`, `vendor-gateway` | own `vendor_net` + `proxy_net` + optional `CORE_NETWORK` (single host only) |

On a single host the vendor stack joins the core network only to reach the internal URLs. On
multi-host deployments, set `CATALOG_SERVICE_URL`, `ORDERS_SERVICE_URL`, `AUTH_SERVICE_URL`,
`NOTIFICATIONS_SERVICE_URL` and `CORE_AUTH_URL` to reachable private addresses. On the core side, set
`VENDOR_EVENTS_URL` / `UPSTREAM_VENDOR`.

### 11.7 Task list (Phase 1)

1. Docs (this section). 2. auth role endpoint. 3. catalog internal vendor/offer APIs, offer
inventory, vendor public page API. 4. orders: cart `offer_id`, offer-aware reconcile / checkout /
inventory, sub-order lifecycle + internal API, outbox + delivery, admin sub-orders, customer
sub-order view. 5. notifications template `vendor_new_suborder`. 6. `services/vendor` (+ tests).
7. `vendor-panel` (signup, dashboard, offers, product requests, orders inbox, profile). 8.
admin-frontend: vendors list / approve / suspend, vendor detail (offers, sub-orders), product
requests. 9. storefront: buy box + seller choice, vendor page `/vendors/<slug>`, sub-order status in
account, `/become-vendor` → vendor panel signup. 10. `compose.vendor.yml`, vendor gateway, proxy
vhost `VENDOR_DOMAIN`, hosts entry. 11. e2e smoke: vendor signup → approve → offer → customer order
→ vendor inbox → status → customer sees it.

**Implementation notes (Phase 1 as built).** A cart line without `offer_id` (listing "add to cart")
is sold by the platform vendor at the product price; the product page buy box always sends the
chosen `offer_id`. One line per product: choosing another seller replaces the line. The sub-order's
delivery mode is the customer's choice per vendor (`CheckoutIn.vendor_modes`) when sent, otherwise
the first mode of that vendor's offers. Suspending a vendor hides its offers (catalog vendor status)
and returns the auth role to `customer`; open sub-orders stay visible to admin. Sub-orders of the
platform vendor follow the parent order's admin lifecycle (no events are emitted for them).
Stock follows the same split: a vendor sub-order moves only its own lines (accept → `commit`, reject /
cancel before acceptance → `release`, cancel after acceptance → `restock`), while the parent order's
admin transitions move only platform lines. Public product listings and cards show what the buy box sells:
the best sellable offer's price, stock status summed over sellers, `seller_count`; `in_stock=true` also
matches products that only a vendor stocks (price sorting still uses the reference price — Phase 2). An admin cancel / reject of the whole order cascades to
the vendor sub-orders that are still open (new / accepted / preparing); shipped ones are left alone.

**Left for Phase 2:** checkout UI to pick the delivery mode per vendor (API is ready), wholesale tiers / MOQ / mix policy enforcement (§6b), per-vendor shipping
fees and zones, partial refunds, parent status derived from
sub-orders, real document upload & review, vendor team members, returns workflow. Phase 3:
commission ledger, settlement, real gateway.

### 11.8 Blog / guide authors (minimal now, author panel in Phase 4)

Catalog owns content, so it owns `authors`: `slug`, `display_name_fa`, `bio_fa`, `kind`
(`team`|`person`), `avatar_preset`, `avatar_path`, `user_id` (auth user, no cross-DB FK), `is_active`.
`articles.author_id` → `authors.id` (`SET NULL`); `articles.author_fa` stays as a name snapshot and the
free-text fallback, so older clients keep working.

* **Avatar:** an uploaded image (`/media/...`, same pipeline as blog images) wins; otherwise a preset
  **key** (`default`, `hookah`, `cigar`, `pipe`, `leaf`, `ember`). Presets are keys, not URLs: each
  theme ships its own artwork at `/images/avatars/<key>.svg`, so a re-skin needs no data change.
  `default` is the brand mark; articles without a profile render it (never a raster from another theme).
* **API:** `GET/POST/PATCH /admin/authors` (super admin). Article payloads carry `author_id` and a
  public `author` byline `{id, slug, name_fa, kind, bio_fa, avatar_url}` (no `user_id`).
* **UI:** admin `/blog/authors` (list, create / edit, avatar picker: presets + upload) and an author
  select in the article editor; the storefront byline renders the avatar.

**Phase 4 plug-in points (content_creator role / multi-type author panel):** link `authors.user_id` to
an auth user with role `content_creator` and let that user edit their own profile and avatar in a
creator panel (self-service through the same `AuthorIn` contract, scoped to `user_id`); add more
`kind` values (e.g. `vendor`, `expert`, `guest`) and per-kind permissions; public author pages at
`/authors/<slug>` with bio and article list; authorship / review workflow on articles and product
content (draft → review → approved). No schema rewrite is needed for any of these.

## 12. Phase 1 — original backlog (superseded by §11)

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

## 13. Phase 2 — plan (onboarding/KYC, delivery & returns, wholesale)

> **Status:** slice **2a (onboarding/KYC, tasks 1–6) is implemented** — see §13.8 for what was
> built and where it differs from this plan. Slices **2b** and **2c** are still **plan only** and start
> only after the owner's explicit go. Items marked **⚖ needs legal review** are open questions, not
> facts: no licence name, retention period, liability split or deadline in this section is a legal
> statement. The rules from §4 (separate services, own DBs, HTTP + events only), white-label config
> (§8, no brand strings in code) and "no changes to auth / HMAC / signing / PIN logic" all still apply.

### 13.1 Where Phase 1 vendor signup stands

Phase 1 signup is two steps: (1) a normal core account (`vendor-panel /signup` → auth
`/auth/register` with email + password + emailed code), then (2) `POST /api/vendor/applications`
with a shop profile; a super admin approves it. The storefront already signs customers in by phone
OTP (auth `/otp/request`, `/otp/verify`); the vendor panel does not offer that path yet.

| Area | Item | Phase 1 | Phase 2 |
|---|---|---|---|
| Account | sign up with email + code | ✅ | keep |
| Account | sign up / log in with phone OTP | ❌ (storefront only) | add to vendor panel, reusing the existing auth OTP endpoints unchanged |
| Identity | contact name | ✅ `contact_name` (free text) | split into first/last name |
| Identity | national ID (کد ملی) | ❌ | add, checksum-validated, encrypted at rest |
| Identity | legal-entity type (person / company) | ❌ | add `entity_type` |
| Identity | company name, national company ID (شناسه ملی), registration no. | ❌ | add (company only) |
| Store | store name, slug, description | ✅ | keep |
| Store | logo | ❌ | add (image upload, public) |
| Store | city, address | ✅ (free text) | city from a province/city list |
| Store | mobile, email | ✅ | keep, verified flag per channel |
| Store | landline | ❌ | add |
| Store | ship-from warehouse(s) | ❌ (only `pickup_address`) | `vendor_locations` (warehouse / pickup point, address, city, hours) |
| Licences | sales permit / business licence: number, issuer, expiry | ❌ | `vendor_licenses` (type, number, issuer, issued/expiry dates) ⚖ which licences are required |
| Licences | document uploads | ⚠ metadata only (`vendor_documents`: kind/title/note, no file) | real file upload, private storage |
| Licences | expiry reminders | ❌ | worker job + notification template |
| Finance | IBAN (شبا) + account holder | ❌ | add, encrypted, holder name must match identity/company (manual check) — used by Phase 3 settlement |
| Operating model | sales mode retail/wholesale/both | ✅ `sales_mode` | keep, plus wholesale defaults (§13.4) |
| Operating model | delivery modes | ✅ `delivery_modes_json` (3 modes) | four modes + per-vendor delivery terms (§13.3) |
| Operating model | shipping methods, coverage cities | ❌ | shipping zones & rates (§13.3) |
| Review | statuses | ⚠ `pending / approved / rejected / suspended` | `draft / submitted / needs_changes / approved / suspended` (+ `rejected` kept as terminal) |
| Review | per-document approve / reject with reason | ❌ (whole application, one `admin_note`) | per section + per document decision with reason |
| Review | vendor can't sell until approved | ✅ catalog vendor is created only on approve; offers need an approved profile | keep; selling also needs completed KYC and valid mandatory licences (auto-block on expiry) |
| Review | audit log | ❌ (only `approved_at`) | `vendor_audit_log` (who, what, when, before/after with sensitive fields redacted) |

### 13.2 (A) Onboarding & KYC — architecture

**Ownership.** All KYC data stays in the **vendor service / vendor DB**. The core never stores
national IDs, documents or IBANs. The catalog keeps receiving only the public subset (name, slug,
logo URL, city, fulfillment modes) through the existing `_catalog_sync` → `POST /internal/vendors`.
Phase 3 settlement (core `payments`) gets an IBAN through a new internal endpoint on the vendor
service (`GET /internal/vendors/{catalog_vendor_id}/payout-account`, `X-Internal-Token`), never by DB.

**Data model (vendor DB, new/changed):**
- `vendor_profiles` + `entity_type`, `first_name`, `last_name`, `national_id_enc`, `company_name`,
  `company_national_id`, `company_reg_no`, `landline`, `logo_path`, `phone_verified`, `email_verified`,
  `submitted_at`, `status` (new set), `selling_blocked_reason`.
- `vendor_locations(id, profile_id, kind=warehouse|pickup, title, province, city, address, postal_code, phone, hours_json, is_default)`.
- `vendor_licenses(id, profile_id, type, number, issuer, issued_at, expires_at, status, reviewer_note, reviewed_by, reviewed_at)`.
- `vendor_documents` + `license_id?`, `file_path`, `mime`, `size`, `sha256`, `status=submitted|approved|rejected`, `reject_reason`, `reviewed_by`, `reviewed_at`.
- `vendor_payout_accounts(id, profile_id, iban_enc, iban_last4, holder_name, bank_name, status, reviewer_note)`.
- `vendor_review_items(profile_id, section=identity|store|licenses|finance|operations, status, reason)` — per-section decision.
- `vendor_audit_log(id, profile_id, actor_user_id, actor_role, action, entity, entity_id, diff_json, created_at)`.

**Files.** Private volume `vendor_media` owned by the vendor service; documents are served only to
the owning vendor and super admins via authenticated download endpoints (never a public URL);
logo is the only public file. Limits: PDF/JPG/PNG, size cap and count cap from config. Retention
of documents after rejection / account closure ⚖ needs legal review.

**Sensitive fields.** `national_id`, `iban` encrypted at the application level with a key from env
(`VENDOR_DATA_KEY`, new, ops-generated, never committed); APIs return masked values
(`IR** **** **** 1234`). This is new data encryption, not a change to auth/HMAC/signing/PIN.

**Status machine.**
`draft` (vendor filling the wizard) → `submitted` → admin: `approved` | `needs_changes` (per-section
reasons; vendor edits only those sections and resubmits → `submitted`) | `rejected` (terminal, with
reason). `approved` → `suspended` (admin, or automatic when a required licence expires) →
`approved` (reactivate). Only `approved` and not `selling_blocked` may create/activate offers;
`suspended` hides the catalog vendor and its offers (as Phase 1 does). Every transition and every
document decision writes `vendor_audit_log` and emits `vendor.status_changed` (for notifications).
Migration: `pending` → `submitted`. Owner decision (t1185u): the system is a demo with no real
vendors, so there is **no grace period** — existing approved/test vendors move to `draft` (or
`needs_changes`) and must complete onboarding/KYC and be approved again before selling.

**Licence expiry.** `vendor-worker` daily job: reminders at 30 / 7 / 1 days before `expires_at`
(configurable list) via the notifications service (templates `vendor_license_expiring`,
`vendor_license_expired`); on expiry of a **mandatory** licence → `selling_blocked` (offers hidden) automatically until a new
licence is approved (owner decision t1185u). Which licence types are mandatory ("critical") lives in
`LICENSE_TYPES_JSON` with a `required` flag — ⚖ the list needs legal review.

**APIs (vendor service).** `GET/PATCH /me/onboarding` (wizard state per section),
`POST /me/onboarding/submit`, `POST /me/documents` (multipart), `GET /me/documents/{id}/file`,
`GET/POST/PATCH /me/locations`, `GET/POST/PATCH /me/licenses`, `PUT /me/payout-account`;
admin: `GET /admin/vendors?status=`, `GET /admin/vendors/{id}/review`,
`POST /admin/vendors/{id}/sections/{section}/decision`, `POST /admin/documents/{id}/decision`,
`POST /admin/vendors/{id}/{approve|request-changes|reject|suspend|reactivate}`,
`GET /admin/vendors/{id}/audit`.

**UI/UX (mobile-first, RTL, Tobacco Lounge).**
- *Vendor signup:* choose phone OTP or email; one field per screen on mobile; numeric keyboards.
- *Onboarding wizard* (vendor panel): 5 steps — هویت، فروشگاه، مجوزها، اطلاعات مالی، مدل فعالیت — with a
  progress bar, autosave as draft, per-step validation, a "needs changes" badge and the admin's reason
  pinned at the top of the step that must be fixed; review screen before submit.
- *Document upload:* camera/gallery picker on mobile, preview thumbnail, size/type hint, retry on fail.
- *Status banner* on the dashboard for every non-approved state, with the next action.
- *Admin review page:* split view (data left, documents right; stacked on mobile), approve/reject per
  section and per document with a required reason, quick reason presets, audit timeline at the bottom.
- *Licence screen:* expiry chips (green / amber ≤30 days / red expired).

### 13.3 (B) Delivery, returns & liability — architecture

**Owner decision (t1185u): four delivery modes** replace the three Phase 0/1 modes of §6:

| Mode | Who moves the goods | Replaces (migration) | Who sets terms/rates |
|---|---|---|---|
| `vendor_direct` | the vendor ships itself (own courier/post) | `vendor_shipping` | each vendor writes its own delivery description, terms, rates, coverage |
| `in_person_pickup` | nobody; customer collects at a vendor pickup location | same | vendor (locations, hours) |
| `platform_warehouse` | the platform ships from **its own warehouse** (vendor #1 / platform stock) | `platform_shipping` on vendor #1 offers | platform (commerce settings) |
| `platform_fulfilment` | marketplace fulfilment (Digikala-style): the platform **collects** items from other vendors into its hub, then ships | `platform_shipping` on third-party offers | platform (rates, hub SLA); vendor only hands over |

Migration (with DB backups): `vendor_shipping` → `vendor_direct`; `platform_shipping` →
`platform_warehouse` when the vendor is `kind=platform`, else `platform_fulfilment`. `FULFILLMENT_MODES`
in catalog and orders becomes these four values; anything else (e.g. `wholesale`) is still rejected
with 422. A vendor may enable `platform_fulfilment` only if the platform has enabled it for that
vendor (config + admin toggle), because it needs collection capacity.

**Phase 1 already has:** allowed modes per vendor and per offer (catalog), `fulfillment_mode` per
sub-order, tracking code, `ready_for_pickup`, `responsibility_transferred_at` column, store-wide
shipping methods/fee (commerce settings; the fee is attached to a sub-order only when the order has
one vendor).

**Data model.**
- Vendor service (pushed to catalog as a snapshot, `PUT /internal/vendors/{id}/delivery`):
  `vendor_delivery_terms(profile_id, mode=vendor_direct|in_person_pickup, description_fa, terms_fa, handling_days, active)`,
  zones and rates for `vendor_direct`.
- Core (commerce settings, extended) for platform modes: platform zones/rates, hub address, hub
  processing days, collection schedule.
- Shared shape: `shipping_zones(owner=vendor|platform, owner_id, name, provinces/cities[])`,
  `shipping_rates(zone_id, method, base_toman, per_kg_toman?, free_over_toman?, eta_days_min, eta_days_max, active)`.
- Orders: `vendor_orders` + `shipping_method`, `shipping_toman` (vendor modes), `eta_from/eta_to`,
  `sla_due_at`, `handover_due_at`, `collected_at`, `at_hub_at`, `shipment_id`, `liability_leg`.
- Orders (new, platform modes only): `shipments(id, order_id, address snapshot, status=pending|packed|shipped|delivered|failed, carrier, tracking_code, shipping_toman, shipped_at, delivered_at)`;
  a shipment groups the `platform_warehouse` and `platform_fulfilment` sub-orders of one order, so a
  multi-vendor order reaches the customer in **one consolidated parcel**.
- Orders (new): `collections(id, vendor_id, scheduled_for, status=planned|picked_up|received|partial, courier, note)` +
  `collection_items(collection_id, vendor_order_id)` for inbound pickup from vendors to the hub.

**Sub-order state machines** (all start `new → accepted | rejected | cancelled`):
- `vendor_direct`: `accepted → preparing → shipped → delivered` (as Phase 1).
- `in_person_pickup`: `accepted → preparing → ready_for_pickup → delivered` (handover recorded, incl.
  the customer's check for visible defects).
- `platform_warehouse`: `accepted → preparing → packed` → joins a shipment → `shipped → delivered`
  (shipment status drives the sub-order).
- `platform_fulfilment`: `accepted → preparing → awaiting_collection → collected → at_hub` → joins a
  shipment → `shipped → delivered`; side exits `handover_failed` (vendor missed the handover window →
  admin decides: reschedule or cancel) and `hub_rejected` (fails hub check: wrong/damaged/counterfeit
  → back to vendor, line cancelled/refunded).
- Consolidation rule: a shipment is packed when every platform-mode sub-order of the order is
  `at_hub`/`packed`; after `CONSOLIDATION_MAX_WAIT_HOURS` the hub may ship a partial parcel (config).
- Vendors change only their own states (`accepted … awaiting_collection`); `collected`, `at_hub`,
  shipment states are set by platform ops (admin "hub" screens), never by the vendor.

**Checkout.** One card per seller. The customer picks a mode from the intersection of the offer's
modes and the coverage for the delivery city:
- `vendor_direct`: vendor's own rate + its description/terms shown inline; fee per sub-order.
- `in_person_pickup`: free; location, hours, map link.
- `platform_warehouse` / `platform_fulfilment`: one platform shipping fee **per shipment**, not per
  vendor, labelled «ارسال یکجا توسط [brand]»; ETA = (fulfilment only) vendor handover SLA + hub
  processing + carrier ETA.
Orders asks catalog for prices (`POST /internal/shipping/quote`, vendor + mode + city + weight/qty)
and stores the result per sub-order/shipment; prices are re-quoted server-side at checkout.

**Liability (by leg; owner decision t1185u).** Whoever handles a leg is liable for loss, damage and
delay on that leg:

| Mode | Vendor liable | Platform liable | Transfer to customer |
|---|---|---|---|
| `vendor_direct` | whole journey until delivery | — (support/escalation only) | on delivery |
| `in_person_pickup` | until handover | — | at handover |
| `platform_warehouse` | — | whole journey | on delivery |
| `platform_fulfilment` | until collection (`collected`), incl. meeting the handover SLA; product authenticity/condition always | collection leg onward: hub, packing, shipping, delivery delay | on delivery |

`liability_leg` on each sub-order (and history entries) records who held the goods at each state, so
returns/disputes can resolve fault. ⚖ needs legal review before it is published as policy.

**SLA.** Per mode: vendor accept hours, vendor ship/ready hours (`vendor_direct`, pickup), vendor
**handover** hours (`platform_fulfilment`), hub processing hours, carrier ETA. Defaults from the
vertical pack, overridable per vendor. Worker sets `sla_breached`, notifies vendor + ops; admin vendor
page shows on-time %. Penalties = commercial decision (Phase 3).

**Tracking.** Vendor modes: vendor-entered `tracking_code` + `carrier`. Platform modes: tracking on the
`shipment` (one code for the consolidated parcel), shown on every sub-order in it. Carrier link
templates come from config (`CARRIERS_JSON`).

**Returns policy (owner proposal t1185u; all of it ⚖ needs legal review; all values are white-label
config, not code).**
- Returnable reasons (`RETURN_REASONS_JSON`): `damaged`, `wrong_item`, `missing_or_incomplete`,
  `expired`, `counterfeit`. No change-of-mind return for opened/unsealed tobacco (sealed change-of-mind
  disabled by default; config flag).
- Window: `RETURN_WINDOW_DAYS=7` from delivery.
- Return shipping and refund cost: the **at-fault party** — vendor for vendor errors (wrong item,
  missing, expired, counterfeit, damaged before handover); platform for warehouse/fulfilment/shipping
  errors (damage or loss on a platform leg, wrong packing at the hub). Fault default per reason in
  config; final fault set by the decider using `liability_leg`.
- In-person pickup: visible defects must be reported at handover (recorded in the handover step);
  hidden defects (e.g. counterfeit) within the normal window.
- Delay: liability with whoever handles that leg (table above).

**Returns (orders service owns them).** Tied to order items and refunds, so they live in `orders`;
the vendor service gets a projection via the outbox (`return.upsert`) and acts through the orders
internal API, same pattern as sub-orders.
- `return_requests(id, order_id, vendor_order_id, shipment_id?, customer_id, status, reason_code, reason_text, photos[], resolution=refund|replace|reject, return_mode, return_tracking, at_fault=customer|vendor|platform, cost_bearer, refund_toman, refund_status, decided_by, timestamps)`, `return_items`, `return_history`.
- Statuses: `requested` → `approved` | `rejected` → `return_in_transit` → `received` → `inspected` →
  `refund_pending` → `refunded` | `replaced`; `escalated` from any vendor decision.
- Who decides first: vendor for `vendor_direct` / `in_person_pickup`; platform for `platform_warehouse`
  and `platform_fulfilment` (platform collects the return; for fulfilment it routes the item back to
  the vendor and charges the vendor when the vendor is at fault). Customer can escalate to admin.
- Eligibility checked server-side: reason allowed, inside window, sealed rule, pickup visible-defect rule.
- Refund: Phase 2 records state and amount (manual/offline refund); gateway refunds and vendor
  charge-backs are Phase 3 (settlement ledger).

**Disputes.** `disputes(id, order_id, vendor_order_id?, return_id?, opened_by, type, status=open|waiting_vendor|waiting_customer|resolved|closed, resolution, messages[])`
in orders; three-way thread (customer, vendor, admin), admin decides; decisions feed Phase 3.

**UI/UX.**
- *Checkout:* one card per seller, radio list of modes with price + ETA; vendor terms in an expandable
  row; consolidated platform parcel shown once; pickup shows address/hours/map; sticky total on mobile.
- *Customer order page:* timeline per sub-order (fulfilment shows «در انتظار تحویل به انبار → در انبار →
  ارسال شد»), one tracking link per parcel, «درخواست مرجوعی» per item only while eligible, reason picker
  with only allowed reasons, photo upload.
- *Pickup handover (vendor panel, mobile):* "customer checked the item" step with an optional
  visible-defect note.
- *Vendor panel:* delivery terms editor per mode, zones/rates (city multi-select with search),
  handover queue for fulfilment orders with a countdown chip, returns inbox, SLA chips.
- *Admin / ops (new "hub" area):* collections planner per vendor/day, hub receiving (scan/check,
  accept or `hub_rejected` with reason), consolidation board (orders waiting for parcels), shipments
  list, returns & disputes queues, SLA filters.

### 13.4 (C) Wholesale as a sales/pricing model — architecture

Wholesale is **who may buy and at what price**, never a delivery mode (§6b). Catalog owns offer
pricing; orders owns cart/checkout validation; wholesale-buyer approval is vendor data (per vendor).

**Catalog (offers).**
- `offers.sale_mode` values migrated to `retail_only | wholesale_only | both` (vendor default from
  `vendor_profiles.sales_mode`).
- `offer_price_tiers(offer_id, channel=retail|wholesale, min_qty, price_toman)`; unit price = tier with
  the largest `min_qty` ≤ quantity, else base price.
- `offers.pack_unit (piece|pack|carton|box)`, `units_per_pack`, `min_order_qty` (in pack units,
  wholesale side), `mix_policy (mix_free|fixed_per_unit|mix_with_min)`, `min_per_variant`.
- Variants/flavors: an offer can group variant products (`offer_variants(offer_id, product_id, stock)`)
  so a carton can mix flavors per `mix_policy`.

**Wholesale buyers — approved by each vendor (owner decision t1185u).** Each vendor controls its
own wholesale quantities, tiers and MOQ, and decides which buyers may buy wholesale from it. The
platform does **not** approve B2B buyers by default; it only sets its own tariffs/commission.
- Vendor DB: `wholesale_buyer_requests(id, profile_id, customer_user_id, business_name, business_type, city, licence_no?, documents[], note, status=requested|approved|rejected|revoked, decided_at, reason)`.
  A customer asks a specific vendor for wholesale access (from the vendor page or a wholesale offer);
  the vendor approves/rejects in its panel. Which documents a vendor may ask for ⚖ needs legal review.
- Approved pairs are pushed to the catalog as a snapshot
  (`PUT /internal/vendors/{id}/wholesale-buyers/{user_id}`, `DELETE` on revoke), so pricing and checkout
  never call the vendor ecosystem synchronously; catalog answers
  `GET /internal/wholesale-eligibility?user_id=&vendor_id=`.
- Super admin: read-only list of all wholesale relationships per vendor, can **suspend** a buyer or a
  vendor's wholesale channel for abuse (audit-logged); no approval step.
- Nothing about wholesale goes into auth or the JWT; auth/HMAC/signing/PIN logic stays untouched.

**Platform tariffs / commission hooks (Phase 3 settlement).** Catalog gets
`platform_tariffs(scope=default|category|vendor, delivery_mode?, sales_channel=retail|wholesale, commission_percent, fixed_fee_toman?, fulfilment_fee_toman?)`,
editable by super admin only. At checkout orders records the resolved tariff per sub-order/line
(`tariff_snapshot_json`, `commission_toman` estimate) so Phase 3 can settle without recomputing.
Vendors never edit platform tariffs; the platform never edits vendor prices or tiers.

**Cart / checkout.**
- Wholesale lines valid only if the buyer is approved **by that vendor** (for `wholesale_only` or wholesale tiers),
  qty ≥ MOQ, qty is whole pack units, and the flavor split meets `mix_policy`.
- Price re-resolved server-side at checkout from tiers (never trust client prices); cart shows "add N
  more to reach the next tier".
- Buy box compares offers at the buyer's quantity and type; wholesale-only offers hidden from retail
  buyers. A wholesale order still picks one of the four delivery modes per sub-order.
- The existing quote (پیش‌فاکتور) flow stays for large custom orders.

**UI/UX.**
- *Product page:* retail/wholesale toggle (shown only to buyers that vendor approved; others see «درخواست خرید عمده از این فروشنده»), tier table, pack unit label
  («کارتن ۱۰تایی»), MOQ hint, flavor-mix picker with per-flavor steppers and live validation.
- *Vendor offer form:* sales-mode segmented control, tier rows (add/remove), pack unit + MOQ, mix
  policy with a plain-language preview.
- *Customer account:* «خرید عمده» list of my wholesale requests per vendor + status.
- *Vendor panel:* wholesale buyers inbox (approve / reject / revoke with reason), tier editor.
- *Admin:* read-only wholesale relationships + suspend for abuse; platform tariffs editor.

### 13.5 Events & internal APIs added

| Event / API | Producer → consumer | Purpose |
|---|---|---|
| `vendor.status_changed` | vendor → notifications (via vendor worker) | onboarding / suspension notices |
| `vendor.license_expiring` | vendor worker → notifications | reminders |
| `PUT /internal/vendors/{id}/delivery` | vendor → catalog | delivery terms per mode + zones/rates snapshot |
| `POST /internal/shipping/quote` | orders → catalog | checkout shipping price + ETA |
| `return.upsert`, `dispute.upsert` | orders outbox → vendor | vendor returns inbox projection |
| `POST /internal/returns/{id}/decision` | vendor → orders | vendor approves/rejects a return |
| `PUT/DELETE /internal/vendors/{id}/wholesale-buyers/{user_id}` | vendor → catalog | vendor-approved wholesale buyers snapshot |
| `GET /internal/wholesale-eligibility` | catalog → orders | may this buyer buy wholesale from this vendor |
| `suborder.upsert` (extended) | orders outbox → vendor | new fulfilment states (`awaiting_collection`, `collected`, `at_hub`, `hub_rejected`) |
| `collection.upsert` | orders outbox → vendor | handover schedule for `platform_fulfilment` |
| `GET /internal/vendors/{id}/payout-account` | vendor → payments (Phase 3) | settlement IBAN |

New config (white-label, no brand strings): `VENDOR_DATA_KEY`, `VENDOR_MEDIA_DIR`,
`VENDOR_DOC_MAX_MB`, `LICENSE_REMINDER_DAYS`, `LICENSE_TYPES_JSON`, `RETURN_REASONS_JSON`,
`RETURN_WINDOW_DAYS` (default 7), `RETURN_ALLOW_SEALED_CHANGE_OF_MIND` (default false), `SLA_ACCEPT_HOURS`,
`SLA_SHIP_HOURS`, `SLA_HANDOVER_HOURS`, `HUB_PROCESSING_HOURS`, `CONSOLIDATION_MAX_WAIT_HOURS`,
`DELIVERY_MODES_ENABLED`, `CARRIERS_JSON`.
All defaults live in the vertical pack, not in code.

### 13.6 Task list (Phase 2, ordered; effort = rough dev-days incl. tests)

| # | Task | Service(s) | Effort |
|---|---|---|---|
| 1 | Migrations + backups: vendor status set, identity/company fields, locations, licences, documents (files), payout account, review items, audit log; encryption helper | vendor | 2 |
| 2 | Onboarding APIs (wizard sections, submit, documents multipart + private download, licences, payout) | vendor | 2.5 |
| 3 | Admin review APIs (per section/document decisions, request-changes, reject, audit view) + `vendor.status_changed` | vendor | 1.5 |
| 4 | Vendor panel: phone-OTP option on signup/login (existing auth endpoints), onboarding wizard, status banners, licence screen | vendor-panel | 3 |
| 5 | Admin review UI (split view, reasons, audit timeline) | admin-frontend | 2 |
| 6 | Selling gate (KYC approved + mandatory licences valid) + licence expiry worker, auto-block, notification templates | vendor, notifications, catalog | 1 |
| 7 | Four delivery modes: value migration (backups), per-vendor delivery terms per mode, zones/rates (vendor + platform), catalog snapshot, quote API | vendor, catalog, orders, vendor-panel, admin | 3.5 |
| 8 | Checkout: per-seller mode choice, per-sub-order vs per-shipment fees, ETA/SLA fields, carriers & tracking links | orders, frontend | 2.5 |
| 9 | Platform fulfilment: collections + handover, hub receiving / `hub_rejected`, new sub-order states, shipments + consolidation, liability legs, ops "hub" UI | orders, vendor, vendor-panel, admin-frontend | 5 |
| 10 | SLA monitor (accept, ship, handover, hub), breach flags, admin stats | orders, vendor, admin | 1 |
| 11 | Returns with the t1185u policy rules (reasons, window, sealed rule, pickup defects, at-fault cost), lifecycle, customer/vendor/admin UIs, outbox events, refund state | orders, vendor, frontend, vendor-panel, admin | 4.5 |
| 12 | Disputes (thread + admin decision) | orders, frontend, vendor-panel, admin | 2 |
| 13 | Wholesale catalog: sale_mode migration, vendor-owned price tiers, pack unit/MOQ, mix policy, offer variants | catalog, vendor-panel | 3 |
| 14 | Vendor-approved wholesale buyers (requests, vendor approve/reject, admin view/suspend) + internal eligibility API | vendor, orders, vendor-panel, admin, frontend | 2 |
| 15 | Wholesale cart/checkout/buy box rules + product page UI | orders, catalog, frontend | 3 |
| 16 | Platform tariff/commission hooks: config per mode/category/sales channel, recorded per sub-order (no settlement) | catalog, orders | 1 |
| 17 | Docs, mobile QA (320–768, light/dark), Lighthouse, e2e smoke (self-cleaning), deploy — per slice | all | 2.5 |

Total ≈ **42 dev-days** (was 34). Slices (each its own PR/deploy, each closed by task 17):
**2a** onboarding/KYC (1–6) ≈ 12, **2b** delivery, fulfilment & returns (7–12) ≈ 18.5,
**2c** wholesale + tariff hooks (13–16) ≈ 9, plus QA/deploy ≈ 2.5.

### 13.7 Owner decisions (t1185u)

1. **Existing vendors:** demo only, no real vendors → no grace period, no grandfathering. Every vendor
   must complete onboarding/KYC and be approved before selling.
2. **Licences:** critical licences are mandatory; expiry auto-blocks selling until a new licence is
   approved. ⚖ Which licences count as critical needs legal review (kept in `LICENSE_TYPES_JSON` with a
   `required` flag).
3. **Returns:** policy in §13.3 (reasons, no change-of-mind for unsealed tobacco, 7-day window,
   at-fault party pays, pickup defect rule, delay by leg). ⚖ needs legal review before publishing.
4. **Delivery:** four modes — `vendor_direct`, `in_person_pickup`, `platform_warehouse`,
   `platform_fulfilment` (§13.3).
5. **Wholesale:** each vendor controls its own wholesale quantities, tiers, MOQ and approves its own
   wholesale buyers; the platform sets only its own tariffs/commission (Phase 3 hooks). Admin can view
   and suspend for abuse.

### 13.8 Phase 2a — as built (onboarding / KYC, tasks 1–6)

**Vendor service** (`services/vendor`, migration `002_onboarding_kyc`, own DB only):

- Statuses `draft → submitted → needs_changes ⇄ submitted → approved | rejected`, plus `suspended`.
  Review items per section (`identity`, `store`, `licenses`, `finance`, `operations`), licences
  (`vendor_licenses`, type from `LICENSE_TYPES_JSON` with a `required` flag ⚖ needs legal review),
  documents with real files (`vendor_documents.file_path/mime/size/sha256`), one payout account
  (`vendor_payout_accounts`), locations (`vendor_locations`, warehouse) and `vendor_audit_log`.
- National ID and IBAN are encrypted at rest (Fernet, key derived from `VENDOR_DATA_KEY`; only the
  last 4 digits are stored in clear). Admin "reveal" is audit-logged. Losing the key makes those two
  fields unreadable — keep it with the backups.
- Files live in a private volume (`VENDOR_MEDIA_DIR`, compose volume `vendor_media`). Type is sniffed
  from content (PDF/JPG/PNG/WebP), size-limited (`VENDOR_DOC_MAX_MB`, `VENDOR_LOGO_MAX_MB`), stored
  under random names, served only through authenticated endpoints (`no-store`, `nosniff`, sandbox
  CSP). The logo is the only public file: on approval it is copied to catalog media
  (`PUT /internal/vendors/{id}/logo`), so the storefront never depends on the vendor stack.
- Wizard API: `GET /me/onboarding`, `PUT /me/onboarding/{identity|store|finance|operations}`,
  `POST /me/logo`, `POST|PUT|DELETE /me/licenses[/{id}]`, `GET|POST|DELETE /me/documents[/{id}]`,
  `GET /me/documents/{id}/file`, `POST /me/onboarding/submit`. Sections approved by a reviewer stay
  locked in `needs_changes`; after approval the store, operations and licences (renewals) stay editable.
- Admin API (core admin host → `/api/vendor/admin/…`): onboarding detail with audit, per section /
  licence / document decisions (reason required on reject), licence data correction (PATCH),
  `request-changes`, `approve`, `reject`, `suspend`, `reactivate`, `reveal`, `maintenance/license-sweep`.
- **Selling gate:** the catalog vendor is `active` only when the profile is approved **and** no
  `selling_blocked_reason`; `POST/PATCH /offers` return `403 license_expired` while blocked. The
  catalog already hides offers of non-active vendors, so the storefront shows only approved vendors
  with valid licences. Platform vendor #1 has no vendor profile and cannot be changed by this service.
- **Licence worker** (`vendor-worker`, every `LICENSE_SWEEP_INTERVAL_SEC`): reminders at
  `LICENSE_REMINDER_DAYS` (30/7/1) and on expiry (each once), auto-block when a required licence has
  no valid approved replacement, auto-unblock when one is approved, and reconcile catalog status.
- **Existing (demo) vendors** were moved back to `draft` by the migration; their file-less Phase 1
  document rows are marked rejected ("upload the file"), and the worker switches their catalog vendors
  off until they are approved again (owner decision 1: no grace period).
- Events (notifications service templates): `vendor_onboarding_status`, `vendor_license_expiring`,
  `vendor_license_expired` (email + SMS to the vendor's own contact).

**Vendor panel:** signup/login with an email or phone tab (phone only when auth
`/signup-config` says SMS is live — the same `/auth/register*` and `/auth/otp/*` endpoints as the
storefront, unchanged); `/apply` creates the draft; `/onboarding` is the 5-step wizard plus a review
step (autosave per step, Jalali date picker for expiry, uploads with preview, rejection reasons, expiry
chips, status banners). Mobile-first RTL, 44 px targets, 16 px inputs, dark mode.

**Admin:** vendors list filtered by the six statuses; review page with section cards (approve / reject
with reason), licence and document decisions with private previews, licence correction, reveal,
final actions and an audit timeline.

**Gateway:** the vendor gateway additionally allows `/api/auth/(signup-config|otp/request|otp/verify)`
and accepts bodies up to 10 MB (document limit 8 MB).

Not in 2a (deferred): payout-account internal API for settlement (Phase 3), multiple warehouses /
pickup points UI, province/city master list, legal texts (⚖ needs legal review).

### 13.9 Step 2a.1 — phone-first sellers (owner t1195u/t1196u)

- **Signup / login:** sellers register only with a mobile number + SMS code. Auth exposes
  `/vendor/signup-config`, `/vendor/register`, `/vendor/register/resend`, `/vendor/register/verify`,
  `/vendor/otp/request`, `/vendor/otp/verify` (`services/auth/app/vendor_signup.py`) on their own switch
  `VENDOR_PHONE_SIGNUP_MODE` (`auto` follows `PHONE_SIGNUP_MODE`). They reuse the shared OTP code paths
  (hashing, cooldown, rate limits, delivery) unchanged; an `email` in the body is refused
  (`vendor_phone_only`). The vendor gateway exposes only these plus `login|refresh|logout|me`; the
  customer `/register*`, `/otp/*` and `/signup-config` are no longer reachable on the seller host, and
  the shop/admin gateway returns 404 for `/api/auth/vendor/*`. Customer signup is unchanged. Password
  login keeps working for older email-based vendor accounts.
- **Demo mode:** without an SMS provider, `VENDOR_PHONE_SIGNUP_MODE=on` + `OTP_DEV_ECHO=1` with a
  `+989*` allowlist shows the code on screen (`demo_codes: true`). A real SMS provider is required in
  production; echo turns itself off for a channel once it really delivers.
- **Notification email (optional):** `vendor_profiles.notify_email` + verification code (HMAC with a
  key derived from `VENDOR_DATA_KEY`, 15 min, 5 attempts, 60 s resend) sent via the
  `vendor_email_verify` template. `VENDOR_EMAIL_ENABLED` (default **false**) gates every vendor email;
  while off the email can be saved, verification answers `503 email_unavailable` and the panel says so.
- **Preferences:** per group `new_order`, `review`, `licence` (`notify_prefs_json`) choose whether that
  type also goes by email. In-app entries are stored; non-OTP SMS additionally requires
  `NOTIF_SMS_NON_OTP_ENABLED`, a phone number and a working provider and approved template. An
  in-app entry or an enabled flag alone does not establish successful SMS delivery.
- **In-app inbox:** every vendor notification is stored in `vendor_notifications` (deduped by the
  notification key) — `GET /me/notifications`, `POST /me/notifications/read`; header bell with unread
  count; `/notifications` and `/settings` pages in the vendor panel. Migration `003_vendor_notifications`
  is additive.


### 13.10 Phase 2b — as built (delivery modes, fulfilment, returns; tasks 7–11)

**Delivery modes** (catalog `app/delivery.py`, orders `app/fulfilment.py`): `vendor_direct`,
`in_person_pickup`, `platform_warehouse` (only the platform vendor), `platform_fulfilment` (a vendor
needs `vendors.platform_fulfilment_allowed`, set by an admin on the vendor page). Legacy values are
migrated (catalog `017_delivery_modes`, orders `014_delivery_returns`, vendor `004_delivery_returns`;
all reversible): `vendor_shipping → vendor_direct`, `platform_shipping → platform_warehouse` for the
platform vendor, else `platform_fulfilment` (and that vendor gets `platform_fulfilment_allowed`).

- **Vendor-written terms** (`PUT /vendor/me/delivery`, panel `/delivery`): `vendor_direct` needs a rate
  (0 = free), optional free-over amount, ETA min/max, coverage cities and a description or terms;
  `in_person_pickup` needs an address and hours (map link https only). Snapshot pushed to the catalog
  (`PUT /internal/vendors/{id}/delivery`); public shop page shows it (coverage list hidden).
  No rate → the mode is shown as unavailable at checkout; nothing is invented.
- **Checkout** (`POST /orders/checkout/delivery-options`, then `POST /orders/checkout` with
  `vendor_modes`): one card per seller with price / ETA / terms / pickup point; `vendor_direct` fees per
  sub-order (catalog quote `POST /internal/shipping/quote`), all platform-mode sub-orders share one store
  parcel fee (existing commerce shipping methods). `409 delivery_unavailable` if a seller has no usable
  mode for the address. The chosen terms are snapshotted on the sub-order (`delivery_json`).
- **State machines** (`FLOW`): vendor_direct new→accepted→(preparing)→shipped→delivered;
  pickup …→ready_for_pickup→delivered (handover check + optional visible-defect note required);
  platform_warehouse …→packed→shipped→delivered (ops); platform_fulfilment
  …→awaiting_collection→collected|handover_failed→at_hub|hub_rejected→shipped→delivered.
  Platform-mode shipped/delivered only via the consolidated **shipment**.
- **Hub** (`/orders/admin/hub/*`, admin `/hub`): collections per vendor (date, courier; vendor notified),
  picked-up with per-item failures, receiving check (at_hub / hub_rejected with note), warehouse packing,
  consolidation per customer order (partial shipment only after `CONSOLIDATION_MAX_WAIT_HOURS`),
  ship (carrier + tracking; tracking link from `CARRIERS_JSON` https templates), deliver, fail.
- **Liability legs** (`liability_leg` on sub-order + history): vendor modes → vendor until delivered;
  platform_warehouse → platform; platform_fulfilment → vendor until collected, then platform.
- **SLA**: `sla_kind/sla_due_at` (accept, ship, handover, hub, pack) from `SLA_*` / `HUB_PROCESSING_HOURS`;
  breached flag shown in the vendor panel and hub. Breach notifications: deferred.
- **Returns** (`app/returns.py`; ⚖ policy needs legal review, values in config): reasons damaged / wrong
  item / missing / expired / counterfeit (`RETURN_REASONS_JSON`), no change-of-mind for opened tobacco
  (`RETURN_ALLOW_SEALED_CHANGE_OF_MIND`, default off), window `RETURN_WINDOW_DAYS` (7) from delivery of
  the sub-order; pickup: visible defects only if recorded at handover, hidden defects within the window.
  Decider: vendor for vendor modes (vendor panel `/returns`), platform for platform modes; a customer
  may escalate a vendor rejection once (platform decides finally). At-fault party (default by reason:
  seller, or "leg" = holder of the delivering leg) bears return shipping + refund. Refund is recorded
  manually with a reference (gateway refunds: Phase 3). Events `return.upsert` → vendor projection +
  `vendor_return_update` notification; collection/hub problems → `vendor_fulfilment_update`.
- **Deferred:** dispute threads (task 12; only one-step escalation exists), photo upload on returns,
  zones beyond coverage cities, SLA breach notifications, platform ETA unless `PLATFORM_ETA_DAYS_MIN/MAX`.

### 13.11 Phase 2b.1 — seller shipping methods (owner: «هم ثابت هم وزنی»; keep it simple)
Pattern: Digikala/Basalam-style **store-level** methods, not per-product fees.
- **Methods** (`vendor_direct.methods`, 1–4 per store; free-text name, e.g. پیک / پست پیشتاز / تیپاکس).
  Each has ONE pricing rule: `flat` (`flat_toman` per sub-order) **or** `weight` (`bands`:
  `[{max_grams, fee_toman}, …, {max_grams: null, fee_toman}]` — ascending, contiguous, last band
  open-ended so every weight is covered). Plus `free_over_toman`, `eta_days_min/max`, and `coverage`:
  `vendor_city` (only when the delivery city equals the vendor's city; e.g. پیک) or `nationwide`.
  The optional store-level `coverage_cities` list still restricts every method.
- **Package weight** = Σ weight_grams × qty over the seller's sub-order. Weight per line =
  `offers.weight_grams` (seller's packed weight, vendor panel) else `products.weight_grams` (admin).
  If a weight method is needed and any line has no weight, that method is reported unavailable with a
  Persian reason; flat methods always work.
- **Quote** (`POST /internal/shipping/quote`, catalog): groups carry `items [{product_id, offer_id, qty}]`;
  vendor_direct expands to one option per method (`key = vendor_direct:<method id>`, `method_name_fa`,
  `fee_toman`, ETA, `weight_grams`). Orders (`delivery_checkout.plan`) picks by key (old clients that
  send only `vendor_direct` get the first usable method). One shipping fee per seller sub-order.
- **Persisted on the sub-order**: `shipping_method_id`, `shipping_method_name_fa` (orders 015) +
  fee (`shipping_toman`), ETA and the full option snapshot (`delivery_json`: method, pricing, weight).
- **Migration** (catalog 018, vendor 005): the Phase 2b single rate (`rate_toman`, `free_over_toman`,
  ETA) becomes one flat method `default` ("ارسال توسط فروشنده", nationwide). Downgrade writes the first
  flat method back. Old API clients that still send `rate_toman` get the same mapping.
- **Out of scope**: province/city fee matrices, Post/Tipax APIs, پس‌کرایه (pay on delivery),
  per-product fees, platform fee caps, several parcels from one seller.

## 14. Phase 3a — commission, platform fees, payment hardening, compliance

Owner decisions (dev mode): commission on **item price only**; % per **category tree** (no sales tiers,
no per-seller override); platform **service fee = fixed amount per sub-order** for platform delivery
modes; fake gateway only (adapter contract kept clean); every number below is a **dev default (0 / off)**
until the owner sets it.

- **Commission rules** (catalog 019, `commission_rules`): one row per `(channel, node)` where node is the
  global default (both ids NULL), a category, or a subcategory; `rate_bp` = basis points (100 = 1٪,
  0…10000). Unique index on `(channel, COALESCE(category_id,0), COALESCE(subcategory_id,0))`.
  Resolution: subcategory rate → category rate → global default → 0. `channel` is `retail` now;
  `wholesale` is accepted already so Phase 2c can add its own rates without a migration.
  APIs: `GET /admin/commission-tree`, `PUT /admin/commission-rates` (`rate_bp: null` = delete → inherit),
  `GET /internal/commission-tree` (vendor panel), `POST /internal/checkout-rules` (orders).
- **Snapshot at checkout** (orders 016): every line stores `commission_rate_bp`, `commission_toman`
  (round half up per line), `commission_rule_id`; each sub-order stores `commission_toman`,
  `service_fee_toman` and `commission_json` (lines, scope, channel, `service_fee {basis:
  fixed_per_suborder, mode, fee_toman}`). Later rule/fee edits never change past orders. The
  platform's own sub-orders carry no commission and no fee. Catalog down → checkout fails closed (503).
- **Platform service fee**: commerce settings `platform_fees.platform_warehouse_toman` /
  `platform_fulfilment_toman` (admin → تنظیمات). Fixed per sub-order, independent of qty/price; shown
  to sellers (`GET /internal/platform-fees` via vendor `/commission-rates`), never to customers.
  Phase 3b books it as its own ledger line and payout-CSV column.
- **Restricted categories**: `categories.restricted`, `categories.max_qty_per_order` (PATCH
  `/admin/categories/{id}/sale-rules`); cap counts all products of the category per order → 422 `qty_cap`.
- **18+ confirmation**: commerce `compliance.age_confirm_required` (default `AGE_CONFIRM_DEFAULT`, off);
  checkout without `age_confirmed` → 422 `age_confirm_required`; `orders.age_confirmed_at` stored. ⚖ text.
- **Unpaid orders**: `payment_expires_at = now + UNPAID_ORDER_TTL_MINUTES` (60); the sweep worker cancels
  expired unpaid orders (no stock is held before payment, so nothing to release). `mark-paid` on a
  non-pending order → 409 `order_not_payable`.
- **Payments** (payments 002): `/pay` asks orders `/internal/orders/{id}/payable` (owner, expiry, paid),
  reuses an attempt for the same `idempotency_key` (unique per order, race-safe), stores `redirect_url`.
  `/callback` locks the payment row, is idempotent, verifies the amount (gateway amount and current order
  total), books duplicates / late payments as `paid_needs_refund` with an admin alert.
- **Daily reconciliation** (`reconciliation_runs`): per Tehran day, verified payments vs orders marked
  paid (`/internal/payments-recon`): payment without order, order without payment, amount mismatch,
  duplicates, needs refund. Background loop (advisory lock, one runner) + admin page «تطبیق پرداخت‌ها».

## 15. Phase 3b — seller ledger, payouts, refunds

**Flow.** The orders service stamps `orders.settlement_touched_at` on every change that can move money
after payment (order paid, sub-order status/delivery, return/refund — a SQLAlchemy `before_flush` hook,
so no call site can forget it) and exposes `GET /internal/settlement-feed?after=<iso|id>` (paid orders
only; the cursor never skips ties). The payments service polls it (`LEDGER_POLL_SEC`, Postgres advisory
lock so only one worker runs) and rebuilds the ledger of each touched order idempotently
(`services/payments/app/ledger.py`).

**Money model** (allocation of what the customer paid; `ledger_entries`, one row per `ref_key`):

| Case | Seller | Platform | Customer |
|---|---|---|---|
| Seller sub-order | + items − commission − fixed service fee (+ shipping if the seller delivers) | + commission + service fee (+ shipping if the platform delivers) | |
| Platform's own sub-order | | + items + shipping | |
| Order level | | + total − Σ items − Σ shipping (= VAT − discount + store shipping) | |
| Sub-order cancelled/rejected after payment | (no rows) | − its share of the order-level amount | + items + shipping + share (refund due) |
| Return refund R, seller/customer at fault (V = returned value, C = commission on it) | − min(R, V) + C | − C | + R |
| … part of R above V | charged to `cost_bearer` | or here | |
| Return refund, platform at fault | | − R | + R |

Commission is on the item price only (never shipping); the service fee is the fixed per-sub-order amount
snapshotted at checkout for `platform_warehouse` / `platform_fulfilment` (§14). Discounts are borne by
the platform. **Invariant (tested, and checked after every sync — an imbalance raises an admin alert):
Σ seller + Σ platform + Σ customer = amount paid.**

**Seller balance.** Seller rows are `pending` until `delivered_at + PAYABLE_AFTER_DAYS` (dev default 7 =
return window) with no open return on that sub-order, then `payable`. A payout batch moves payable rows to
`in_payout`; the bank reference per seller moves them to `paid`. Paid rows never change: a later
difference becomes an `adjustment` row (payable at once, may be negative and nets against the next payout).

**Payouts (manual, dev defaults).** Admin → «واریز به فروشندگان»: create a batch (every seller with a
payable balance > 0 and ≥ `MIN_PAYOUT_TOMAN`, dev 0) → download the CSV (UTF-8 BOM, CSV-injection guard;
IBAN, holder and shop name are read from the vendor stack's `/internal/payout-accounts` at export time,
decrypted there, never stored in payments, and every read is written to the vendor audit log) → enter
the bank reference per seller. Cancelling a draft batch returns its unpaid rows to payable. The CSV
breaks each amount into sales / commission / **fixed service fee** / shipping / refunds / adjustments.

**Refunds.** Customer refunds due (sub-order cancelled after payment; late or duplicate gateway payments
from §14 reconciliation) are listed in Admin → «بازپرداخت به مشتری» and marked done with a reference;
return refunds keep their existing flow in the returns page. The gateway stays the fake adapter (no
automatic refunds yet).

**Seller panel «مالی».** Balances (pending / payable / in payout / paid), account totals with commission
and the fixed service fee on separate lines, the masked payout IBAN, payouts with bank references and the
ledger rows (proxied by the vendor service `GET /finance` from payments `/internal/vendors/{id}/finance`).

**Config (dev defaults):** `PAYABLE_AFTER_DAYS=7`, `MIN_PAYOUT_TOMAN=0`, `LEDGER_AUTO=true`,
`LEDGER_POLL_SEC=60`, `PLATFORM_VENDOR_ID=1`, `VENDOR_SERVICE_URL` (payments → vendor stack),
`PAYMENTS_SERVICE_URL` (vendor → payments). Migrations: orders `017_settlement_feed`, payments `003`.
⚖ Settlement terms, payout timing and refund rules shown to sellers/customers need legal review.

## 16. Phase 2c-0 — UX foundation

The source files for shared styles and order status vocabulary are in `design/`.
After changing either, run `bash scripts/sync-design.sh` and commit the app-local
copies. The GitHub Actions design check verifies that each copy matches the
source and runs the Jalali date and shipment-summary tests. Each app builds
with its own copy.

The customer order detail derives its headline status from seller shipments and
uses the status map for its shipment steps and chips. Seller order chips use the
seller labels. Admin order pages keep their operational labels and use the
shared semantic colors where statuses overlap. The customer UI omits raw order history.

Catalog revision `020_platform_store` adds a default-off designation. The catalog
admin API updates it and records the actor, time and before/after values in the
catalog audit log. This is a display designation. Existing platform warehouse
identity and fee rules continue to use their Phase 3 source.

Footer trust badges require `enabled: true` on the corresponding
`site.trust_badges` entry. To display an accurate product claim across the
storefront, set the appropriate `site.product_trust_badges` property
(`warranty` or `fast_shipping`) to `true`. The defaults are off.

Customer login and registration share `/login`. Legacy entry points redirect
there and retain the safe return path. Available channels follow the existing
signup configuration. Login by SMS OTP is for verified existing accounts. The
current signup endpoint accepts a password before issuing its verification
code. A code-first registration flow and email OTP login require API work.

Run the browser checks against the dev stack with `playwright-core` available
to Node and `CHROMIUM_PATH` set to the local Chromium binary.

```sh
LOCAL_COMPOSE=1 node e2e/playwright/ux-foundation.mjs
RUN_AXE=1 LOCAL_COMPOSE=1 node e2e/playwright/ux-foundation.mjs
```

The axe run also needs `@axe-core/playwright`. Screens at 320, 360, 390 and 1280
pixels are exercised in light and dark. Admin chart, product and seller wizard
data are supplied by browser fixtures. The local API suites cover the persistent
catalog flag and audit log independently of those fixtures.

### Wholesale buyer profiles and seller decisions

Orders stores each buyer profile once and tracks its relationship with each seller by
`(profile_id, vendor_id)`. The seller panel reads an order-safe projection of the Orders
outbox and sends decisions back to Orders with the seller and actor taken from the authenticated
panel session. Admin can audit, block and unblock buyers. An emergency block applies across
sellers and leaves paid orders in place.

Configure matching `B2B_DOC_TYPES_JSON` in the core and seller stacks. Each document type needs a
`code` and `label_fa`. Set `platform_required` only for configured mandatory documents. Set
`B2B_BUSINESS_TYPES_JSON` in core using the same code and label fields. Set a positive
`B2B_DOC_MAX_MB` to allow document uploads into the private `orders_b2b_media` volume.
`B2B_DATA_KEY` is a private Fernet key. Keep it with the orders database backups so encrypted
identifiers stay recoverable. Uploads and identifiers are available through audited role-scoped
endpoints, and no document bytes or national identifiers are included in seller inbox events.

### Wholesale purchase and settlement

Catalog owns the offer sales channel, pack size, MOQ and price tiers. Public
Catalog responses leave approved-only wholesale tier prices out. Orders checks
access for the buyer and the specific seller and reads the seller's latest
wholesale settings before exposing a private price. A storefront preference
sets the catalogue and checkout channel. It grants no wholesale access.

Carts are unique per customer and channel. Wholesale cart quantities and prices
refer to packs. Checkout converts packs to retail units for stock and category
caps, then saves the approved pack and pricing data on the order lines.
Wholesale checkout uses current tier prices and rejects missing approval or
insufficient stock through the existing order validation flow.

Orders snapshots the commission and per-shipment service fee at checkout.
Wholesale settings inherit the retail service fee when no wholesale amount is
configured. The platform-store flag provides the fee exemption. Payments
consumes the immutable snapshot and carries the order channel to its ledger
and adjustments. Payout CSV lists the contributing channels for a transfer.
Merchant reconciliation continues to use the existing single bank transfer
per payout row.

### Seller scores and verified customer reviews

Orders derives each seller score from vendor sub-orders, returns and verified
reviews. Each wholesale shipment contributes once regardless of pack
quantity. A seller-owned order is excluded when current ownership data
identifies it. Shipment transitions record the first handover, preserve the
applicable due time for scoring and record cancellation fault separately.
Reviews are limited to the buyer of a delivered shipment within
`REVIEW_WINDOW_DAYS`. Star scores and comment approval have separate states.

The Orders worker marks and recomputes affected sellers, then publishes
versioned projections to Catalog and Vendor. Catalog serves the public
summary for storefront and seller history. Vendor serves the seller's own
details. The public summary shows a new-seller state until
`SELLER_SCORE_MIN_ORDERS` is met. `SELLER_SCORE_MIN_WINDOW` controls when the
calculation falls back from the recent window. The optional
`SELLER_SCORE_CONFIG_JSON` overrides the default scoring settings. Scores
do not modify checkout, settlement or the ranking of offers.

### Creator content and media

The creator service owns membership, drafts, editorial decisions and media metadata in a separate PostgreSQL database. The creator panel uses mobile verification before password selection. An authenticated email challenge in the panel unlocks application submission. A moderator approves the person and each article or video separately. Catalog projects approved content onto products and public author pages. The shop reads catalog for public metadata.

Run the optional Compose profile `creators` with `FEATURE_CREATORS=true`. Configure the creator domain and the separate database password. Upload sessions store checksummed fragment references on the private volume. The worker produces an MP4 and a WebP poster. Public media URLs resolve the currently approved revision and active author before serving that rendition. Raw files have no public media route.

Set S3 endpoint, region and bucket for S3-compatible path-style storage. The worker and creator API need the same credentials, supplied by a workload role or externally mounted credentials file. Run `python -m app.worker media-migrate --target s3` against the source configuration to copy objects, read back and verify the digest, and update the per-object backend. Set the default backend for new writes after verification. Inspect collection using `python -m app.worker media-gc --dry-run`.
