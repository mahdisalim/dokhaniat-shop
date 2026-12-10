# ۰۳ — زیرساخت: سرویس‌ها، کانتینرها، دیتابیس، مسیرها، env، استقرار و برگشت

## ۱. تصمیم معماری: سرویس جدید `club` با دیتابیس خودش
**پیشنهاد: میکروسرویس جدید `services/club` (FastAPI + Postgres + Alembic، مثل بقیه)، نه گسترش orders.**

| معیار | سرویس جدید `club` | داخل orders (مثل isense) |
|---|---|---|
| قاعدهٔ معماری دخانیات (§3–§4 `docs/architecture.md`: «هر دامنه یک سرویس، یک DB، ارتباط HTTP + JWT») | ✅ مطابق | ❌ orders صاحب «سبد، سفارش، زیرسفارش، پیش‌فاکتور، تیکت» است؛ اشتراک/فروشنده/کریتور دامنهٔ جدا هستند |
| دامنهٔ کار | چهار برنامه + پرداخت اشتراک + کمیسیون: ~۳۵ جدول | orders الان ۴۰+ جدول و `mem_limit: 192m` دارد |
| ریسک برای checkout | club خراب شود → سفارش بدون مزایا ثبت می‌شود (fail-open) | باگ باشگاه = باگ در فرایند سفارش |
| استقرار و rollback مستقل | ✅ `docker compose stop club club-worker` | ❌ rollback یعنی rollback کل orders |
| مصرف در vendor stack و creator | سرویس vendor/creator مستقیم به club internal وصل می‌شوند | باید از orders عبور کنند |
| هزینه | پورت کد isense سخت‌تر است (کد تخفیف در DB orders است → باید با HTTP صادر شود) | پورت ساده‌تر |

**چرا هزینهٔ پورت قابل قبول است:** در isense فقط `actions.py` (صدور/بستن کد) و خواندن تاریخچهٔ وضعیت مستقیم به جدول‌های orders دست می‌زدند. در club این دو با دو endpoint داخلی orders جایگزین می‌شوند (`/internal/club/discount-codes`، `/internal/club/order-feed`). موتور امتیاز (`engine.py`، `core.py`، `models.py`، `api.py`) تقریباً بدون تغییر منطق منتقل می‌شود.

## ۲. کانتینرها (Compose، فایل `docker-compose.yml`)
| سرویس compose | image | نقش | نکته |
|---|---|---|---|
| `club-migrate` | `${IMAGE_PREFIX}-club` | `entrypoint.sh migrate` → `python -m app.ensure_db` (ساخت DB `club` روی volume موجود؛ الگوی `services/notifications/app/ensure_db.py`) سپس `alembic upgrade head` | `restart: "no"` |
| `club` | `${IMAGE_PREFIX}-club` | API روی 8000 | `depends_on: club-migrate (completed), postgres, redis (healthy)`؛ **به orders وابسته نیست** تا ترتیب بالا آمدن چرخه نسازد |
| `club-worker` | همان image (`pull_policy: never`) | `python -m app.worker` حلقهٔ کارهای زمان‌بندی‌شده | heartbeat فایل مثل `orders-worker` |

نام کانتینر: `${CONTAINER_PREFIX:-mkt}-club`، `…-club-worker`، `…-club-migrate` (روی VM می‌شود `dkh-club`…).
منابع پیشنهادی: `club` → `mem_limit: 192m, cpus: 0.5`؛ `club-worker` → `128m, 0.25` (مثل orders-worker).
فعال‌سازی: پشت **profile `club`** (مثل `creators`) تا تا روشن نشده، هیچ کانتینر جدیدی بالا نیاید: `COMPOSE_PROFILES=club` یا `--profile club`.

