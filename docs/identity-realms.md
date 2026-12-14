# Identity realms

This deployment runs four identity realms. Each realm is a separate Auth process with its own PostgreSQL database, Redis state, OTP pepper, JWT signing secret, and host routing. User ids are unique inside each realm. A verified phone may be reused across customer, creator, and seller accounts; admin accounts are provisioned separately and do not have public signup.

| Realm | Public entry point | Account role | Registration |
| --- | --- | --- | --- |
| Customer | Storefront host | `customer` | Customer signup and OTP routes |
| Creator | Creator host | `content_creator` | Creator signup and OTP routes |
| Seller | Vendor host | `vendor` | Phone-first seller signup and OTP routes |
| Admin | Admin host | `super_admin` | No public registration; seeded in the admin database |

```mermaid
flowchart LR
  Shop[Storefront] --> CA[Customer Auth]
  Creator[Creator portal] --> CrA[Creator Auth]
  Vendor[Vendor portal] --> SA[Seller Auth]
  Admin[Admin portal] --> AA[Admin Auth]
  CA --> CDB[(Customer DB)]
  CrA --> CrDB[(Creator DB)]
  SA --> SDB[(Seller DB)]
  AA --> ADB[(Admin DB)]
  CA --> CR[(Customer Redis)]
  CrA --> CrR[(Creator Redis)]
  SA --> SR[(Seller Redis)]
  AA --> AR[(Admin Redis)]
  CA --> APIs[Shared marketplace APIs]
  CrA --> APIs
  SA --> APIs
  AA --> APIs
```

## Login, OTP, and sessions

- The gateway sends each host's authentication requests only to its matching Auth service. Auth also applies a per-realm route allowlist, so forwarding a creator or seller signup path to customer Auth returns 404.
- Password login, OTP verification, refresh, logout, and account profile operations read only the matching realm's user table. OTP challenges and rate-limit / refresh-revocation state stay in that realm's database and Redis. OTP HMAC peppers and JWT secrets are configured separately.
- SMS OTP is sent directly from the owning Auth process to Kavenegar; the challenge and its code are never copied into the shared Notifications outbox. `CUSTOMER_KAVENEGAR_API_KEY`, `CREATOR_KAVENEGAR_API_KEY`, `SELLER_KAVENEGAR_API_KEY`, and `ADMIN_KAVENEGAR_API_KEY` independently configure the provider token. Each can currently be set to the existing token, and can later differ without an Auth/database change. If a realm-specific setting is blank, Compose falls back to `KAVENEGAR_API_KEY`.
- Email OTP continues through the existing Notifications service so its editable email templates remain in effect. Its delivery outbox temporarily carries the email message and scrubs the OTP after delivery; the authoritative challenge remains only in that realm's Auth database.
- JWTs include the realm, issuer, audience, role, and token type. Shared APIs verify the configured per-realm secret and then check that the role belongs to the issuing realm. A customer token cannot act as a creator, seller, or admin token even when numeric ids match.
- Customer, creator, and seller registration can use the same normalized phone because the unique index is local to each database. Seller signup remains phone-first. Admin registration is disabled; the migration command seeds the configured admin account in the isolated admin database.

## Shared business data

The marketplace continues to own catalog, orders, payments, and notifications. Their references to identity users are typed by realm where more than one realm can own a record:

- Carts and orders store `user_realm` with the buyer id. Current checkout remains customer-only; the field prevents future collisions and lets queries reject an order from another realm.
- Payments store `user_realm`; order, customer-wallet, and club-subscription payments require a customer session, while seller deposits and seller plans require a seller session. A payment must match the typed owner returned by the owning service.
- User-directed notification outbox rows store `user_realm`, and recipient lookup calls that realm's Auth service. Customer idempotency keys retain their previous form; other realms add the realm namespace so equal numeric ids do not suppress each other's messages.
- OTP messages address the verified phone/email directly; their outbox idempotency keys include the realm outside the legacy/customer path, so equal OTP challenge ids in separate Auth databases cannot suppress each other's code. Security alerts carry the issuing Auth realm so contact lookup reaches the owning account store.
- Wallet accounts already use holder types (`customer`, `creator`, `vendor`, `system`) in addition to the holder id. Vendor profiles reference seller-auth ids; creator profiles reference creator-auth ids. These are service-owned records, not rows in the Auth databases.

Admin remains a distinct login realm while shared business services accept its typed admin token only on explicit admin routes. It does not imply that admin credentials can be used as customer, creator, or seller credentials.
The admin Auth process reads and updates other realms only through their internal directory routes. Each realm remains the sole owner of its account rows and session revocation counter; role changes cannot move an account across realms. The admin portal therefore selects the target realm when listing, exporting, or disabling an account.

## Compose and data handling

`docker-compose.yml` owns customer, creator, and admin Auth databases and Redis instances. `compose.vendor.yml` owns the seller Auth database and Redis instance. The environment examples and deployment env generator provide distinct database passwords, OTP peppers, and JWT secrets for each realm. Enable the creator Compose profile when deploying the creator realm.

For a single-host vendor deployment, `.env.vendor` must reuse the four realm JWT secrets, `INTERNAL_API_TOKEN`, and `ADMIN_DIRECTORY_TOKEN` from the core `.env`; these values let shared APIs verify the issuing realm and let the admin Auth process call each account owner's directory. `SELLER_KAVENEGAR_API_KEY` is the seller's independent provider setting; copy the current provider token there for now, or set a different token later. The seller database password and seller OTP pepper remain vendor-stack-only values. On another host, keep the required shared secrets aligned and point the private service URLs at the reachable Auth endpoints.

