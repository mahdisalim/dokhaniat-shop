# Shop operations: backups and monitoring

## Daily backups (#15)
- `scripts/backup.sh` dumps the core databases (`pg_dump | gzip`) and the shop media volume into
  `backups/daily/<Tehran timestamp>/` with a `SHA256SUMS` file. Folders are `700`, files `600`.
- Vendor and creator databases are included when their stack/profile is present. Vendor KYC media, creator media, and B2B order media volumes are included when they exist. Missing optional databases and volumes are reported as skipped.
- `.env`, `.env.vendor`, and `VENDOR_DATA_KEY` are **never** copied into a backup.
- On Fridays the daily folder is also hard-linked into `backups/weekly/`.
- Retention is manual: `backup.sh` does not automatically delete prior daily or weekly folders. Monitor disk space and review retention separately.
- On success the script touches `backups/LAST_OK`. The monitor marks the backup stale after 26 h.
- When the Wallet profile runs, the same backup stores its logical dump, base backup and WAL archive, then touches `backups/WALLET_LAST_OK`. `check-shop.sh` checks that marker; optional `WALLET_BACKUP_MAX_H` in `ops/monitor/push.env` sets a separate freshness limit.
- The script does not establish a schedule. Verify scheduling, time zone and monitoring in the actual environment; none was checked for this documentation change.
- `scripts/restore.sh` drops and recreates core databases and clears the target media volume. It is destructive and does not restore all optional services. Test recovery in a separate isolated environment, verify its target, checksums and data before any production operation; see [the recovery notes](../docs/operations-current.md).

### Offsite copy (option, not enabled)
The backups still sit on the same disk as the shop. Simple options, in order of effort:
1. **Office desktop pull.** A Windows scheduled task on the office PC runs
   `scp -r <server>:/srv/marketplace/backups/daily C:\Backups\marketplace\` once a day.
   It needs only the SSH access that already exists. Copies arrive only when the PC is on.
2. **Archive server.** rsync `backups/daily` to the archive host over SSH with a key
   that can only write to its own folder.
3. **Encrypted cloud copy** (after the cloud move): `restic` or `rclone crypt` to object storage.

## Monitoring (#16): configuration example
The monitoring files are examples. Addresses, credentials, DNS, schedules, enabled notifications and live health must be checked in the target environment; none are established by this document. Do not copy credentials into documentation.
- Monitors (60 s):
  - The shop and admin frontends over the real LAN path (proxy-nginx, then the gateway).
  - The 4 API `/health` endpoints.
  - Postgres TCP and a Redis ping (on `shop_net`).
- Push monitor: schedule `check-shop.sh` with `*/5 8-23 * * *` Tehran time. It must not run between 00:00 and 08:00. It checks:
  - core shop containers, configured vendor containers, and creator containers when the `creators` profile is enabled are running and healthy, none has restarted since the last run,
    and the 4 one-shot `shop-*-migrate` containers exited 0;
  - disk on `/` is at most 85 %, and at least 10 % of RAM is free;
  - the daily backup is under 26 h old;
  - when `FEATURE_WALLET=true`, the Wallet database, API and worker are healthy, its migration succeeded, and its own backup marker is fresh;
  - the gateway logged no more than 20 responses ≥ 500 in the last 5 minutes.
  If no push arrives for 6 minutes, the monitor turns red.
- The example monitor is read-only. See `docs/wallet/w11-operations-reports.md` for Wallet recovery, cancellation and correction procedures; verify actual schedules and channels separately.
- Setup is idempotent: `kuma_setup.py` (uptime-kuma-api) creates the admin, the monitors,
  the push token (`push.env`, mode 600) and the status page.

## Containers and start-up (#28, #30)
- Optional Compose services remain off by default. Set `COMPOSE_PROFILES` in `.env` to a comma-separated list such as `club,creators,wallet`; leave it blank for the existing default stack. Maintenance jobs, backups, and monitoring must not run between 00:00 and 08:00 Tehran.
- All app containers run as non-root: the Python services as `app` (uid 1000, the same uid as the
  host deploy user, so `./secrets` stays writable), the Next.js frontends as `node`. The images ship only
  runtime dependencies (`requirements.txt`; pytest lives in `requirements-dev.txt`) and, for the
  frontends, only `.next/standalone`, `.next/static` and `public/`.
- Migrations are no longer run by every API start. Each service has a one-shot
  `<svc>-migrate` service (`alembic upgrade head`, plus the seed for auth and catalog). The API
  waits for it with `service_completed_successfully`, so `docker compose up -d` always migrates first.
  `RUN_MIGRATIONS=1` restores the old in-process behaviour for local dev.
- The quote-hold sweep (releases holds of expired/rejected/cancelled quotes) runs in
  `orders-worker` every 60 s (`QUOTE_SWEEP_INTERVAL_SEC`), with a heartbeat healthcheck.
  The orders API has `QUOTE_SWEEP_IN_API=0`, so scaling the API never sweeps twice.

## Pre-deploy gate

Run `scripts/predeploy-check.sh` from the repository root before each deployment. It checks the Python service tests, frontend type/build checks, and shell syntax; when Docker is available it renders the main gateway templates and runs `nginx -t` with both `FEATURE_WALLET=false` and `FEATURE_WALLET=true`. The Wallet upstream is the Compose service `wallet` on internal port `8000`. If Docker is unavailable, the gateway check is skipped and CI's gateway check is the available validation; record that limitation in the PR or deployment note.

Before a migration or image rollout, run the documented backup procedure. When the Wallet profile is enabled, include the volumes named by `WALLET_PGDATA_VOLUME` and `WALLET_WAL_ARCHIVE_VOLUME`; restore and recovery procedures are in `docs/wallet/`.