## ۳. دیتابیس
- DB جدید `club` روی همان Postgres تک‌هاست (`shop_pgdata`) با کاربر موجود؛ `infra/postgres/init-databases.sql` یک خط `CREATE DATABASE club;` برای نصب تازه، و `ensure_db` برای VM فعلی.
- migrations club: `001_foundation` (جدول‌های مشترک + برنامهٔ A امتیاز + **امتیاز عمده**: فیلدهای `b2b_points_*` در `club_settings`، `club_ledger.channel`، `club_rewards.channel_scope`)، `002_subscriptions` (**`plan_levels`، `plan_prices`**، `subscriptions.anchor_day` با CHECK `duration_months IN (1,3,12)` و UNIQUE(level_id, duration_months)، snapshot در `sub_purchases`، `early_access_items`)، `003_wholesale`، `004_vendor_program` (+ `vendor_b2b_tier_discounts`، کمپین حراج فروشندگان، **`vendor_plan_levels` + `vendor_plan_prices` + `vendor_plan_level_perks`** به‌جای `vendor_plans`، `anchor_day` روی `vendor_plan_subscriptions`)، `005_affiliate` (+ `aff_targeted_invites`)، `006_missions` — هر کدام با `downgrade()` کامل.
- **کانتینر، DB یا env جدیدی برای ماتریس قیمت یا امتیاز عمده لازم نیست**؛ همه در DB club و ادمین.
- migrations سرویس‌های دیگر (همه افزایشی، nullable/default، با downgrade):
  - orders `020_club_hooks` ← `019b_rating_identity` (شامل `discount_codes.club_channel_scope` default 'all')
  - catalog `026_club_hooks` ← `025_creator_placements` (revision id داخل فایل `025_creator_placement_notices.py` برابر `"025_creator_placements"` است)
  - payments `005_club_purposes` ← `004_channel`
- بکاپ: `scripts/backup.sh` حلقهٔ `for db in auth catalog orders payments notifications` → افزودن `club`؛ `scripts/restore.sh` هم.

## ۴. gateway (nginx)
فایل‌ها: `gateway/templates/snippets/api-common.conf.template` و `gateway/templates/nginx.conf.template`.
| مسیر | قاعده |
|---|---|
| `location /api/club/` | `set $u_club ${UPSTREAM_CLUB}; rewrite ^/api/club/(.*)$ /$1 break; proxy_pass $u_club;` (مثل `/api/orders/`). `/api/club/internal` و `/api/club/admin` با regex های فعلی خودکار بسته‌اند (internal همه‌جا؛ admin فقط روی دامنهٔ ادمین باز). |
| `location ~ ^/r/[A-Za-z0-9_-]{4,32}$` | rewrite به `/club/r/$1` در upstream club، با `limit_req` جدید `zone=aff_rl` (برای جلوگیری از کلیک‌سازی) |
| دامنهٔ creator (`server_name ${CREATOR_DOMAIN}`) | نیازی به مسیر جدید نیست؛ پنل کریتور از `/api/creator/affiliate/*` (سرویس creator) استفاده می‌کند |
| vendor-gateway | تغییر لازم نیست؛ پنل فروشنده از `/api/vendor/club/*` (سرویس vendor) استفاده می‌کند |
env gateway: `UPSTREAM_CLUB: ${UPSTREAM_CLUB:-http://club:8000}`. **نکته:** اگر club خاموش است، nginx با `resolver` + متغیر upstream بالا می‌آید (الگوی فعلی `set $u_…`)، پس gateway به club وابسته نمی‌شود.

## ۵. ادغام با payments (پرداخت اشتراک و پلن فروشنده)
1. migration `005_club_purposes`: `payments.purpose VARCHAR(24) NOT NULL DEFAULT 'order'`، `payments.subject_id INTEGER NULL`، index (purpose, subject_id). `order_id` برای پرداخت‌های غیرسفارشی = `0`.
2. `POST /pay`: اگر `purpose` در (`club_subscription`, `vendor_plan`) → به‌جای `_payable(order_id)` از `CLUB_SERVICE_URL /internal/club/purchases/{id}/payable` (یا `vendor-purchases`) می‌پرسد: مالک، مبلغ، انقضا. بقیه (idempotency، redirect) همان.
3. `GET /callback`: بعد از verify موفق و تطبیق مبلغ، برای purpose غیرسفارشی `POST /internal/club/purchases/{id}/mark-paid` (به‌جای orders `mark-paid`)؛ شکست → `paid_club_sync_failed` + `_alert` + تلاش دوباره در callback تکراری یا حلقهٔ worker payments؛ purchase منقضی/لغو → `paid_needs_refund` (رفتار فعلی).
4. redirect برگشت: `/club?paid={purchase_id}` یا `/club?failed=…`؛ پلن فروشنده: `${VENDOR_PANEL_URL}/club?paid=…`.
5. تطبیق روزانه (`recon.py`): پرداخت‌های `purpose != 'order'` در گزارش جدا «پرداخت‌های باشگاه» (verified در برابر purchase های paid در club از `GET /internal/club/payments-recon?day=`).
6. ledger: درآمد اشتراک ردیف ledger سفارشی ندارد (سفارش نیست)؛ در گزارش مالی ادمین جدا نشان داده شود. ردیف‌های فروشنده از club با `POST /internal/ledger/club-entries`: هر درخواست دو ردیف با `order_id=0`، `ref_key` یکتا (`club:rebate:{vendor}:{yyyymm}:v|p`، `club:aff:{commission_id}:v|p`)، kind ها `club_rebate` (vendor +، platform −) و `affiliate_vendor_fee` (vendor −، platform +). **تست لازم:** rebuild ledger یک سفارش هرگز ردیف‌های `order_id=0` را حذف/تغییر نمی‌دهد؛ invariant هر سفارش دست نمی‌خورد؛ `payable_at` = اکنون؛ در CSV واریز در ستون «اصلاحیه‌ها».
7. env payments: `CLUB_SERVICE_URL` (خالی = purpose های club رد می‌شوند با ۴۰۰ فارسی).

