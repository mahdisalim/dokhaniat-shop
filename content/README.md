# Content packages

This directory contains white-label site configuration, vertical content, and starter structures consumed by the storefront and catalog service. It is data, not a running service.

## Paths and configuration

The root `docker-compose.yml` maps `SITE_CONTENT_PATH`, `PRODUCT_SCHEMA_PATH`, `ARTICLES_PATH`, and `BUILDER_RULES_PATH`. The default site package is under `content/verticals/tobacco/`; the catalog product schema currently lives under `services/catalog/content/verticals/tobacco/product-schema.yaml`. Check `.env.example`, Compose, and the actual consumer before changing a path.

## Seed and editing rules

Content seeds are designed to insert missing definitions without overwriting administrator edits. Do not put demo products, sample inventory, fake offers, or fixed product specifications into a seed package. Add only structure and keys when a feature requires them; administrators own product values, label mappings, and business rules.

There is no Compose service, port, database, or migration in this directory. Catalog migrations and content seeding are run by `catalog-migrate`; back up the catalog database before schema migrations. See [services/catalog/README.md](../services/catalog/README.md) and [docs/README.md](../docs/README.md).
