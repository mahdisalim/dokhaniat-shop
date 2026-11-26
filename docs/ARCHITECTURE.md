# Architecture — I-sense Shop v1

## Goals

Portable microservices shop for the office LAN (`shop.isense.lan`) that can move to a public host later without rewriting services. Persian RTL storefront, Toman prices, Jalali dates, local Vazirmatn fonts (no Google Fonts).

## Runtime topology

```
Browser → host nginx (/srv/proxy) → shop-gateway:80 (proxy_net)
                                      ├─ /            → frontend:3000
                                      ├─ /api/auth/   → auth:8000
                                      ├─ /api/catalog/→ catalog:8000
                                      ├─ /api/orders/ → orders:8000
                                      ├─ /api/payments→ payments:8000
                                      └─ /media/      → volume shop_media

postgres:16 (DBs: auth, catalog, orders, payments)
redis:7 (optional cache / session helpers)
```

Networks:
- `shop_net` — internal compose network
- `proxy_net` — external, shared with archive/gitea/etc.

Host bind: gateway publishes `127.0.0.1:8090:80` for local smoke tests.

## Services

| Service | Responsibility | DB |
|---------|----------------|----|
| auth | ثبت‌نام/ورود (ایمیل یا تلفن + رمز + تأیید)، JWT، RBAC، بازیابی رمز، سید ادمین | auth |
| catalog | 4 sections → subsections (page content, CMS), products (+ many-to-many subsection links), projects (+ section links), builder engine, media | catalog |
| orders | cart, checkout, order lifecycle, tracking, consultation requests (per-type stepped forms: `project_type`, `details_json`) | orders |
| payments | pluggable gateways; FakeGateway only in v1 | payments |
| frontend | Next.js RTL storefront + admin UI | — |
| gateway | path-based API router + static media | — |

Each FastAPI service owns its schema via Alembic. Cross-service calls use HTTP + JWT (or `/internal/*` for trusted LAN calls inside `shop_net`).

## مدل احراز هویت

- JWT دسترسی و تازه‌سازی (HS256، `JWT_SECRET` مشترک)
- نقش‌ها: `customer`، `admin`
- اعتبارنامه ادمین فقط یک‌بار در `/run/secrets/ADMIN_CREDENTIALS.txt` (اتصال به `./secrets` روی میزبان) با حالت `600` نوشته می‌شود و در لاگ نمی‌آید.

ثبت‌نام با **ایمیل یا شماره موبایل**، رمز عبور، و تأیید کد همان شناسه. ورود با رمز (ایمیل یا شماره تأییدشده) یا ورود با پیامک فقط برای شماره‌های از پیش تأییدشده. جزئیات و ماتریس حالت‌ها: [ADR-guest-otp.md](ADR-guest-otp.md).

جدول `users`: `email` و `phone` یکتا و اختیاری، `email_verified_at` / `phone_verified_at`، `password_hash` اختیاری (برای حساب‌های قدیمی پیامکی). جدول `otp_challenges` برای کانال `sms` یا `email` و مقاصد `signup`، `login`، `add_identifier`، `reset`.

صفحه استورفرانت **سوالات متداول** در `/faq` است (محتوا از `content/site.yaml` فیلد `faq` و ویرایش ادمین در «محتوای سایت»). مسیرهای قدیمی راهنما/دانلود به `/faq` هدایت می‌شوند. صفحه `/support` برای تماس باقی می‌ماند.

## Payments

`PaymentGateway` interface (`start` / `verify`). `FakeGateway` redirects immediately to `/api/payments/callback` with a synthetic Authority. Real gateways (Zarinpal, etc.) plug in later without changing orders.

## Resource budget (8 GB shared host)

Approximate mem_limits in compose: postgres 512m, redis 64m, each API 192m, frontend 384m, gateway 64m. Tune if the host is under pressure.

## Data durability

- Volume `shop_pgdata` for Postgres
- Volume `shop_media` for product images
- `./secrets` bind mount for admin file
- `scripts/backup.sh` / `scripts/restore.sh` dump all four DBs + media tarball

## Sections (round 6)

* Storefront routes: `/solutions` (all sections), `/category/{section}`, `/category/{section}/{sub}` (server-rendered with breadcrumb + JSON-LD), `/consult?type=…&from=…`. Old `/category/{id}`-style and `smart-mirror` URLs are gone (dev stage).
* Catalog API: `GET /sections`, `/sections/{slug}`, `/sections/{slug}/{sub}`, `/search/suggest`, `/products?category_slug=&subcategory_slug=&in_stock=&sort=`; admin `GET/PATCH /admin/sections…`, image upload, reorder, `GET/PUT /admin/products/{id}/subcategories`; projects accept `category_ids`/`subcategory_ids`.
* Orders API: `GET /consultations/types`; `POST /consultations` validates `details` against the type definition (422 `{message_fa, fields}`); admin list filters by `project_type`.
* Tables: `product_subcategory_links`, `project_category_links`, `project_subcategory_links`; new content columns on `categories`/`subcategories`; `consultation_requests.project_type/section_slug/details_json`.
