# End-to-end checks

`e2e/api/` contains live API journey and security checks; `e2e/playwright/` contains browser checks for storefront and admin flows. These are QA scripts against a running stack, not a local mock server.

## Requirements and execution

The server wrappers under `e2e/server/` expect the core Docker Compose stack to be running. `run-api.sh` creates a temporary admin file, runs the selected Python checks, and invokes cleanup. `run-ui.sh` uses the pinned Playwright Docker image and then removes the temporary admin file. The UI wrapper therefore requires Docker; API checks require Python 3 on the server host and Docker Compose for admin setup and cleanup.

Examples from the repository root:

```bash
e2e/server/run-api.sh reconstructed_smokes.py check_security.py
e2e/server/run-ui.sh smoke.mjs
ONLY=checkout e2e/server/run-ui.sh ui-checks.mjs
```

Choose a script that exists in `e2e/api/` or `e2e/playwright/`. Do not run these against production data; the scripts create QA state and use cleanup routines. Read each script before choosing its target and environment variables.

## Services and configuration

There is no `e2e` Compose service, published port, feature switch, or migration. The checks use the normal `frontend`, `admin-frontend`, `auth`, `catalog`, `orders`, `payments`, and gateway routes. Base URLs and host names are read from environment variables in the wrapper scripts; consult the selected script and `docker-compose.yml` for current values.