## ۶. ادغام با orders
- migration `020_club_hooks` (فیلدهای `02-design-ux.md` §۵.۶).
- ماژول جدید `services/orders/app/club_client.py` (HTTP با timeout کوتاه، کش Redis برای `members/{uid}`) و `services/orders/app/club_internal.py` (router داخلی: order-feed، vendor-metrics، b2b-spend، discount-codes، eligibility).
- `checkout` در `app/main.py` و `checkout_from_quote` در `app/quotes_api.py`: بعد از `DC.plan` و قبل از `commerce.compute` → `club_client.quote(...)`؛ کاهش `platform_parcel`/`vendor_shipping` و تخفیف اعضا/عمده؛ رزرو؛ بعد از commit → bind. اگر `CLUB_SERVICE_URL` خالی یا خطا → دقیقاً رفتار فعلی.
- قیمت اعضا در `_cart_groups` / `_reconcile_cart`: اگر عضو و offer `member_price_toman` دارد → `unit_price_toman` = قیمت اعضا، `list_unit_price_toman` = قیمت عادی.
- env orders: `CLUB_SERVICE_URL` (پیش‌فرض خالی = خاموش)، `CLUB_TIMEOUT_SEC` (پیش‌فرض 2)، `CLUB_MEMBER_CACHE_SEC` (60).

## ۷. ادغام با catalog، vendor، creator
- catalog: migration `026_club_hooks`؛ پذیرش `member_price_toman` در internal offer PATCH و نمایش در payload عمومی؛ endpoint های `club-badge` و `promotions`.
- vendor (`compose.vendor.yml`): env `CLUB_SERVICE_URL: ${CLUB_SERVICE_URL:-http://club:8000}` در anchor سرویس‌های vendor (کنار `ORDERS_SERVICE_URL`)؛ ماژول `services/vendor/app/club_api.py` (پروکسی، با `require_approved`).
- creator: env `CLUB_SERVICE_URL`؛ ماژول `services/creator/app/affiliate_api.py` (پروکسی).

## ۸. اعلان‌ها
- افزودن event ها به `services/notifications/app/templates.py` (`EVENTS` + قالب پیش‌فرض خاموش). فهرست در `02-design-ux.md` §۷.
- club از `/internal/send` با `idempotency_key` (`club:{event}:{ref}`) استفاده می‌کند (کلاینت کپی از `services/orders/app/notif_client.py`، چون سرویس‌ها کد مشترک ندارند).
- پیامک فعلاً پیکربندی نشده (Faraz/IPPanel در انتظار)؛ in-app (`/account/notifications`) کافی است.

## ۹. worker (`club-worker`) — کارهای زمان‌بندی‌شده
| کار | دوره | توضیح |
|---|---|---|
| خواندن order-feed | `CLUB_WORKER_INTERVAL_SEC` (60) | از cursor با پنجرهٔ بازخوانی `CLUB_ORDER_FEED_LAG_SEC` (۳۰۰ ثانیه) می‌خواند تا اختلاف زمان flush و commit از دست نرود؛ cursor فقط جلو می‌رود و `ClubOrderSync.touched_at` بازخوانی را idempotent می‌کند. امتیاز در انتظار/قطعی/برگشت (**`channel=retail` → نرخ خرده؛ `channel=wholesale` → نرخ عمدهٔ `b2b_toman_per_point` اگر `b2b_points_enabled`؛ هر دو به همان کیف**)، کمیسیون، مصرف/آزادسازی مزایا، مأموریت‌ها |
| آزادسازی رزروهای bind نشده | هر دور | بعد از `CLUB_RESERVATION_TTL_SEC` (900) |
| انقضای امتیاز + هشدار | روزانه | FIFO |
| بازمحاسبهٔ سطح مشتری و عمده | روزانه + بعد از قطعی/برگشت | |
| انقضا/یادآوری اشتراک | ساعتی | روزهای یادآوری از تنظیمات |
| ارزیابی سطح فروشنده + push نشان به catalog | روز ۱ ماه شمسی (Asia/Tehran) | از `vendor-metrics` |
| محاسبهٔ بازپرداخت کمیسیون | روز ۱ ماه برای ماه قبل → وضعیت `computed`؛ **ثبت در ledger فقط با دکمهٔ ادمین** (کنترل پول) | |
| سطح همکاران | روز ۱ ماه | |
| ارسال کمیسیون فروشنده به ledger | بعد از قطعی شدن هر کمیسیون | |
| پاک‌سازی کلیک‌ها | روزانه | `AFF_CLICK_RETENTION_DAYS` |
| همگام‌سازی جایگاه ویژه با catalog | با هر تغییر + روزانه | |
| شروع/پایان کمپین حراج فروشندگان و لیست دسترسی زودتر | هر دور | تغییر وضعیت بر اساس زمان؛ push به catalog در صورت نیاز |
| انقضای دعوت‌های Targeted همکاری | روزانه | |
- قفل: قفل session-level در Postgres با `pg_try_advisory_lock`؛ تا پایان اجرای worker و آزادسازی در `finally` نگه داشته می‌شود.
- heartbeat: `/tmp/club-heartbeat`.

