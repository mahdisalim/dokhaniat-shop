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

No identity records are copied between these databases by this change. On a fresh demo stack, each database starts from the existing Auth migrations; the admin migration seed creates only the configured admin account. The old shared Auth database is not deleted by these files. Existing deployment volumes, credential reset, and account recreation need an explicit deployment plan and were not exercised on a VM.

## Verification scope

CI should cover Auth route allowlists, role/issuer binding, same-phone signup in separate customer/creator/seller stores, customer and seller ownership checks in Orders/Payments, cross-realm notification resolution and idempotency, every service's migrations on disposable databases, Compose wiring, and gateway host routing. An end-to-end Docker/Gateway run should use only run-scoped synthetic databases and accounts, then remove only those runner-owned resources. The current implementation does not add a creator checkout flow or change product, catalog, order, or payment business rules beyond requiring the right typed owner.
