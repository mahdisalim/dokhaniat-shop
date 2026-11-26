# فروشگاه آی‌سنس (isense-shop) — نسخه ۱

فروشگاه داخلی آی‌سنس به‌صورت میکروسرویس‌های قابل‌حمل روی سرور اداری (`i-sanse`). رابط کاربری فارسی RTL با فونت محلی Vazirmatn، تاریخ جلالی، و قیمت به تومان.

## آدرس‌ها

| مورد | مقدار |
|------|--------|
| دامنه LAN | `http://shop.isense.lan` |
| پورت مستقیم (لوکال‌هاست سرور) | `127.0.0.1:8090` |
| مسیر استقرار | `/srv/isense-shop` |
| پنل مدیریت | `/admin` |
| اعتبارنامه ادمین (فقط روی سرور) | `/srv/isense-shop/secrets/ADMIN_CREDENTIALS.txt` (حالت `600`) |

## معماری کوتاه

- **frontend**: Next.js 14 (standalone) — استورفرانت و ادمین
- **auth / catalog / orders / payments**: FastAPI + Postgres جدا + Alembic
- **gateway**: nginx داخل compose (`/api/<service>/…`)
- **host proxy**: vhost در `/srv/proxy/conf.d/shop.isense.lan.conf` روی شبکه `proxy_net`

جزئیات: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — مهاجرت: [docs/MIGRATION.md](docs/MIGRATION.md)

## پیش‌نیازها روی سرور

- Docker + Compose plugin
- شبکه خارجی `proxy_net` (همان شبکه پروکسی موجود)
- پورت آزاد `8090` روی لوکال‌هاست

## استقرار سریع

```bash
sudo mkdir -p /srv/isense-shop && sudo chown "$USER":"$USER" /srv/isense-shop
git clone git@github.com:mahdisalim/isense-shop.git /srv/isense-shop
cd /srv/isense-shop
./scripts/deploy-generate-env.sh .env   # رمزها را چاپ نمی‌کند
mkdir -p secrets && chmod 700 secrets
docker network inspect proxy_net >/dev/null
docker compose up -d --build
./scripts/smoke.sh http://127.0.0.1:8090
```

سپس فایل vhost را در پروکسی میزبان کپی کنید و nginx را reload کنید (نمونه در `deploy/shop.isense.lan.conf`). در AdGuard یک rewrite برای `shop.isense.lan` اضافه کنید اگر wildcard کافی نبود.

## پشتیبان‌گیری و بازیابی

```bash
./scripts/backup.sh          # خروجی در ./backups/<timestamp>
./scripts/restore.sh ./backups/<timestamp>
```

## تست

```bash
# روی هر سرویس
cd services/auth && pip install -r requirements.txt && pytest -q
# … catalog / orders / payments
./scripts/smoke.sh http://127.0.0.1:8090
```

## امنیت

- `.env` و `secrets/` هرگز commit نمی‌شوند.
- رمز ادمین فقط در فایل `600` روی دیسک سرور نوشته می‌شود؛ در لاگ چاپ نمی‌شود.
- فقط درگاه آزمایشی (`fake`) در v1 فعال است.
- ثبت‌نام با ایمیل یا شماره و تأیید کد است. تا اتصال ارائه‌دهنده واقعی پیامک/ایمیل، `OTP_DEV_ECHO=1` می‌ماند؛ پس از آن باید `0` شود.
- سوالات متداول در `/faq`؛ مسیرهای قدیمی راهنما و دانلود به همان صفحه هدایت می‌شوند.

## لایسنس

Proprietary — آی‌سنس. استفاده داخلی.

## محتوا و نام‌گذاری

برای عوض‌کردن نام دسته/محصول/متن‌ها و لوگو بدون تغییر کد، ببینید: [docs/CONTENT.md](docs/CONTENT.md) و فایل `content/site.yaml`.

ساختار فروشگاه چهار بخش دارد: ساختمان هوشمند، دستگیره هوشمند، هوشمندسازی صنعتی و نیروگاه خورشیدی. متن و تصویر و ترتیب بخش‌ها از پنل ادمین («بخش‌ها و زیربخش‌ها») قابل ویرایش است؛ اسلاگ‌ها و ستون‌های ورود محصول در [docs/CONTENT-IMPORT.md](docs/CONTENT-IMPORT.md). پس از ارتقای این نسخه روی سرور یک‌بار `FORCE_CONTENT_SEED=1` لازم است ([docs/MIGRATION.md](docs/MIGRATION.md)).