## ۱۰. healthcheck و مانیتورینگ
- `club`: `python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)"` (مثل orders).
- `club-worker`: `python -c "import sys,time; sys.exit(0 if time.time()-int(open('/tmp/club-heartbeat').read())<=180 else 1)"`.
- `/health` club: DB ping + سن آخرین دور worker (از جدول `club_cursor`) در خروجی (بدون fail کردن health اگر worker عقب است؛ هشدار ادمین بعد از N دقیقه).
- `ops/monitor/check-shop.sh` (نسخهٔ dkh) : افزودن `dkh-club dkh-club-worker` به `EXPECT` و `dkh-club-migrate` به حلقهٔ migrate — **فقط وقتی profile روشن است**.

## ۱۱. متغیرهای محیطی (فقط در `.env.example` با مقدار خالی/پیش‌فرض امن؛ هیچ secret در کد)
| متغیر | کجا | پیش‌فرض |
|---|---|---|
| `CLUB_DATABASE_URL` | club | `postgresql+psycopg://marketplace:CHANGE_ME_STRONG_PASSWORD@postgres:5432/club` (فقط نمونه) |
| `CLUB_SERVICE_URL` | orders, payments, vendor, creator | خالی (= باشگاه خاموش) ؛ روی VM `http://club:8000` |
| `UPSTREAM_CLUB` | gateway | `http://club:8000` |
| `CLUB_WORKER_INTERVAL_SEC` | club-worker | 60 |
| `CLUB_ORDER_FEED_LAG_SEC` | club-worker | 300 ثانیه؛ پنجرهٔ بازخوانی cursor برای تراکنش‌هایی که commit آن‌ها از `touched_at` عقب می‌افتد |
| `CLUB_RESERVATION_TTL_SEC` | club | 900 |
| `CLUB_TIMEOUT_SEC` / `CLUB_MEMBER_CACHE_SEC` | orders | 2 / 60 |
| `AFF_COOKIE_NAME` | club, frontend | `dkh_aff` |
| `AFF_CLICK_RETENTION_DAYS` | club | 90 |
| `AFF_IP_HASH_SALT` | club | **secret** — خالی در example |
| `FEATURE_CLUB` | frontend, admin-frontend, vendor-panel, creator-panel (build-time `NEXT_PUBLIC_FEATURE_CLUB`) و `scripts/build-overlay-images.sh` | false |
| مشترک موجود | club | `JWT_SECRET`, `JWT_ALGORITHM`, `INTERNAL_API_TOKEN`, `REDIS_URL`, `ORDERS_SERVICE_URL`, `CATALOG_SERVICE_URL`, `PAYMENTS_SERVICE_URL`, `NOTIFICATIONS_SERVICE_URL`, `AUTH_SERVICE_URL`, `PUBLIC_BASE_URL`, `ADMIN_BASE_URL`, `VENDOR_PANEL_URL`, `PLATFORM_VENDOR_ID`, `BRAND_NAME_FA`, `TZ=Asia/Tehran` |
(متغیرهای business — قیمت، نرخ، آستانه — env نیستند؛ همه در DB و ادمین.)