For the separate vendor Compose stack, copy `.env.vendor.example` to `.env.vendor` and set `VENDOR_PHONE_SIGNUP_MODE` there. The core customer/creator/admin stack reads its values from `.env`. Keep each realm's provider-token variable independently configurable; using the current shared provider credential is a deployment choice, not a shared OTP database or challenge store. The root README's vendor setup and SMS/email sections describe the same file boundaries and direct Auth-to-provider OTP path.

## DNS-free local access

Local and CI checks do not require public DNS. Route API requests to the gateway address with the intended `Host` header. For browser tests, map the configured shop, admin, creator, and vendor hostnames to the local gateway address in the test runner's temporary hosts configuration. On a developer machine, use `127.0.0.1` only when the gateway is on that same machine; for a separate client, use the reachable private gateway or reverse-proxy address. This describes the test/development route and does not establish DNS or reachability for a deployed environment.

### Another device on the internal network

Compose binds both gateways to loopback by default, so another device cannot reach them with the default settings. For a single host with private address `192.168.1.50`, set `GATEWAY_BIND=192.168.1.50:8090` in `.env` and `VENDOR_GATEWAY_BIND=192.168.1.50:8094` in `.env.vendor`, then recreate the two gateway services. Keep the ports reachable only from the intended internal network in the host firewall. If the seller stack is on another host, bind its gateway to that host's private address and use that address for the seller hostname.

On each client device, add the configured hostnames to its hosts file. When both stacks are on one host, the entry is:

```text
192.168.1.50  <SHOP_DOMAIN> <ADMIN_DOMAIN> <CREATOR_DOMAIN> <VENDOR_DOMAIN>
```

Replace the placeholders with the exact `SHOP_DOMAIN`, `ADMIN_DOMAIN`, `CREATOR_DOMAIN`, and `VENDOR_DOMAIN` values from `.env` / `.env.vendor`. For separate core and seller hosts, put shop/admin/creator on the core host's line and seller on the seller host's line. The hosts file is `%SystemRoot%\System32\drivers\etc\hosts` on Windows and `/etc/hosts` on Linux/macOS. Then use `http://<SHOP_DOMAIN>:8090`, `http://<ADMIN_DOMAIN>:8090`, `http://<CREATOR_DOMAIN>:8090`, and `http://<VENDOR_DOMAIN>:8094` from the client. The browser keeps each host name, so the gateway routes the request to the matching panel; the same-host API paths continue to work without separate DNS records.

The CI browser check uses a separate Playwright container attached to the private Docker bridge, with each panel hostname explicitly mapped to the corresponding gateway container's private address. Its DNS upstream is set to the client's loopback, and the test verifies that a public DNS lookup fails while the panel hostnames resolve from the static hosts entries. It exercises all four host routes, then creator and seller OTP signup, password/OTP login, session reload/logout, email verification, creator profile submission, and seller application/onboarding. This validates the gateway and browser path from another network namespace without a DNS service. It does not test a physical LAN client, host firewall, or a deployed machine; those depend on the actual private addresses and firewall rules above.

No identity records are copied between these databases by this change. On a fresh demo stack, each database starts from the existing Auth migrations; the admin migration seed creates only the configured admin account. The old shared Auth database is not deleted by these files. Existing deployment volumes, credential reset, and account recreation need an explicit deployment plan and were not exercised on a VM.

### Demo reset and ownership of existing business rows

Every new Auth realm allocates user ids inside its own database. Existing Orders, Payments, Notifications, Vendor, Creator, Wallet, and Club rows may still contain numeric ids created by the former shared Auth database. Do not attach those old business database volumes to freshly initialized realm databases unless a tested owner mapping/backfill is prepared; the same id can then name a different account. Since the current data is demo data, the simplest planned rollout is to back up the old state, start the new Auth and business databases with explicit fresh volume names, seed the catalog, and recreate customer/creator/seller demo accounts plus the seeded admin. Keep the prior volumes and backups intact for rollback. This plan does not delete or reset any VM data.

### Auth database backup and restore drill

`scripts/backup.sh` writes `auth-customer.sql.gz`, `auth-creator.sql.gz`, `auth-admin.sql.gz`, and `auth-seller.sql.gz` when the corresponding realm database containers are configured and running. It records each result in `auth-realms-status.txt` and includes that file in `SHA256SUMS`. Once any realm DB password is configured, the script requires all four dumps by default and does not mark the backup successful if a realm is missing. Before the new Auth stacks are provisioned, an operator may explicitly set `BACKUP_AUTH_REALMS_REQUIRED=0` for the pre-rollout backup; after rollout, leave the check enabled.

To test recovery without connecting to a Compose database or persistent volume, run the scratch restore drill against a completed backup directory:

```sh
bash scripts/restore-auth-realms-scratch.sh /path/to/backup/daily/<stamp>
```

The drill verifies the checksum manifest, restores each SQL dump into a separate PostgreSQL 16 container with no network and tmpfs-only data, checks the Alembic revision and user table, then removes those four scratch containers. Empty user tables are valid for a new realm; the CI round-trip sets `RESTORE_AUTH_REQUIRE_USERS=1` after its synthetic signups to ensure account rows also survive. This is not a live restore command. A production restore still requires a separately reviewed target and maintenance procedure.

## Verification scope

CI should cover Auth route allowlists, role/issuer binding, same-phone signup in separate customer/creator/seller stores, customer and seller ownership checks in Orders/Payments, cross-realm notification resolution and idempotency, every service's migrations on disposable databases, Compose wiring, and gateway host routing. An end-to-end Docker/Gateway run should use only run-scoped synthetic databases and accounts, then remove only those runner-owned resources. The current implementation does not add a creator checkout flow or change product, catalog, order, or payment business rules beyond requiring the right typed owner.
