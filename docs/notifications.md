# Notifications service

Internal-only FastAPI service (`services/notifications`, container `shop-notifications`
plus `shop-notifications-worker`). No nginx route and no published port: only auth and
orders call it, with `X-Internal-Token: $INTERNAL_API_TOKEN`. The admin panel reaches it
through `orders` at `/api/orders/admin/notify/*` (admin JWT, admin host only).

## Flow
1. A service calls `POST /internal/send` with an event, data, recipients and an idempotency key.
2. One outbox row (`messages`) is created per channel and recipient. A repeated key is ignored.
3. OTP messages (priority 1) are delivered right away. Everything else goes through the worker,
   which polls every 2 s.
4. Failures retry with backoff (30 s, 2 min, 10 min, 30 min, 2 h, 6 h). After 6 failed tries the
   message is marked `dead`. Every try is written to `delivery_attempts`.
5. OTP codes are masked in the DB once a message is sent, dead or expired. OTP messages expire
   after the code TTL.

Auth still creates, hashes and checks the OTP codes. This service only delivers them. If the
service is unreachable, auth falls back to its in-process devlog provider, so signup keeps working.

## Events
Customer events: `otp_signup`, `otp_login`, `otp_add_identifier`, `otp_reset`, `order_placed`,
`order_status`, `consult_received`, `quote_sent`, `ticket_created`, `ticket_replied`.

Staff events: `staff_new_order`, `staff_new_consult`, `staff_new_ticket`, and `staff_alert`
(quote actions and customer ticket replies).

Customer messages addressed to a `user_id` go only to verified identifiers, which the service
looks up from auth `GET /internal/users/{id}/contact`.

Templates are Persian with RTL HTML. They have built-in defaults and can be edited in the admin
panel under «اعلان‌ها» (stored in the `templates` table). Staff recipients are kept in
`staff_recipients`; the sales phones in Settings also get staff SMS.

## Environment (`/srv/marketplace/.env`)
| Variable | Purpose |
|---|---|
| `NOTIFICATIONS_DATABASE_URL` | Postgres URL. Same user and password as the other services, DB `notifications` (created by the migrate job). |
| `SMTP_HOST` / `SMTP_PORT` / `SMTP_STARTTLS` | Default `smtp.gmail.com` / `587` / `1`. |
| `SMTP_USER` | Gmail address. |
| `SMTP_PASSWORD` | Gmail **App Password** (16 characters), not the account password. |
| `MAIL_FROM` | Sender address. Empty means `SMTP_USER`. With Gmail it must be the account or a verified alias. |
| `MAIL_FROM_NAME`, `MAIL_REPLY_TO` | Optional. |
| `KAVENEGAR_API_KEY` | Turns on Kavenegar SMS. Devlog is used until it is set. |
| `KAVENEGAR_SENDER` | Optional line number. |
| `KAVENEGAR_OTP_TEMPLATE` | Optional Verify Lookup template name for OTP codes. |
| `NOTIF_MAIL_PROVIDER` / `NOTIF_SMS_PROVIDER` | `auto` (default), `smtp`/`kavenegar`, `devlog` or `off`. |
| `NOTIF_RETENTION_DAYS` | Default 90. Finished messages older than this are purged. |

To apply a change: `docker compose up -d notifications notifications-worker`.
