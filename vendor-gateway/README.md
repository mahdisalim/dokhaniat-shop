# vendor-gateway

Nginx entry point for the separate vendor stack. It routes seller pages to `vendor-panel`, vendor API calls to `vendor`, and authentication requests to the core auth service.

## Compose service and ports

The service is `vendor-gateway` in `compose.vendor.yml`. Nginx listens on container port `80` and binds to `${VENDOR_GATEWAY_BIND:-127.0.0.1:8094}` on the host. Its configuration is rendered from `templates/nginx.conf.template`; it has no database or migrations.

## Configuration and deployment

`VENDOR_DOMAIN`, `GATEWAY_RESOLVER`, `UPSTREAM_VENDOR_PANEL`, `UPSTREAM_VENDOR`, and `CORE_AUTH_URL` are passed by `compose.vendor.yml`. The corresponding stack settings are in `.env.vendor.example`; the gateway is part of the vendor profile/project, not the core `docker-compose.yml` stack.

```bash
docker compose -f compose.vendor.yml --env-file .env.vendor up -d --build
```

Before deploying, run the root `scripts/predeploy-check.sh` and back up the vendor database and media volume. See [services/vendor/README.md](../services/vendor/README.md) and [ops/README.md](../ops/README.md).
