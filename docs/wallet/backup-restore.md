# Wallet backup and point-in-time restore

The wallet PostgreSQL database has its own data volume and WAL archive volume. Keep both in the same backup set:

- `wallet.sql.gz` is a logical dump for table-level or simple full-database restores.
- `wallet-base.tar.gz` is a physical base backup.
- `wallet-wal.tar.gz` contains archived WAL segments needed to replay changes after that base backup.
- `wallet-backup-metadata.txt` records the UTC interval and last archived WAL segment.

The normal `scripts/backup.sh` reads `CONTAINER_PREFIX` from the repository `.env`. When `<prefix>-wallet-postgres` is running, it calls `scripts/wallet-backup.sh` and stores those files under that day's backup directory. With the wallet profile off, the wallet backup is skipped. The archive is also included in the daily `SHA256SUMS`.

For a restore test requiring later WAL, run `scripts/wallet-backup.sh --wal-only <new-empty-directory>`. This creates a separate WAL snapshot and metadata without replacing the original artifacts. Pair it only with a base from the same PostgreSQL cluster; preserve and verify both. See [the operations guide](../wallet-backup-pitr-ops.md) for capacity and safe restore details.

## Enable the wallet database profile

The profile is separate from application feature flags. To start the database and service containers for an explicitly enabled environment:

```sh
docker compose --profile wallet up -d wallet-postgres
docker compose --profile wallet run --rm wallet-migrate
docker compose --profile wallet up -d wallet wallet-worker
```

`FEATURE_WALLET` and every wallet business feature flag default to `false`. The gateway returns 404 for wallet routes while `FEATURE_WALLET=false`; `/api/wallet/internal/` is always hidden from public requests. The public `/health` endpoint on the service checks its database connection.

## Point-in-time restore

Restore into a new, empty absolute directory outside every live database and Compose volume. The
script mounts the directory supplied by the operator and refuses a non-empty final target; it does
not establish that the chosen path or its parent directories are isolated from production. Verify
the resolved location and mount mapping before running it. Its temporary PostgreSQL container uses
`--network none`.

```sh
scripts/restore-wallet-pitr.sh \
  backups/daily/20261211-020000/wallet-base.tar.gz \
  backups/daily/20261211-020000/wallet-wal.tar.gz \
  "2026-12-11T02:15:00.000000Z" \
  /srv/restore/wallet-20261211T021500Z
```

Choose a timezone-qualified ISO-8601 timestamp known to be covered by continuous archived WAL. The base-backup timestamps and WAL segment filename do not prove the latest recoverable time. PostgreSQL replays archived WAL to the requested point and stops only if that point is reached. The restored data directory is `/srv/restore/wallet-20261211T021500Z/data`; inspect it by starting a separate temporary PostgreSQL instance against that directory, then validate the expected balances and entries before any operational use. Never point the restore target at a live Compose volume.

## Verification

GitHub Actions runs `scripts/test-wallet-pitr-restore.sh` against a disposable PostgreSQL 16 container. The check creates a real base backup, adds rows on each side of a chosen timestamp, archives WAL, restores to that timestamp in an empty directory, starts the restored database, and verifies that the earlier row exists while the later row does not.

Backup no longer invokes WAL cleanup or automatically deletes prior daily or weekly backups, even if `WALLET_WAL_RETENTION_ENABLED` is set. Monitor storage. Any separate retention operation requires its own review, including the WAL needed by every retained base backup.

A retention preview is available with `scripts/wallet-backup.sh --dry-run <existing-backup-directory>` or `scripts/wallet-wal-retention.sh --dry-run <wallet-postgres-container> <current-backup-directory>`. The preview requires `WALLET_WAL_RETENTION_ENABLED=true`; otherwise it reports that retention is disabled. Preview does not delete WAL.
