# Club missions: rollout and checks

## Rollout

1. Back up the club database using the normal database backup procedure.
2. Deploy the club service image containing migration `012_mission_events`; its entrypoint runs Alembic before starting the service.
3. Confirm `/health` is `200`, then enable the main club setting and activate only the missions that have been reviewed by an administrator.
4. Catalog checks review authors against the paid, delivered order feed and writes verified reviews to its durable outbox. The club worker reads `GET /internal/club/mission-events` with an ID cursor; both services use the existing `X-Internal-Token`. Subscription purchase events can use `POST /internal/club/missions/events` and must include the same internal token.
5. Run `python scripts/club-smoke.py` from the repository root with `CLUB_BASE_URL` and a customer `CLUB_ACCESS_TOKEN`. Optionally supply `CLUB_ADMIN_TOKEN` to check the monitoring endpoint. The script is read-only.

## Expected behavior

- Order and product missions become progress only after delivery and the configured return window. Monthly order periods use the Solar Hijri month.
- Review and subscription events become eligible on the next worker pass. Event references are idempotent, so retries do not add progress twice.
- Customers claim a completed mission once, before `claimable_until`. A claim creates one ledger entry and increases the shared points balance.
- No wheel, lottery, random reward, or automatic transfer is part of missions.

## Monitoring and recovery

Poll `GET /admin/club/missions/status` with an admin access token. `due_events` should return to zero after a healthy worker pass. Check `worker_lag_seconds` against the configured worker interval; sustained lag means the club worker is stopped or cannot reach the order feed/database. `pending_events` may remain nonzero while orders are inside the return window.

If `due_events` stays above zero, inspect club worker logs and the orders service feed before retrying. Order and review references are idempotent. If the catalog outbox cursor stalls, inspect the oldest `mission_event_outbox` row and the club worker log; retrying the worker replays from the last committed cursor. If smoke checks fail, check `/health`, the feature flag, the access token, internal service token configuration, and the service URL. Do not manually edit `mission_progress` or `club_ledger`; repair the source event or retry the worker instead.
