# Wallet backup and point-in-time restore

The wallet PostgreSQL database has its own data volume and WAL archive volume. Keep both in the same backup set:

- `wallet.sql.gz` is a logical dump for table-level or simple full-database restores.
- `wallet-base.tar.gz` is a physical base backup.
- `wallet-wal.tar.gz` contains archived WAL segments needed to replay changes after that base backup.
- `wallet-backup-metadata.txt` records the UTC interval and last archived WAL segment.

The normal `scripts/backup.sh` reads `CONTAINER_PREFIX` from the repository `.env`. When `<prefix>-wallet-postgres` is running, it calls `scripts/wallet-backup.sh` and stores those files under that day's backup directory. With the wallet profile off, the wallet backup is skipped. The archive is also included in the daily `SHA256SUMS`.

For a backup set that is still being prepared for a restore test, `scripts/wallet-backup.sh --wal-only <backup-directory>` refreshes `wallet-wal.tar.gz` from the running archive, updates `wal_archived_through`, and recalculates `SHA256SUMS` when present. It does not replace the base backup. Keep the matching base backup and WAL archive together; a refreshed archive can contain more WAL than the original snapshot.

## Enable the wallet database profile

The profile is separate from application feature flags. To start the database and service containers for an explicitly enabled environment:

```sh
docker compose --profile wallet up -d wallet-postgres
docker compose --profile wallet run --rm wallet-migrate
docker compose --profile wallet up -d wallet wallet-worker
```

`FEATURE_WALLET` and every wallet business feature flag default to `false`. The gateway returns 404 for wallet routes while `FEATURE_WALLET=false`; `/api/wallet/internal/` is always hidden from public requests. The public `/health` endpoint on the service checks its database connection.

## Point-in-time restore

Restore into a new, empty absolute directory. This script never mounts a production volume and refuses a non-empty target. Its temporary PostgreSQL container uses `--network none`.

```sh
scripts/restore-wallet-pitr.sh \
  backups/daily/20261211-020000/wallet-base.tar.gz \
  backups/daily/20261211-020000/wallet-wal.tar.gz \
  "2026-12-11T02:15:00.000000Z" \
  /srv/restore/wallet-20261211T021500Z
```

Choose a timezone-qualified ISO-8601 timestamp later than `base_backup_finished_at` in the matching metadata file. PostgreSQL replays archived WAL to that point and stops. The restored data directory is `/srv/restore/wallet-20261211T021500Z/data`; inspect it by starting a separate temporary PostgreSQL instance against that directory, then validate the expected balances and entries before any operational use. Never point the restore target at a live Compose volume.

## Verification

GitHub Actions runs `scripts/test-wallet-pitr-restore.sh` against a disposable PostgreSQL 16 container. The check creates a real base backup, adds rows on each side of a chosen timestamp, archives WAL, restores to that timestamp in an empty directory, starts the restored database, and verifies that the earlier row exists while the later row does not.

WAL cleanup is disabled by default with `WALLET_WAL_RETENTION_ENABLED=false`. When enabled, a successful full wallet backup checks every retained daily and weekly base backup, reads its PostgreSQL `backup_label`, and asks `pg_archivecleanup` inside `wallet-postgres` to remove only segments before the start segment required by the oldest retained base backup. If metadata or a start segment cannot be read, cleanup is skipped. The new backup and its WAL snapshot are written before cleanup runs.

Preview cleanup without deleting WAL by running `scripts/wallet-backup.sh --dry-run <existing-backup-directory>` or `scripts/wallet-wal-retention.sh --dry-run <wallet-postgres-container> <current-backup-directory>`. The script still requires `WALLET_WAL_RETENTION_ENABLED=true`; otherwise it reports that cleanup is disabled. Schedule backup and cleanup after 08:00 and before 00:00 Tehran; the normal daily backup remains at 14:00 Tehran.
