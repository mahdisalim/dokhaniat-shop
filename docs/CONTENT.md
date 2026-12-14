# راهنمای تکمیل محتوا (فروشگاه شاپ)

این سند توضیح می‌دهد چطور **فقط با عوض‌کردن نام‌ها و متن‌ها** سایت را نهایی کنید؛ بدون دست‌زدن به کد React/FastAPI.

## منبع حقیقت محتوا

دو مسیر وجود دارد، اما اولویت و اثرشان یکسان نیست:

1. **فایل** پیکربندی‌شده با `SITE_CONTENT_PATH`، مانند بستهٔ محتوای حوزه — منبع مقدار اولیه و seed.
2. **پنل ادمین → تب «محتوای سایت»** — ویرایش JSON زنده‌ی همان داده

`/site` محتوای ذخیره‌شده را با پیش‌فرض‌ها ترکیب می‌کند. تغییر فایل به‌تنهایی تضمین نمی‌کند ردیف قبلی یا ویرایش ادمین عوض شود. پیش از هر ویرایش نسخهٔ جاری و فیلدهای تحت تأثیر را بررسی و فقط همان بخش‌ها را تغییر دهید. اجرای seed اجباری ممکن است داده‌های دیگری را نیز تغییر دهد؛ هشدار `docs/MIGRATION.md` را بخوانید و آن را روی دادهٔ واقعی بدون طرح و بکاپ اجرا نکنید.

دسته/زیردسته/محصول علاوه بر YAML از تب‌های **محصولات** و **دسته‌ها** در `/admin` هم قابل ویرایش‌اند.

---

## گام‌به‌گام: نهایی‌سازی با `site.yaml`

### ۱) باز کردن فایل

نمونه برای یک checkout آزمایشی؛ مسیر واقعی را از محیط خودتان مشخص کنید (در این بررسی اجرا نشده است):

```bash
cd /path/to/isolated-checkout
nano content/site.yaml   # یا مسیر SITE_CONTENT_PATH در همان محیط
```

### ۲) نام فروشگاه، لوگو، SEO

در بخش `site:`:

| فیلد | کار |
|------|-----|
| `name` | نام فارسی برند در هدر/فوتر |
| `name_en` | نام انگلیسی |
| `tagline` | شعار کوتاه |
| `logo` | مسیر لوگو (پیش‌فرض `/images/logo.png`) — فایل را در `frontend/public/images/` بگذارید |
| `seo.title` / `seo.description` / `seo.keywords` | متای صفحه |

لوگوی جدید: فایل PNG/SVG را کپی کنید به  
`frontend/public/images/logo.png`  
سپس frontend را rebuild کنید:  
`docker compose up -d --build frontend`

### ۳) منو و فوتر و تماس

- `site.nav` — آیتم‌های منوی دسکتاپ  
- `site.footer.columns` — ستون‌های فوتر  
- `site.contact` — تلفن، ایمیل، آدرس، ساعات (صفحه پشتیبانی)

### ۴) صفحهٔ خانه

در `home.hero`:

- `title`, `body`, `cta_label`, `cta_href`, `image`

در `home.sections` عنوان/متن بلوک‌های دسته‌ها، پیشنهادها و اینماد را عوض کنید.

### ۵) چهار بخش و زیربخش‌ها (دور ۶)

ساختار فروشگاه طبق بریف: «ساختمان هوشمند» (۸ زیربخش)، «دستگیره هوشمند» (بدون زیربخش)، «هوشمندسازی صنعتی» (۵ زیربخش؛ آخری «پروژه‌های اجراشده»)، «نیروگاه خورشیدی» (هیبریدی، صنعتی/تجاری، خانگی). فهرست اسلاگ‌ها در `docs/CONTENT-IMPORT.md` است.

ساده‌ترین راه ویرایش متن‌ها از پنل ادمین ← «بخش‌ها و زیربخش‌ها» است (شعار، توضیح، کاربردها و مزایا هر خط یک مورد، تصویر/آپلود، آیکن، ترتیب، نمایش/پنهان، نوع فرم مشاوره، نوع صفحه و نمایش ابزار «خانهٔ هوشمند من»). مقدار پیش‌فرض در `content/site.yaml`:

```yaml
- slug: solar
  name_fa: "نیروگاه خورشیدی"
  icon: sun
  tagline_fa: "..."
  description_fa: "..."
  consult_type: solar          # فرم مشاورهٔ مخصوص
  applications: ["...", "..."]
  benefits: ["...", "..."]
  subcategories:
    - slug: solar-hybrid
      name_fa: "سیستم خورشیدی هیبریدی"
      page_kind: products        # یا projects
      # show_builder: true       # فقط برای smart-home
```

