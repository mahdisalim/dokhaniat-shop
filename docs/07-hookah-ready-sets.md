# Hookah ready sets

Hookah ready sets are admin-curated combinations stored in the Catalog database in `hookah_build`. A set stores its share code, title, slot keys, product IDs, retail offer IDs, quantities, a price snapshot, publication state, and optional owner references for later user and creator flows.

## Feature switch

The feature is off by default. Set `FEATURE_HOOKAH_READY_SETS=true` in the deployment environment and build the storefront with the same value to enable the public list and cart endpoints. Admin CRUD remains available while the public feature is off.

## API

- `GET /admin/hookah-builder/sets` lists sets for admins.
- `POST /admin/hookah-builder/sets` creates a draft or published set. Each slot must refer to an active product slot and an active retail offer.
- `PATCH /admin/hookah-builder/sets/{id}` updates its title, contents, or publication state.
- `GET /hookah-ready-sets` and `GET /hookah-ready-sets/{share_code}` expose only public published sets.
- `GET /internal/hookah-ready-sets/{share_code}` is restricted to service-to-service requests.
- `POST /hookah-ready-sets/{share_code}/cart` and `POST /guest/hookah-ready-sets/{share_code}/cart` add each line through the existing retail cart validation and report each line's result.

Price snapshots are calculated from the selected retail offers, never `Product.price_toman`. Cart insertion checks live offer price and stock; it does not reserve inventory. No product examples or compatibility values are seeded.
