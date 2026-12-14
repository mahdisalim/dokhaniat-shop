# Moving an installation: planning and recovery

This is a planning checklist, not a verified migration procedure. The target environment,
its backup coverage, service profiles, versions and restoration must be assessed separately.
Do not run a restore or content seed against live data based solely on this document.

1. Inventory the actual installation: Compose files and profiles, database and media volumes,
   host proxy and network bindings, application version and migrations. Compare these with the
   target environment. Do not copy secret values into reports or the repository.
2. Before changing anything, take and verify an appropriate backup using the procedures in
   [operations-current.md](operations-current.md) and [ops/README.md](../ops/README.md).
   The standard backup and restore do not automatically cover every optional service.
   Securely handle configuration and encryption keys through the operator's approved process.
3. Rehearse recovery into a separate isolated environment with explicitly verified targets.
   `scripts/restore.sh` drops and recreates core databases and clears its target media volume.
   Wallet has separate recovery instructions in [wallet/backup-restore.md](wallet/backup-restore.md).
   Validate checksums, completeness, service versions and recovered data before any production use.
4. Plan host proxy, TLS, names, storage and frontend build configuration from the actual
   environment and [deploy/README.md](../deploy/README.md). `deploy/proxy-vhost.conf.example`
   is an example, not proof of the active proxy.
5. Document and independently approve any production cutover and recovery procedure. No restore,
   backup, migration, DNS change or deployment was executed while editing this document.

## Historical content migrations

Earlier development guidance mentioned forcing content seeding. A forced seed can overwrite or
remove existing catalog structures. It is not a general upgrade step. Review the current code,
target content and [CONTENT.md](CONTENT.md), preserve administrator edits, take a verified backup
and test on an isolated copy before proposing any targeted migration.

A complete cross-service restoration drill, optional-service coverage, host network and the current
installation's backup schedule were not verified in this documentation review.
