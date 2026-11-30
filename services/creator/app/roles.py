"""Marketplace roles (Phase 0).

Each microservice keeps its own copy of this tiny module on purpose: services share no
runtime code or database, only the JWT contract (``role`` claim). Keep the copies identical.

* super_admin     - platform operator (was ``admin`` in the single-vendor shop)
* vendor          - seller; owns Offers / VendorOrders in catalog / orders (Phase 1 panel)
* content_creator - writes approved product content (Phase 4 stub)
* customer        - buyer

``admin`` is a legacy alias of ``super_admin`` so tokens minted before the role migration
keep working until they expire. New tokens never carry ``admin``.
"""

SUPER_ADMIN = "super_admin"
VENDOR = "vendor"
CONTENT_CREATOR = "content_creator"
CUSTOMER = "customer"
LEGACY_ADMIN = "admin"

ALL_ROLES = (SUPER_ADMIN, VENDOR, CONTENT_CREATOR, CUSTOMER)
SUPER_ADMIN_ROLES = frozenset({SUPER_ADMIN, LEGACY_ADMIN})


def normalize_role(role: str | None) -> str:
    r = (role or "").strip().lower()
    if r == LEGACY_ADMIN:
        return SUPER_ADMIN
    return r if r in ALL_ROLES else CUSTOMER


def is_super_admin(role: str | None) -> bool:
    return (role or "").strip().lower() in SUPER_ADMIN_ROLES


def is_vendor(role: str | None) -> bool:
    return (role or "").strip().lower() == VENDOR
