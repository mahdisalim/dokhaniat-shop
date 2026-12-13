# Wallet backup and isolated PITR

The backup scripts write new artifacts only. Automatic deletion of prior daily or weekly backups and automatic WAL retention have been disabled in the backup path. Monitor disk usage and plan retention separately; do not remove WAL needed by a retained base backup.

## Capacity and access

Choose a destination on persistent storage owned by the operator. Media volumes are mounted read-only in a temporary helper running as root inside the container; compressed output is written by the host shell as the operator. Root-squashed, encrypted, or otherwise inaccessible volumes can still fail: resolve their permissions before retrying. No volume permissions are changed.

Wallet base and WAL archives are compressed as a stream into a private work directory on the destination filesystem, not copied uncompressed into the host's `/tmp`. The script requires at least 1 GiB free there by default; `BACKUP_MIN_FREE_KB` can set a different minimum. This is only a floor, not a prediction of compressed size. The PostgreSQL container also needs enough free space for the temporary uncompressed base backup inside its filesystem. A full destination or read failure stops the backup; previous artifacts and WAL remain in place. Check capacity on both filesystems before starting.

After review and an authorized rollout, use the normal backup procedure on the VM. Inspect the new backup's `SHA256SUMS`; preserve the source archives. Never share environment files or credentials.

A WAL-only snapshot needs a **new empty directory**; it will refuse to replace an earlier snapshot:

```bash
mkdir -m 700 /path/on/persistent/storage/new-wal-snapshot
scripts/wallet-backup.sh --wal-only /path/on/persistent/storage/new-wal-snapshot
```

Pair the new WAL snapshot with its retained physical base. Do not mix backups from different PostgreSQL clusters. Keep the matching metadata and verify archives before attempting recovery.

## Target and WAL range

`base_backup_started_at` and `base_backup_finished_at` describe the base-backup operation. `restore_point_observed_before` and `restore_point_observed_after` are database-clock observations around creation of the named `wallet_backup` point; they are not exact record timestamps or a recoverable time range. `wal_archived_through` is a WAL segment name, not a time. A backup can recover to that named point when the required base and continuous WAL are present. A time later than the final replayable record can fail even if it is in the same second as the last record. PostgreSQL determines whether the requested point is reachable; missing or discontinuous WAL is another possible cause. A target failure alone does not establish that the backup is corrupt.

## Restore in isolation

Select an absolute, new empty directory on persistent storage with enough room for both extracted archives and the recovered data. Never choose a live database directory or a location within a live Compose volume; independently verify the resolved path, parent directories and mount mapping. The script checks the final target is empty but cannot prove isolation from production. It starts a temporary network-isolated PostgreSQL 16 container, promotes only after reaching the requested target, and stops it before returning.

```bash
scripts/restore-wallet-pitr.sh /path/to/wallet-base.tar.gz /path/to/wallet-wal.tar.gz 2026-12-13T10:26:30Z /path/to/new-empty-restore
```

An explicit offset such as `2026-12-13T13:56:30+03:30` is also accepted. To reach the backup's named point:

```bash
scripts/restore-wallet-pitr.sh /path/to/wallet-base.tar.gz /path/to/wallet-wal.tar.gz --name wallet_backup /path/to/new-empty-restore
```

If PostgreSQL reports that recovery ended before the target, retain all archives and the failure log; check for missing WAL, an unreachable future target, and a matching base. Inspect recovered contents only in a separate isolated container and obtain owner approval before any production action. A successful named-point recovery does not prove a later timestamp is recoverable.
