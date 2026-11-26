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
* `PRODUCT_SCHEMA_PATH` → product types + typed attribute fields for the vertical
  (e.g. `/app/content/verticals/tobacco/product-schema.yaml`). Vertical attributes are data,
  never core columns. Seeding is insert-missing only.

Config: `DATABASE_URL`, `JWT_*`, `AUTH_SERVICE_URL`, `INTERNAL_API_TOKEN`, `MEDIA_ROOT`,
`BRAND_NAME_FA`, `BRAND_TAGLINE_FA`, `PLATFORM_VENDOR_*`, `SITE_CONTENT_PATH`, `PRODUCT_SCHEMA_PATH`.
Run: `./entrypoint.sh migrate` then `serve`. Tests: `pytest -q`.