بخشی که زیربخش ندارد (دستگیره هوشمند) یک زیربخش پنهان `is_default` دارد که در منو و آدرس دیده نمی‌شود.

> **نکته:** اگر دیتابیس از قبل seed شده، تغییر YAML به‌تنهایی دسته‌های موجود را عوض نمی‌کند. یا از پنل ادمین rename کنید، یا با احتیاط:

```bash
# فقط در محیط تست / قبل از داده واقعی
FORCE_CONTENT_SEED=1 docker compose run --rm -e FORCE_CONTENT_SEED=1 catalog python -m app.seed
```

برای تولید، **rename از پنل** امن‌تر است.

### ۶) محصولات

آرایه `products:`:

```yaml
- sku: DEMO-001          # یکتا
  name_fa: "نام نهایی"
  description_fa: "توضیح کامل"
  category_slug: sensors
  subcategory_slug: temp
  price_toman: 2500000
  stock: 12
  image: "/images/placeholders/product-demo.png"
  specs:
    وزن: "۲۰۰ گرم"
    گارانتی: "۱۸ ماه"
```

### ۷) صفحات پشتیبانی

`support.pages` را با `slug` / `title` / `body` / `links` پر کنید.

### ۸) اعمال مجدد محتوای سایت (بدون دست زدن به محصولات)

محتوای `site` / `home` / `support` در جدول `site_content` است. بعد از ویرایش YAML:

```bash
cd /srv/marketplace
FORCE_CONTENT_SEED=1 docker compose run --rm \
  -e FORCE_CONTENT_SEED=1 \
  -e SITE_CONTENT_PATH=/content/site.yaml \
  catalog python -m app.seed
```

یا JSON را از پنل ادمین ذخیره کنید (تب محتوای سایت).

---

## تصاویر جای‌نگهدار

همه تصاویر محلی‌اند (بدون لینک خارجی):

| مسیر | کاربرد |
|------|--------|
| `/images/logo.png` | لوگو |
| `/images/banners/hero.png` | بنر خانه |
| `/images/placeholders/cat-1.png` … `cat-5.png` | دسته‌ها |
| `/images/placeholders/product-demo.png` | محصول نمونه |
| `/images/placeholders/empty-cart.png` | سبد خالی |
| `/images/placeholders/empty-orders.png` | بدون سفارش |

جایگزینی: فایل هم‌نام را overwrite کنید و در صورت نیاز frontend را rebuild کنید. برای محصول خاص از ادمین → آپلود تصویر (API `/catalog/admin/products/{id}/image`) استفاده کنید.

---

## چک‌لیست نهایی قبل از رونمایی

- [ ] نام برند و لوگو
- [ ] ۵ دسته + زیردسته‌ها rename شده
- [ ] محصولات واقعی + قیمت تومان + موجودی + مشخصات
- [ ] متن هیرو و پشتیبانی و تماس
- [ ] اینماد (وقتی دامنه عمومی آماده شد)
- [ ] رمز ادمین چرخانده شده (`secrets/ADMIN_CREDENTIALS.txt`)
- [ ] یک خرید آزمایشی با درگاه fake در smoke

---

## تم رنگی (اختیاری)

توکن‌های طراحی در یک فایل هستند:

`frontend/src/styles/tokens.css`

رنگ برند آبی (`--color-brand-500`)، سفید، و مشکی برای هدر/فوتر. تم تاریک با `data-theme="dark"` (دکمه ماه/خورشید در هدر) فعال می‌شود.

## آینه هوشمند

دستهٔ مستقل «آینه هوشمند» حذف شده است. محصولات `MIRROR-*` زیر «ساختمان هوشمند › راهکارهای ویژه ساختمان» (`/category/smart-building/special-solutions`) قرار دارند و دموی تعاملی همچنان در `/demo/smart-mirror` و صفحهٔ محصول در دسترس است.

## خانهٔ هوشمند من و فرم‌های مشاوره

* «خانهٔ هوشمند من» دسته نیست؛ ابزار طراحی پکیج داخل صفحهٔ `/category/smart-building/smart-home#builder` (و لینک از صفحهٔ اصلی) است و فقط از محصولات واقعی زیربخش‌های `source_subcategory_slugs` در `content/builder-rules.yaml` استفاده می‌کند.
* BMS، هتل، صنعتی، خورشیدی و دستگیره پکیج خودکار ندارند؛ هر کدام فرم مرحله‌ای کوتاه در `/consult?type=...` دارند. سؤال‌های هر فرم در `services/orders/app/guest/consult_types.py` تعریف شده و درخواست‌ها با نوع پروژه و جزئیات در ادمین ← «مشاوره‌ها» دیده می‌شوند.

