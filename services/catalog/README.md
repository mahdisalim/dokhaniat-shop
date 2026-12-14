# catalog service

Reference products (Model B), categories, typed product attributes, **vendors and offers**,
inventory ledger, site content, blog. Own database (`CATALOG_DATABASE_URL`).

## Marketplace (Phase 0) — `app/marketplace.py`

* `vendors`: Vendor #1 is the platform warehouse (`PLATFORM_VENDOR_ID/SLUG/NAME_FA`).
  Third-party vendors start `pending`; the super admin activates them.
* `offers`: one per (product, vendor). The platform offer mirrors the product's price/stock in
  Phase 0 (`mirrors_product`), so the inventory ledger is unchanged. Every new product gets a
  platform offer automatically.
* Buy box: `default_offer()`; the internal product payload carries `vendor_id` / `offer_id` for
  the orders service.

Routes: `GET /vendors`, `GET /vendors/{slug}`, `GET /products/{id}/offers` (public, no exact
stock), `GET /vendor/me` (vendor), `GET/POST /admin/vendors`, `PATCH /admin/vendors/{id}`,
`GET /admin/products/{id}/offers` (super admin), `GET /internal/products/{id}/offers`.

## Vertical-agnostic content

* `SITE_CONTENT_PATH` → site identity + category tree (e.g. `/content/verticals/tobacco/site.yaml`).
  The public `/site` response uses saved `site_content` with defaults; editing the seed file does not automatically replace an existing saved payload. Preserve and review administrator changes before updating individual fields.
* `PRODUCT_SCHEMA_PATH` → product types + typed attribute fields for the vertical
  (e.g. `/app/content/verticals/tobacco/product-schema.yaml`). Vertical attributes are data,
  never core columns. The product-type/field seed inserts missing definitions and can fill an
  existing type's missing category binding. This is separate from site/category content seeding.

Config: `DATABASE_URL`, `JWT_*`, `AUTH_SERVICE_URL`, `INTERNAL_API_TOKEN`, `MEDIA_ROOT`,
`BRAND_NAME_FA`, `BRAND_TAGLINE_FA`, `PLATFORM_VENDOR_*`, `SITE_CONTENT_PATH`, `PRODUCT_SCHEMA_PATH`.
Run: `./entrypoint.sh migrate` then `serve`. Tests: `pytest -q`.

## Compose, migrations, and operational notes

Compose service `catalog` listens on internal port `8000` and uses the `catalog` logical database on the core `postgres` service. `catalog-migrate` runs Alembic and content/schema seeds before the API starts. Normal site seeding can normalize an existing payload; `FORCE_CONTENT_SEED=1` can replace saved site content and prune category structures. Review `app/seed.py`, back up data and test on an isolated copy before running it. There is no host-published catalog port; public requests go through `gateway`, while internal service requests use `CATALOG_SERVICE_URL`.

Compose feature gates include `FEATURE_CREATORS=false` and `FEATURE_WHOLESALE=false`. The root `.env.example` and `docker-compose.yml` are the source of truth for the remaining environment names and defaults, including `SITE_CONTENT_PATH`, `PRODUCT_SCHEMA_PATH`, `BUILDER_RULES_PATH`, `ARTICLES_PATH`, media paths, and service URLs. Never treat `Product.price_toman` as the marketplace buy-box price; use the sellable offer summary. Back up the catalog database before migrations; see [ops/README.md](../../ops/README.md).

## Hookah fit data (PR 07-A)

`app/hookah_builder/` is separate from the smart-building package-builder under `app/builder/`. The tobacco product schema adds component types and fit fields; enum option lists start empty and the numeric depth field uses `mm`. The seed adds only interface and slot definitions. It does not create products, measurements, allowed values, compatibility rules, or product overrides.

All management routes require a super-admin access token and live under `/admin/hookah-builder/`: `interfaces`, `values`, `slots`, `rules`, `overrides`, `coverage`, and `pair-test`. The coverage report lists active products by slot and the missing interface fields. Pair resolution checks a product-pair override first, then an exact slot rule, and otherwise returns `unknown`. A `needs_adapter` result must come from an admin-managed rule or override; no adapter assumptions are seeded.

## Taste data (PR 07-B)

`app/taste/` stores the test dimensions, mappings from catalog spec values to taste tags, product-level tags, type-scoring/product-family rules, and JSON settings. Its insert-missing seed creates only the dimension keys. It leaves tag vocabularies, product tags, type mappings/scores, and settings empty for administrators to configure; no taste claims are attached to catalog products by seed.

All management routes require a super-admin access token under `/admin/taste/`: `dimensions`, `tag-maps`, `product-tags`, `type-rules`, `settings`, and `coverage`. The coverage report groups active, non-demo products by product type and summarizes mapped/manual tag coverage per dimension. Configure product-mapping rules for hookah tobacco and components, pipe and pipe tobacco, disposable pods/pod systems/mods/e-liquids, and cigarettes/cigars/cigarillos. Answer-score rules are separately configured by dimension and option.

For hard budget filtering, set the `budget_ranges` taste setting to a list such as `[ {"key":"under_100k","label_fa":"تا صد هزار تومان","min_toman":0,"max_toman":100000} ]` and give the matching budget question option the same `key`. Recommendations then use the current lowest in-stock retail offer and omit products outside that range or without a price. `/taste/me/recommendations` recalculates recommendations from saved answers so price and stock changes appear without requiring a new test. Shared prefilled questions remain visible with their saved answer so customers can review or change it.