## ۱۲. فرانت‌اندها
- frontend: `src/lib/features.ts` → `club`؛ `GATED_ROUTES` برای `/club` و `/account/club`؛ کامپوننت‌ها در `src/components/club/`؛ `src/lib/club.ts`؛ صفحه‌ها `src/app/club/plans/page.tsx`، `src/app/account/club/page.tsx`؛ تغییرات کوچک در صفحهٔ کالا (`src/app/product/[id]`)، `src/app/cart/page.tsx`، `src/app/checkout/page.tsx`، `src/components/account/AccountNav.tsx`، ثبت کوکی `?ref=`/`/r/` (کامپوننت شبیه `ReferralCapture.tsx` isense).
- admin-frontend: `src/app/club/*` (چند صفحه)، `src/components/AdminShell.tsx` منو، `src/lib/club.ts`، فیلتر منبع در `src/app/discount-codes`.
- vendor-panel: `src/app/club/page.tsx` + تب‌ها، ستون «قیمت اعضا» در `src/app/offers`، منو در `src/components/Header.tsx`.
- creator-panel: `src/app/affiliate/page.tsx`، منو.

## ۱۳. برنامهٔ استقرار (rollout) — هر فاز جدا، همه «خاموش تحویل»
| مرحله | چه چیزی | چک |
|---|---|---|
| R0 | بکاپ DB (فقط قبل از فازهایی که migration روی orders/catalog/payments دارند) | `scripts/backup.sh` |
| R1 | migrations orders/catalog/payments (افزایشی) + image های جدید orders/catalog/payments/notifications با `CLUB_SERVICE_URL` **خالی** | smoke: checkout و پرداخت fake دقیقاً مثل قبل؛ `pytest` |
| R2 | `--profile club` بالا: club-migrate، club، club-worker؛ gateway reload با `UPSTREAM_CLUB` | `/api/club/health` 200، heartbeat |
| R3 | `CLUB_SERVICE_URL` در orders/payments/vendor/creator ست و restart | باشگاه هنوز در ادمین خاموش است → رفتار مشتری بی‌تغییر |
| R4 | frontend ها با `FEATURE_CLUB=true` (build overlay) | صفحه‌ها پیام «غیرفعال» نشان می‌دهند |
| R5 | محمد مهدی در ادمین اعداد را وارد و هر برنامه را جدا روشن می‌کند | `run-now` و گزارش |

## ۱۴. برگشت (rollback)
- **نرم:** خاموش کردن هر برنامه در ادمین (داده می‌ماند؛ کدهای صادرشده تا انقضا معتبرند؛ اشتراک‌های فعال تا پایان دوره—یا ادمین ابطال می‌کند).
- **قطع ارتباط:** `CLUB_SERVICE_URL=` خالی در orders/payments/vendor/creator + restart → checkout و پرداخت دقیقاً مثل قبل.
- **کانتینر:** `docker compose --profile club stop club club-worker` (gateway برای `/api/club/` خطای 502 می‌دهد که فرانت مدیریت می‌کند).
- **کد:** deploy commit قبلی برای سرویس‌های تغییرکرده؛ ستون‌های جدید nullable/default هستند و کد قدیم آن‌ها را نادیده می‌گیرد.
- **schema (فقط در صورت ضرورت، بعد از بکاپ):** `alembic downgrade` به ترتیب: orders → `019b_rating_identity`، catalog → `025_creator_placements`، payments → `004_channel` (downgrade payments اگر ردیف purpose≠order دارد خطا بدهد، مثل الگوی `004_channel`)؛ DB `club` می‌تواند بماند.

## ۱۵. نسخهٔ اول کامل
همهٔ برنامه‌ها (خرده + اشتراک با ماتریس سطح × مدت، عمده با امتیاز، فروشندگان با کمپین حراج و تخفیف عمدهٔ فروشنده، همکاری در فروش با Targeted، مأموریت‌ها) در PRهای نسخهٔ اول می‌آیند (`02` §۱۱). موارد بیرون‌مانده و دلیلشان: `02` §۱۲.

## ۱۶. محاسبهٔ تاریخ شمسی
- ماژول `services/club/app/jalali.py`: پورت الگوریتم تبدیل جلالی موجود در `frontend/src/lib/jalali.ts` (بدون وابستگی جدید؛ اگر بعداً `jdatetime` اضافه شد، فقط پیاده‌سازی عوض شود، تست‌ها ثابت بمانند).
- تابع `add_jalali_months(start_utc, months, anchor_day) -> end_utc`: تبدیل به Asia/Tehran → شمسی → افزودن ماه با عبور سال → روز = min(anchor_day, طول ماه مقصد) → برگشت به UTC با همان ساعت.
- کانتینرها با `TZ=Asia/Tehran`؛ ذخیره در DB همیشه timezone-aware UTC. هیچ env جدیدی لازم نیست.
- این تابع مشترک برای اشتراک مشتری و پلن پولی فروشنده است.
