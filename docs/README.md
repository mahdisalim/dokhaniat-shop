# Documentation index

This directory holds architecture notes, operations decisions, migration guides, and service runbooks. The repository code, `.env.example`, and Compose files remain the source of truth for current behavior and defaults.

## Main references

- [operations-current.md](operations-current.md): code-based operational inventory and verification limits.
- [documentation-review.md](documentation-review.md): scope of this review and unverified items.
- [architecture.md](architecture.md): architectural vision and historical phase plans; verify implementation against current code.
- [notifications.md](notifications.md): outbox, providers, templates, and delivery behavior.
- [ADR-guest-otp.md](ADR-guest-otp.md): guest and OTP decisions; `OTP_DEV_ECHO` is off by default, QA-only with an allowlist, and must remain off for real users.
- [CONTENT.md](CONTENT.md), [CONTENT-IMPORT.md](CONTENT-IMPORT.md): content structure and import workflow.
- [MIGRATION.md](MIGRATION.md): migration planning checklist, destructive restore warning and verification gaps.
- [wallet/](wallet/): Wallet feature, operations, backup, recovery, and review documentation.
- [club/](club/): Club setup and runbooks.

There is no Compose service, port, database, feature switch, or migration owned by this folder. For service-specific commands, see each service's `README.md`; for backups and deployment, see [ops/README.md](../ops/README.md).
