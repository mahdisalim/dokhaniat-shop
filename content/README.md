# Content packages

This directory contains white-label site configuration, vertical content, and starter structures consumed by the storefront and catalog service. It is data, not a running service.

## Paths and configuration

The root `docker-compose.yml` maps `SITE_CONTENT_PATH`, `PRODUCT_SCHEMA_PATH`, `ARTICLES_PATH`, and `BUILDER_RULES_PATH`. The default site package is under `content/verticals/tobacco/`; the catalog product schema currently lives under `services/catalog/content/verticals/tobacco/product-schema.yaml`. Check `.env.example`, Compose, and the actual consumer before changing a path.

## Seed and editing rules

Ordinary seeding and forced seeding have different effects. Existing saved site content can take precedence over a file, while `FORCE_CONTENT_SEED=1` can replace or remove catalog structures; do not assume every seed preserves administrator edits. Read [docs/CONTENT.md](../docs/CONTENT.md), inspect the current seed implementation and test on an isolated copy before any change. Do not put demo products, sample inventory, fake offers, or fixed product specifications into a seed package. Administrators own product values, label mappings, and business rules.

There is no Compose service, port, database, or migration in this directory. Catalog migrations and content seeding are run by `catalog-migrate`; back up the catalog database before schema migrations. See [services/catalog/README.md](../services/catalog/README.md) and [docs/README.md](../docs/README.md).
