# Deployment references

This directory currently contains `proxy-vhost.conf.example`, an example host reverse-proxy vhost. The application services and their runtime configuration are defined in the repository-root `docker-compose.yml` and `compose.vendor.yml`; deployment and backup scripts are in `scripts/` and `ops/`.

## Service, ports, and configuration

There is no Compose service, app port, database, feature gate, or migration owned by this directory. The example vhost connects the host proxy to the gateway binding configured by `GATEWAY_BIND` (default `127.0.0.1:8090`). Read `.env.example`, `docker-compose.yml`, and the example file before adapting any host-specific proxy values.

## Deployment sequence

1. Review the intended `.env` and Compose profiles (`club`, `creators`, `wallet`).
2. Run `scripts/predeploy-check.sh`.
3. Back up every database and media volume used by the selected profiles.
4. Build and start the intended Compose stack; one-shot `*-migrate` services run before their APIs.
5. Verify health checks and the configured reverse-proxy routes.

See [ops/README.md](../ops/README.md) for backup, restore, monitoring, and Wallet recovery procedures. Keep real credentials out of tracked files.
