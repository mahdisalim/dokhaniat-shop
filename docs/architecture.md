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
* **Vendors choose how they deliver** (unlike Digikala): exactly three fulfillment modes —
  platform shipping, own (vendor) shipping, in-person pickup. Responsibility transfer and the
  returns path depend on the mode (section 6).
* **Wholesale is a business model, not a delivery mode:** a vendor sells retail, wholesale or both;
  wholesale offers carry a minimum order quantity and quantity price tiers, optionally visible only
  to B2B customers (section 6b). Any wholesale order is still delivered by one of the three modes.
* **True microservices**, deployable on ~10 hosts that may not share a network (section 4).
* **White-label:** a new vertical = config + seed/content pack + theme (section 9).

## 2. Phased roadmap

| Phase | Scope | Status |
|---|---|---|
| **0** | Architecture doc; roles (`super_admin/vendor/content_creator/customer`); `vendors` + `offers` (Model B), Vendor #1 + migration of existing products; `vendor_orders` sub-order schema + split at checkout; Tobacco Lounge theme; white-label config (brand, domains, names, theme, vertical packs); multi-host-ready config | **this PR** |
| 1 | MVP marketplace: vendor signup + super-admin approval, vendor panel (own offers, own sub-orders, status/tracking), buy box + "other sellers" on product page, cart lines bound to `offer_id`, per-vendor stock/reservations on offers, per-sub-order lifecycle, per-vendor shipping fee, fulfillment mode chosen per sub-order, simple commission rate | next |
| 2 | Pricing & wholesale (§6b): quantity price tiers, wholesale-only offers, B2B customer type, wholesale price lists; shipping zones per vendor, pickup locations | |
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
| Customer type (B2C / B2B) | auth profile `customer_type` + business details (shop licence, tax id), approved by super admin | Phase 2 |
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
