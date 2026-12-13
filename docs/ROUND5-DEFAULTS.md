# Round 5 — locked defaults (editable later via admin/config)

Historical decisions recorded on 2026-11-05; this is not a source of current defaults,
implementation status, migration heads or production configuration. Confirm each value
against the current code, sample configuration and migrations before relying on it.
See [operations-current.md](operations-current.md) for a current-code inventory.

| Key | Default |
|-----|---------|
| Budget presets (Toman) | `<50M`, `50–150M`, `150–400M`, `>400M` + free slider |
| Slider range | min `10_000_000`, max `800_000_000`, step `5_000_000` |
| Rooms/needs | current `content/builder-rules.yaml` **+** `entrance`, `yard` |
| Consultation | lead with status workflow (`new→in_progress→done|cancelled`); admin may convert to order |
| Guest checkout | **not allowed**; guest cart yes; login/OTP required at checkout |
| SMS provider | `DevLog` default; pluggable `SmsProvider`; Kavenegar + SMS.ir adapters stubbed via `SMS_PROVIDER` env |
| Tier names (FA) | اقتصادی / استاندارد / حرفه‌ای (`economy` / `standard` / `pro`) |
| Building `ready` | prefer **wireless**, wired still allowed (fallback warning) |
| Package share URL | `/builder/p/<short-id>` |
| Low-stock threshold | global default **5** (overridable per-product later) |
| Implement priority | **Builder → Admin → Storefront/OTP** |

## Migration lock (X1)

| Service | Next revision | Notes |
|---------|---------------|-------|
| catalog | `004_builder_rules` then `005_product_builder_seo` | after `003_reviews` |
| orders | `003_guest_packages_consult` | after `002` |
| auth | `002_phone_otp` | after `001` |

Do not reuse these revision IDs in parallel workers.
