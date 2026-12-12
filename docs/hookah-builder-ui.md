# Hookah builder storefront (07-E)

The storefront flow lives at /hookah-builder and /hookah-builder/b/{share_code}.
The existing /builder flow and SavedPackage model are not changed.

The builder pages are protected by FEATURES.hookahBuilder, matching the API's
FEATURE_HOOKAH_BUILDER switch. Stages come from active BuilderSlot rows.
kind=product stages use the compatibility candidate API. The optional
kind=flavor_suggest stage uses the flavor-candidate API and does not receive
compatibility scoring. Product names, specifications, retail offers, prices,
and availability come from catalog data; the UI adds no product fixtures.

Customer drafts reuse HookahBuild with source=user. Authenticated drafts
are owned by the account subject. Guest drafts are owned by the UUID guest-cart
token and use the existing X-Guest-Token header. The API returns a new guest
token only when a guest draft is created without one; the storefront creates or
loads its normal Orders guest cart before creating or forking a draft.

Customer endpoints:

- POST /hookah-builder/builds: create an empty draft.
- GET /hookah-builder/builds/{share_code}: read an owned draft or an explicitly
  shared build.
- PATCH /hookah-builder/builds/{share_code}: auto-save title and slot choices.
- PATCH /hookah-builder/builds/{share_code}/share: enable or revoke its public
  link. Incomplete builds remain viewable as pending; a complete build that
  passes engine validation is published.
- POST /hookah-builder/builds/{share_code}/fork: create a private user-owned
  copy of a shared build or public ready set.
- GET /hookah-builder/ready-sets: list curated starts when the builder is
  enabled, independent of the standalone ready-set page switch.
- POST /hookah-builder/flavor-candidates: retrieve optional tobacco products
  from the active flavor-suggestion slot without compatibility scoring.

Owned components are stored as slot markers and do not enter engine validation,
the price total, or the cart. Shared customer builds do not appear in the
admin-curated ready-set list. Cart additions use the existing authenticated or
guest retail item endpoint one item at a time; the UI reports each result.
Neither add-to-cart nor the vendor plan reserves inventory.
