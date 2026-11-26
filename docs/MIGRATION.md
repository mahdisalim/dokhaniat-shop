# Migration guide — moving I-sense Shop to a new host

The stack is self-contained. To move:

1. **Backup on old host**
   ```bash
   cd /srv/isense-shop
   ./scripts/backup.sh
   # copy backups/<stamp> and .env (securely) to the new host
   ```

2. **Prepare new host**
   - Docker + Compose
   - Create external network used by your edge proxy (or rename `proxy_net` in compose)
   - Clone this repo to the deploy path (default `/srv/isense-shop`)
   - Place `.env` (or regenerate with `scripts/deploy-generate-env.sh` and restore DB passwords to match the dump)
   - Copy `secrets/ADMIN_CREDENTIALS.txt` with mode `600` if you want the same admin password; otherwise delete it and set `ADMIN_PASSWORD` before first boot (seed skips if admin already exists in DB)

3. **Restore**
   ```bash
   docker compose up -d postgres
   # wait healthy
   ./scripts/restore.sh ./backups/<stamp>
   docker compose up -d --build
   ```

4. **Edge proxy / DNS**
   - Point the public or LAN hostname at the new host
   - Install `deploy/shop.isense.lan.conf` (rename server_name) into the host proxy
   - Update `PUBLIC_BASE_URL` and rebuild frontend if the public URL changed:
     ```bash
     # edit .env PUBLIC_BASE_URL=…
     docker compose up -d --build frontend gateway
     ```

5. **Verify**
   ```bash
   ./scripts/smoke.sh https://new-host.example
   ```

## What is portable vs host-specific

| Portable (in repo) | Host-specific |
|--------------------|---------------|
| All service code, compose, Alembic | `.env` secrets |
| Gateway nginx path routing | Host proxy vhost + TLS |
| Backup/restore scripts | AdGuard / DNS rewrites |
| Fake payment adapter | Real payment merchant IDs |

## Changing the compose project name / paths

Set `COMPOSE_PROJECT_NAME` and volume names carefully before first `up`. Renaming after data exists requires `docker volume` migrate steps—prefer keeping the name stable.

## Round 6 schema/content upgrade (sections)

Migrations: catalog `007_sections_content_links` (after `006_images_views_audit_projects`), orders `005_consult_project_type` (backfills `project_type=smart_home` for requests that carry a builder package). Both have a working `downgrade`. Entry points run `alembic upgrade head` automatically.

The old dev category tree (`smart-mirror`, `category-2…5`) is **not** replaced by a plain restart, because the seed only syncs categories on an empty DB. Run the content seed once with force after the new images are up:

```bash
docker compose run --rm -e FORCE_CONTENT_SEED=1 catalog python -m app.seed
```

With `FORCE_CONTENT_SEED=1` the seed upserts the four sections/subsections from `content/site.yaml`, re-homes existing products by SKU (e.g. `MIRROR-*` → `smart-building/special-solutions`), recreates product↔subsection links, seeds `source_subcategory_slugs` into the builder config, and **deletes categories/subcategories that are not in the YAML** (dev stage: old sample categories and links are not preserved). Take a backup first (`scripts/backup.sh`).
