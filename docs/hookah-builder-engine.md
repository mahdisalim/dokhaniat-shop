# Hookah builder engine

The catalog service exposes the builder engine only when `FEATURE_HOOKAH_BUILDER=true`. The storefront flag `NEXT_PUBLIC_FEATURE_HOOKAH_BUILDER` is built from the same setting. Both default to off.

## Public endpoints

- `GET /hookah-builder/slots` returns the active, admin-configured product slots in display order.
- `POST /hookah-builder/candidates` accepts a slot, selected build items, specification filters, and `only_compatible`; it returns active products of that slot's configured type with retail offers and pair compatibility results.
- `POST /hookah-builder/validate` checks selected slots, active products, retail offer availability, requested quantities, required-slot coverage, and pair compatibility. Unavailable selections include compatible in-stock substitutes when available.
- `POST /hookah-builder/vendor-plan` accepts `mode=cheapest` or `mode=fewest_shipments`. The latter uses a deterministic greedy vendor-coverage heuristic, then prefers a lower subtotal and vendor id to break ties.
- `GET /hookah-builder/compatible-with/{product_id}` returns compatible candidates for the other configured product slots.
- `POST /hookah-builder/cart-check` performs the same read-only checks for cart lines.

Prices and stock are resolved from active retail offers. Wholesale-only offers are excluded. These APIs do not reserve or change inventory; the Orders service remains responsible for checkout and reservation.

## Admin publication policy

`GET` and `PATCH /admin/hookah-builder/settings` require an admin token. Settings are stored in the additive `hookah_builder_settings` migration. Defaults are `unknown_policy=allow_with_warning` and `min_slot_coverage_for_publish=100`. Pair compatibility applies only when slots share an active interface or have an explicit rule. Unrelated pairs are reported as `not_applicable`. Compatibility outcomes are warnings and do not block publication; candidate filtering hides only explicitly incompatible products. Required-slot coverage remains admin-configurable from 0 to 100 percent.
