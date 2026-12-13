# gateway

Nginx reverse proxy for the storefront, admin panel, and enabled API routes. Configuration is generated from `templates/nginx.conf.template` and `templates/snippets/` using the official nginx env-substitution entrypoint.

## Compose service and ports

The main Compose service is `gateway`; nginx listens on container port `80` and binds to `${GATEWAY_BIND:-127.0.0.1:8090}` on the host. It routes the shop and admin domains to `frontend` and `admin-frontend`, and routes API paths to the service containers. The gateway has no database or Alembic migration.

## Configuration and feature gates

`SHOP_DOMAIN`, `ADMIN_DOMAIN`, `GATEWAY_RESOLVER`, `UPSTREAM_*`, `FEATURE_CREATORS`, and `FEATURE_WALLET` are read from root `.env.example` and `docker-compose.yml`. The Wallet route in `snippets/api-common.conf.template` uses both `FEATURE_WALLET` and `UPSTREAM_WALLET`; Compose names the upstream `wallet` on internal port `8000`. Wallet is disabled by default.

## Verify and deploy

```bash
bash -n scripts/predeploy-check.sh
scripts/predeploy-check.sh
```

When Docker is available, the pre-deploy gate renders the gateway config for both Wallet switch states and runs `nginx -t`. The gateway also mounts read-only media paths from the relevant Compose volumes. Back up data before any backend migration; see [ops/README.md](../ops/README.md).
