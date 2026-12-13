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

## Not verified

- The live VM's values, schedules, host routing, DNS/TLS, provider accounts, backup inventory,
  backup integrity, disaster recovery and all optional-service data and media coverage.
- A complete restore or migration rehearsal across every service; these require an isolated target
  and a separately verified backup. No backup or restore was performed in this review.
- Every claim in historical phase plans, Wallet and Club runbooks, or old migration notes. Check
  current code and scripts before following them; do not treat historical plans as deployed state.
- End-to-end execution of every documented command. Syntax checks do not prove environment setup,
  external dependencies or recovery will succeed.
