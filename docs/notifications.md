# Notifications service

Internal-only FastAPI service (`services/notifications`, container `shop-notifications`
plus `shop-notifications-worker`). No nginx route and no published port: only auth and
orders call it, with `X-Internal-Token: $INTERNAL_API_TOKEN`. The admin panel reaches it
through `orders` at `/api/orders/admin/notify/*` (admin JWT, admin host only).

## Flow
1. A service calls `POST /internal/send` with an event, data, recipients and an idempotency key.
2. One outbox row (`messages`) is created per channel and recipient. A repeated key is ignored.
3. Email OTP messages (priority 1) are delivered right away. SMS OTP is sent directly from the
   owning Auth realm to Kavenegar and never enters this service's database. Everything else goes through the worker,
   which polls every 2 s.
4. Failures retry with backoff (30 s, 2 min, 10 min, 30 min, 2 h, 6 h). After 6 failed tries the
   message is marked `dead`. Every try is written to `delivery_attempts`.
5. OTP codes are masked in the DB once a message is sent, dead or expired. OTP messages expire
   after the code TTL.

Each Auth realm creates, hashes and checks its own OTP codes. SMS codes are sent directly from
that Auth realm using its independently configurable `KAVENEGAR_API_KEY`; email codes continue
through this service so the existing editable email templates are retained. The email delivery
outbox is temporary transport state and masks the code after sending; it is not the challenge
store. If Notifications is unavailable, Auth tries its configured local email provider. SMS
delivery does not depend on this service. Non-OTP SMS remains disabled by default.

## Events
Customer events: `otp_signup`, `otp_login`, `otp_add_identifier`, `otp_reset`, `order_placed`,
`order_status`, `suborder_status`, `return_status`, `withdrawal_status`, `back_in_stock`,
`account_security`, `club_points_final`, `club_points_expiring`, `club_reward_code`,
`consult_received`, `quote_sent`, `ticket_created`, `ticket_replied`.

Staff events: `staff_new_order`, `staff_new_consult`, `staff_new_ticket`, and `staff_alert`
(quote actions and customer ticket replies), `staff_vendor_application`, and
`staff_withdrawal_request`.

Customer messages addressed to a `user_id` go only to verified identifiers, which the service
looks up from auth `GET /internal/users/{id}/contact`.

Templates are Persian with RTL HTML. They have built-in defaults and can be edited in the admin
panel under «اعلان‌ها» (stored in the `templates` table). Staff recipients are kept in
`staff_recipients`. Sales phones in Settings receive non-OTP staff SMS only when
`NOTIF_SMS_NON_OTP_ENABLED=true` and the provider has an approved event template configured.

## Environment (`/srv/marketplace/.env`)
| Variable | Purpose |
|---|---|
| `NOTIFICATIONS_DATABASE_URL` | Postgres URL. Same user and password as the other services, DB `notifications` (created by the migrate job). |
| `SMTP_HOST` / `SMTP_PORT` / `SMTP_STARTTLS` | Default `smtp.gmail.com` / `587` / `1`. |
| `SMTP_USER` | Gmail address. |
| `SMTP_PASSWORD` | Gmail **App Password** (16 characters), not the account password. |
| `MAIL_FROM` | Sender address. Empty means `SMTP_USER`. With Gmail it must be the account or a verified alias. |
| `MAIL_FROM_NAME`, `MAIL_REPLY_TO` | Optional. |
| `KAVENEGAR_API_KEY` | Existing shared-token fallback for Auth realms with no realm-specific key; also used by Notifications if SMS is enabled there. |
| `CUSTOMER_KAVENEGAR_API_KEY` / `CREATOR_KAVENEGAR_API_KEY` / `ADMIN_KAVENEGAR_API_KEY` | Independent Auth SMS OTP credentials. Blank values fall back to `KAVENEGAR_API_KEY`. |
| `SELLER_KAVENEGAR_API_KEY` | Independent seller Auth SMS OTP credential in `.env.vendor`; set it to the current provider token now or a different value later. |
| `KAVENEGAR_SENDER` | Optional line number. |
| `KAVENEGAR_OTP_TEMPLATE` | Optional Verify Lookup template name for OTP codes. |
| `KAVENEGAR_EVENT_TEMPLATES_JSON` | JSON mapping of approved non-OTP event names to Kavenegar Verify Lookup template names. |
| `NOTIF_MAIL_PROVIDER` / `NOTIF_SMS_PROVIDER` | `auto` (default), `smtp`/`kavenegar`, `devlog` or `off`. |
| `NOTIF_SMS_NON_OTP_ENABLED` | Defaults to `false`; when false, SMS is reserved for OTP messages. |
| `MAIL_BRAND_COLOR`, `MAIL_BG_COLOR`, `MAIL_TEXT_COLOR`, `MAIL_MUTED_COLOR` | Optional email brand, background, text and muted colors. |
| `MAIL_BORDER_COLOR`, `MAIL_SOFT_BG_COLOR`, `MAIL_FOOTER_BG_COLOR` | Optional email border and panel colors. |
| `MAIL_LOGO_URL` | Optional logo image URL in email headers. |
| `ORDER_CODE_PREFIX`, `QUOTE_CODE_PREFIX` | Prefixes for newly generated order tracking codes and quote numbers; existing values are unchanged. |
| `NOTIF_RETENTION_DAYS` | Default 90. Finished messages older than this are purged. |

## Stale-message preview
`POST /internal/admin/messages/expire-stale` previews stale `dead`, `skipped`, and `failed`
messages older than 24 hours by default. `dry_run` defaults to `true`; inspect the count before
setting it to `false` to mark matching rows `expired`. The endpoint processes at most 5,000 rows
per request.

To apply a change: `docker compose up -d notifications notifications-worker`.
