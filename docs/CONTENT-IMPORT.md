# Catalog content import — per-product checklist

Template CSV: `content/templates/catalog-import.csv`  
CLI: `python scripts/import_catalog.py --csv … [--dry-run] [--images …]`  
Admin UI: `/import` (preview + commit). Excel: export sheet as CSV UTF-8 (BOM ok).

`clear-demo` (`POST /catalog/admin/clear-demo`) still deletes only `is_demo=true` rows and does **not** wipe builder rules or projects.

## Required storefront fields

| Field | Admin form | CSV column | Notes |
|-------|------------|------------|-------|
| SKU | create | `sku` | unique |
| Name FA | info tab | `name_fa` | |
| Description | info | `description_fa` | |
| Price | price tab | `price_toman` | integer Toman |
| Stock | price | `stock` | |
| Section / subsection (primary) | «بخش‌ها» tab | `category_slug`, `subcategory_slug` | must be one of the slugs below; unknown slugs are auto-created (avoid) |
| Extra subsections | «بخش‌ها» tab (checkboxes) | `extra_subcategory_slugs` | optional, `a\|b` or comma; product also appears there (max 12) |
| Image | images tab | `image_path` / zip by sku | |
| Specs | specs | `specs` (`k=v\|k2=v2` or JSON) | |
| Guide | info | `guide_fa` | optional |
| Active | info | — | default true on import |

## Sections & subsections (round 6)

The shop has exactly four sections. Use these slugs in `category_slug` / `subcategory_slug`:

| Section (`category_slug`) | Subsections (`subcategory_slug`) |
|---|---|
| `smart-building` ساختمان هوشمند | `bms`, `smart-home`, `hotel-grms`, `switches-panels`, `control-modules`, `energy-management`, `security-access`, `special-solutions` |
| `smart-lock` دستگیره هوشمند | *(no visible subsections)* — use `smart-lock-all` or leave `subcategory_slug` empty (→ hidden `smart-lock-default` container) |
| `industrial` هوشمندسازی صنعتی | `env-monitoring`, `rtls`, `asset-tracking`, `industrial-software`, `industrial-projects` (projects page — do not put products here) |
| `solar` نیروگاه خورشیدی | `solar-hybrid`, `solar-commercial`, `solar-residential` |

* There is **no** standalone «آینه هوشمند» category any more. Smart-mirror products (`MIRROR-*`) belong to `smart-building` › `special-solutions`; the interactive demo stays at `/demo/smart-mirror`.
* A section without subsections stores its products in a hidden container subsection (`is_default=true`). Importing with an empty `subcategory_slug` creates/uses `<category_slug>-default`; it never appears in menus, filters or URLs.
* `extra_subcategory_slugs` links a product to more subsections (many-to-many, `product_subcategory_links`). Typical use: a smart-home device whose primary is `control-modules` and extra is `smart-home`, so it shows on the «خانه هوشمند» page and can be chosen by «خانهٔ هوشمند من».
* «خانهٔ هوشمند من» only picks builder-tagged products whose primary or extra subsection is in `source_subcategory_slugs` (`content/builder-rules.yaml`, default: `smart-home`, `switches-panels`, `control-modules`, `security-access`, `special-solutions`).
* Section/subsection texts (tagline, description, applications, benefits, image, icon, order, show/hide, consult form type) are edited in admin → «بخش‌ها و زیربخش‌ها». Projects are linked to sections in admin → «پروژه‌ها» → «بخش‌ها».
* No fake products or projects: empty subsections show an empty state with a consultation CTA.

## SEO

| Field | Admin | CSV |
|-------|-------|-----|
| slug | SEO tab | `slug` |
| meta_title_fa | SEO | `meta_title_fa` |
| meta_description_fa | SEO | `meta_description_fa` |

## Builder engine tags (A*)

Without `builder_enabled=true` the product stays storefront-only and is ignored by `/builder/recommend`.

| Field | Admin (builder tab) | CSV | Example |
|-------|---------------------|-----|---------|
| builder_enabled | checkbox | `builder_enabled` | `true` |
| builder_needs | JSON / list | `builder_needs` | `lighting\|mirror` |
| builder_rooms | JSON | `builder_rooms` | empty = all rooms |
| builder_qty_rule | text | `builder_qty_rule` | `per_room` / `once` / `fixed:1` / `per_N_sqm:20` |
| builder_prereq_skus | JSON | `builder_prereq_skus` | hub SKUs |
| builder_supports_wired | checkbox | `builder_supports_wired` | |
| builder_supports_wireless | checkbox | `builder_supports_wireless` | |
| builder_tier | select | `builder_tier` | `economy`/`standard`/`pro` |
| builder_alt_skus | JSON | `builder_alt_skus` | swap candidates |
| builder_why_template_fa | text | `builder_why_template_fa` | `{room}` `{need}` |
| builder_priority_tags | JSON | `builder_priority_tags` | `security\|comfort` |
| low_stock_threshold | price tab | `low_stock_threshold` | default `5` |

Pipe `|` or comma separators in CSV list columns are accepted; JSON arrays also work.

## Operational notes

1. Enter products one-by-one in admin **or** batch via CSV/Excel→CSV.
2. After tagging ≥ engine `min_products_for_run`, builder wizard works; with few products the API returns `status=insufficient` and a clear Persian message (no random picks).
3. Gallery reorder: product edit → Images (drag-drop).
4. Projects before/after: admin `/projects`; link each real project to its sections/subsections there (the «seed placeholders» button still exists but should not be used for real content).
5. View tracking: storefront PDP posts `/catalog/products/{id}/view` for reports.

## Defaults (see also `docs/ROUND5-DEFAULTS.md`)

Budget presets `<50M` / `50–150M` / `150–400M` / `>400M` + slider; tiers اقتصادی/استاندارد/حرفه‌ای; guest cart yes / guest checkout no; ready homes prefer wireless but allow wired.
