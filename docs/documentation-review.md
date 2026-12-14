# Documentation review boundaries

This review uses the repository code, example configuration and Compose definitions. It does not
establish what is installed, enabled, backed up or recoverable in any specific environment.

## Checked and corrected

- Root and service READMEs: delivery modes, optional services, logical databases, the fake payment
  adapter, Club activation and synchronous checkout calls.
- Vendor notification copy in the root README and historical architecture now distinguishes the
  in-app inbox from non-OTP SMS, which depends on its flag, provider and approved template.
- Content and operations: saved site content versus seed, risks of forced seed, manually managed
  retention, destructive restore scope and separately managed optional-service backups.
- `MIGRATION.md` is a planning checklist, not a verified cutover procedure. Historical architecture
  and Round 5 plans are labelled as such instead of being presented as current behavior.
- Panel, gateway, deployment, content and E2E READMEs were reviewed against their referenced paths
  and Compose configuration. Local command checks and any omissions are reported in the PR.
- The historical Club infrastructure and W3 Wallet guides are labelled as historical. The W11
  Wallet guide no longer asserts a fixed backup or monitoring schedule and warns that a restore
  target can still resolve into live storage. The Club mission smoke guide documents that `/status`
  may create and commit default settings, despite the script sending only GET requests.

## README inventory and scope

All 22 tracked `README.md` files were read for service identity, startup, delivery, backup and
recovery claims against the repository and example configuration, not against a deployed host:

- Root and operations: `README.md`, `ops/README.md`, `deploy/README.md`, `docs/README.md`.
- Applications: `frontend/README.md`, `admin-frontend/README.md`, `vendor-panel/README.md`,
  `creator-panel/README.md`, `gateway/README.md`, `vendor-gateway/README.md`.
- Services: `services/auth/README.md`, `services/catalog/README.md`,
  `services/orders/README.md`, `services/payments/README.md`, `services/vendor/README.md`,
  `services/creator/README.md`, `services/notifications/README.md`, `services/club/README.md`,
  `services/wallet/README.md`.
- Data and QA: `content/README.md`, `shared/data/README.md`, `e2e/README.md`.

This is a focused review, not proof that every endpoint, feature, command or claim in these files
was executed. In particular, Catalog's normal content seed can normalize saved site data, and the
forced seed can replace it or prune categories; its README now states those side effects explicitly.
The E2E scripts create data and must target disposable infrastructure. Commands in deployment and
backup guides were read, not executed against the VM.

## Historical and partially reviewed documents

These phase/design references were not audited claim by claim: `architecture.md`,
`ROUND5-DEFAULTS.md`, `ADR-guest-otp.md`, `club/02-design-ux.md`, `club/03-infrastructure.md`,
`club/tasks.md`, and Wallet phase notes `wallet/w4-vendor-deposits.md`,
`wallet/w5-customer-topup.md`, `wallet/w6-gifts.md`, `wallet/w7-order-payments.md`. They may
describe a design, decision or older phase rather than current deployed behavior.

These operational/content documents received targeted checks, but no complete command-by-command
or recovery rehearsal: `MIGRATION.md`, `CONTENT.md`, `CONTENT-IMPORT.md`, `notifications.md`,
`wallet-backup-pitr-ops.md`, `wallet/backup-restore.md`, `wallet/w3-runbook.md`,
`wallet/w11-operations-reports.md`, `club/runbooks/missions.md`, `hookah-builder-ui.md`,
`hookah-builder-engine.md`, and `07-hookah-ready-sets.md`. Validate each applicable instruction
against the selected release, service settings and an isolated environment before operational use.
`services/auth/content/terms.md` is existing application content, not an operations runbook; its
legal validity and activation were not evaluated or changed in this documentation PR.

## Not verified

- The live VM's values, schedules, host routing, DNS/TLS, provider accounts, backup inventory,
  backup integrity, disaster recovery and all optional-service data and media coverage.
- A complete restore or migration rehearsal across every service; these require an isolated target
  and a separately verified backup. No backup or restore was performed in this review.
- Every claim in historical phase plans, Wallet and Club runbooks, or old migration notes. Check
  current code and scripts before following them; do not treat historical plans as deployed state.
- End-to-end execution of every documented command. Syntax checks do not prove environment setup,
  external dependencies or recovery will succeed.
