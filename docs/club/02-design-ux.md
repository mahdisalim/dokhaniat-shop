# ۰۲ — طراحی ساختار و UI/UX اکوسیستم باشگاه دخانیات

> پایهٔ کد: `mahdisalim/dokhaniat-shop` روی `main` (2619de9) + ماژول باشگاه isense (`mahdisalim/isense-shop`، merge 298b8c1، `services/orders/app/loyalty/`).
> هر ایده با برچسب منبعش آمده: [DK] دیجی‌کالا/دیجی‌کوین/دیجی‌پلاس، [SN] اسنپ‌کلاب/اسنپ‌پرو/فودپرو، [SH] Shopee، [AMZ] Amazon، [WM] Walmart+، [ETSY]، [TT] TikTok Shop، [BS] باسلام، [AF] افیلیو، [IS] باشگاه isense که الان ساخته‌ایم. جزئیات و لینک‌ها در `01-research.md`.
> **به‌روزرسانی ۱۰ دی ۱۴۰۵ (تصمیم‌های محمد مهدی):** ۱) **نسخهٔ اول کامل است** — همه‌چیز از جمله مأموریت‌ها در PRهای نسخهٔ اول می‌آید (§۱۱). گردونه/قرعه‌کشی به دلیل حقوقی ساخته نمی‌شود. ۲) **خریدار عمده هم امتیاز می‌گیرد** با نرخ جدا از خرده که ادمین تنظیم می‌کند (§۲). ۳) **قیمت‌گذاری اشتراک = ماتریس سطح × مدت (۱/۳/۱۲ ماه)** با تخفیف جدا روی هر قیمت (§۱.۲). ۴) **پایان دورهٔ اشتراک با ماه تقویمی شمسی** (۱۵ آذر → ۱۵ دی؛ ۳۱ شهریور → ۳۰ مهر، با روز لنگر). ۵) **پلن پولی فروشنده همان مدل اشتراک مشتری** (`vendor_plan_levels` + `vendor_plan_prices`). بخش ۱۲ فهرست چیزهایی است که بیرون می‌مانند و دلیلش.
> **هیچ عدد کسب‌وکاری پیش‌فرض ندارد.** هر نرخ، قیمت، آستانه و مدت در ادمین وارد می‌شود و تا وارد نشود، آن بخش روشن نمی‌شود (همان رفتار [IS]).

---

## ۰. تصویر کلی: چهار برنامه، یک سرویس

| برنامه | برای چه کسی | نام پیشنهادی در UI | هستهٔ مکانیزم |
|---|---|---|---|
| **A. باشگاه مشتریان + اشتراک** | مشتری خرده | «باشگاه دخانیات» + «اشتراک لانژ» (نام در ادمین قابل تغییر) | امتیاز، سطح، جایزه، دعوت [IS]؛ اشتراک پولی با مزایا [DK پلاس، SH VIP، WM] |
| **B. باشگاه خریداران عمده** | خریدار B2B تأییدشده | «باشگاه عمده» | سطح پلکانی بر اساس خرید N روزه [DK بیزینس] + **امتیاز عمده با نرخ جدا** (ادمین) که به همان کیف امتیاز مشترک می‌رود |
| **C. برنامهٔ فروشندگان** | فروشنده (vendor) | «برنامهٔ فروشندگان» در پنل فروشنده | سطح/نشان خودکار [ETSY، SH Preferred، DK برگزیده]، پلن پولی، بازپرداخت کمیسیون [DK مشوق فروش، AMZ]، مشارکت در تخفیف اعضا [SN فودپرو]، جایگاه ویژه [SN جایگاه اول] |
| **D. همکاری در فروش (کریتور/بلاگر/ناشر)** | تولیدکنندهٔ محتوا، ناشر، و (اختیاری) هر مشتری | «همکاری در فروش» در پنل کریتور | لینک اختصاصی، انتساب، کمیسیون دوبخشی [BS، TT]، پاداش خرید مستقیم [AF، AMZ Onsite]، سطح [AF/DK] |

**پیوندهای میان برنامه‌ها (فقط جاهایی که واقعاً معنی دارد):**
1. **کریتور ← مشتری:** کسی که با لینک کریتور وارد شده و *اولین خریدش* است، همان «هدیهٔ خوش‌آمد» کمپین دعوت [IS] را می‌گیرد؛ کریتور کمیسیون می‌گیرد (نه امتیاز دعوت). یک خرید دو بار پاداش دعوت نمی‌دهد.
2. **فروشنده ← مشتری عضو:** فروشنده با «قیمت اعضا» یا «ارسال رایگان اعضا» داوطلبانه در اشتراک شرکت می‌کند و هزینه‌اش را خودش می‌دهد [SN فودپرو، BS].
3. **فروشنده ← کریتور:** فروشنده می‌تواند روی کالاهایش «کمیسیون اضافه» برای همکاران فروش بگذارد که از سهم خودش کم می‌شود [BS، TT].
4. **کیف امتیاز مشترک:** مشتری و کریتور هر دو کاربر `auth` هستند؛ اگر کریتور حالت پرداخت «امتیاز» را انتخاب کند، کمیسیونش به همان کیف امتیاز مشتری‌اش می‌رود و با همان جوایز خرج می‌شود. فروشنده امتیاز ندارد؛ مزایای فروشنده ریالی (ledger) یا دسترسی است.
5. **خریدار عمده ← همان کیف امتیاز:** امتیاز سفارش‌های عمده با **نرخ عمدهٔ جدا** حساب می‌شود ولی به همان موجودی امتیاز کاربر می‌رود و از همان کاتالوگ جوایز خرج می‌شود (§۲ «امتیاز»).

---

## ۱. برنامهٔ A — مشتری خرده

### ۱.۱ امتیاز، سطح، جایزه، دعوت (پورت از isense)
همهٔ قواعد تأییدشدهٔ [IS] بدون تغییر منتقل می‌شود (`docs/loyalty.md` در isense):
- پایهٔ امتیاز = جمع کالا − تخفیف؛ ارسال و مالیات امتیاز ندارد؛ بخشی که با کد باشگاه پرداخت شده امتیاز ندارد.
- امتیاز «در انتظار» تا `تحویل + N روز` (ادمین)، سپس «قابل استفاده»؛ لغو قبل از آن → حذف.
- FIFO با انقضا (`expiry_days`)، هشدار انقضا.
- جوایز = کد تخفیف شخصی یک‌بارمصرف که با امتیاز خریده می‌شود [SN، DK].
- سطح بر اساس خرید در بازه، با ضریب امتیاز و تخفیف قیمت جایزه.
- دعوت دوستان با کمپین؛ هر طرف: هیچ / امتیاز / کد.
- موجودی هرگز منفی نمی‌شود؛ کسری در گزارش.

**تغییرات لازم برای مارکت‌پلیس:**
| مورد | قاعده |
|---|---|
| سفارش چندفروشنده‌ای | امتیاز **به ازای هر زیرسفارش** (`vendor_order`) جدا محاسبه و قطعی می‌شود: زیرسفارش تحویل‌شده + N روز → قطعی؛ زیرسفارش لغوشده → امتیاز خودش حذف. تخفیف سطح سفارش به نسبت مبلغ بین زیرسفارش‌ها پخش می‌شود. |
| مرجوعی | دخانیات `return_requests` دارد؛ برخلاف isense، مرجوعی تأییدشده **خودکار** امتیاز سهم کالاهای برگشتی را برمی‌گرداند (اگر هنوز قطعی نشده: حذف؛ اگر قطعی و خرج‌شده: کسری). |
| سقف امتیاز هر سفارش | اختیاری در ادمین [DK: سقف ۱۵۰]. خالی = بدون سقف. |
| خرید عمده | `channel=wholesale` **نرخ خرده نمی‌گیرد**؛ با **نرخ عمدهٔ جدا** امتیاز می‌گیرد (برنامهٔ B، §۲). |
| خرید از فروشگاه خود فروشنده (`self_dealing`) | امتیاز ندارد (فیلد موجود در `vendor_orders`). |
| پیش‌فاکتور | طبق [IS] با سوییچ ادمین. |

### ۱.۲ اشتراک پولی («اشتراک لانژ»)
| ویژگی | طراحی | منبع ایده |
|---|---|---|
| سطح‌ها | ادمین هر تعداد **سطح اشتراک** (`plan_levels`) می‌سازد؛ هر سطح: `code`، عنوان، توضیح، مزایا (perks)، ترتیب، فعال/غیرفعال. مزایا به سطح وصل است، نه به مدت. | [DK] ۱/۳/۶/۱۲ ماه، [SH] ۱/۶/۱۲ |
| **محاسبهٔ پایان دوره (قطعی — تأیید محمد مهدی)** | **ماه تقویمی شمسی (جلالی) در منطقهٔ `Asia/Tehran`.** قاعده:
1. زمان شروع را به ساعت تهران ببر؛ تاریخ شمسی `(سال، ماه، روز)` و ساعت روزش را بگیر.
2. به ماه شمسی `duration_months ∈ {1,3,12}` اضافه کن (با عبور از اسفند به فروردین سال بعد).
3. **روز لنگر (`anchor_day`)** = روز شمسیِ شروع اولین دورهٔ زنجیره (خرید جدید). برای هر دوره: روز پایان = `min(anchor_day, تعداد روزهای ماه مقصد)`.
4. ساعت پایان = همان ساعت شروع (تا ثانیه).
- مثال: خرید ۱ ماهه در **۱۵ آذر** → پایان **۱۵ دی**، همان ساعت.
- مثال لبه‌ای: شروع **۳۱ شهریور** → مهر ۳۰ روزه است → پایان **۳۰ مهر**. تمدید بعدی از پایانِ قبلی شروع می‌شود ولی با همان لنگر ۳۱ → آبان ۳۰ روزه → **۳۰ آبان**؛ اگر ماه مقصد ۳۱ روزه باشد (مثلاً بعداً فروردین) → **۳۱ فروردین**. یعنی کوتاه شدن در یک ماه، لنگر را برای همیشه کم نمی‌کند.
- ۳ ماهه از ۳۱ شهریور → آذر ۳۰ روزه → ۳۰ آذر. ۱۲ ماهه از ۳۰ اسفند سال کبیسه → اسفند سال بعد اگر غیرکبیسه → ۲۹ اسفند.
- **تمدید/رزرو** (خرید پیش از پایان): دورهٔ جدید از `ends_at` فعلی شروع می‌شود و با همان لنگر محاسبه می‌شود. اگر اشتراک منقضی شده و دوباره خریده: خرید جدید است و لنگر = روز خرید جدید.
- **ارتقا** (سطح دیگر): مثل قبل، از پایان دورهٔ فعلی شروع می‌شود؛ لنگر حفظ می‌شود.
- **ابطال ادمین**: همان لحظه تمام.
- پایان ماه‌های شمسی: ماه‌های ۱ تا ۶ سی‌ویک روز، ۷ تا ۱۱ سی روز، اسفند ۲۹ یا ۳۰ (کبیسه). محاسبه با الگوریتم تبدیل جلالی موجود در `frontend/src/lib/jalali.ts` (بدون وابستگی جدید) که به `services/club/app/jalali.py` پورت می‌شود؛ با جدول آزمون (پرامپت P2/P6) ثابت شود.
- همین قاعده برای **پلن پولی فروشنده** هم عیناً به کار می‌رود. |
| مدت‌ها | هر سطح **سه مدت** دارد: **۱ ماه، ۳ ماه، ۱۲ ماه** (`duration_months ∈ {1,3,12}`). برای هر ترکیب «سطح × مدت» ادمین **قیمت پایهٔ جدا** می‌گذارد (`plan_prices`). مدتی که قیمت/فعال ندارد نمایش داده نمی‌شود. (تصمیم محمد مهدی) | |
| تخفیف روی هر قیمت | روی هر قیمت (هر خانهٔ ماتریس) ادمین می‌تواند **تخفیف جدا** بگذارد: `discount_type` = `percent` یا `fixed` (مبلغ ثابت تومان)، با `discount_starts_at` و `discount_ends_at` اختیاری. تخفیف فقط داخل بازه اعمال می‌شود (بازهٔ خالی = همیشه). قیمت نهایی هرگز منفی نمی‌شود؛ درصد ≤ ۱۰۰ و مبلغ ثابت ≤ قیمت پایه (اعتبارسنجی ادمین). | |
| نمایش در فروشگاه | اگر تخفیف فعال است: **قیمت اصلی خط‌خورده**، **قیمت با تخفیف**، **نشان تخفیف** (درصد، یا مبلغ برای تخفیف ثابت)، و **معادل ماهانه** = قیمت نهایی ÷ تعداد ماه (گرد به تومان). بدون تخفیف: فقط قیمت و معادل ماهانه. | |
| snapshot خرید | purchase در لحظهٔ ساخت، قیمت پایه، نوع و مقدار تخفیف و **قیمت نهایی** را snapshot می‌کند؛ تغییر بعدی قیمت یا پایان بازهٔ تخفیف روی purchase باز اثر ندارد (تا انقضای خود purchase). | |
| trial | trial (روز، اختیاری، فقط یک بار برای هر کاربر) روی سطح، جدا از ماتریس قیمت | |
| تمدید | **دستی** با درگاه (کارت ذخیره‌شده/برداشت مستقیم نداریم). خرید دوباره قبل از پایان → از `ends_at` فعلی ادامه می‌یابد («رزرو» [DK]). یادآوری‌ها N روز قبل (چند عدد، ادمین) و روز پایان. | [DK] رزرو پلاس، [SH] یادآوری |
| لغو / استرداد | پیش‌فرض: غیرقابل استرداد، مزایا تا پایان دوره [DK، SH]. ادمین می‌تواند دستی «ابطال با بازپرداخت» بزند → ردیف در «بازپرداخت به مشتری» payments. حالت «بازپرداخت نسبی» = اختیاری با فرمول روز باقی‌مانده × (قیمت/مدت) منهای ارزش مزایای مصرف‌شده (ادمین می‌بیند و تأیید می‌کند). | |
| ارتقا | خرید پلن بالاتر در میان دوره: پیش‌فرض «از پایان دورهٔ فعلی شروع شود» (ساده، مثل [SH]: switch بعد از پایان چرخه). | [SH] |
| سن | خرید اشتراک فقط با تأیید ۱۸+ (همان سوییچ `compliance.age_confirm_required`؛ اگر خاموش است هم برای اشتراک پیشنهاد می‌کنم چک‌باکس اجباری باشد ⚖). | |
| خریدار عمده | می‌تواند اشتراک خرده بخرد ولی مزایا فقط روی سفارش `retail` اعمال می‌شود. | |

**موتور مزایا (perk types):** هر پلن فهرستی از مزایا با پارامتر دارد. موتور عمومی است؛ هر نوع یک handler دارد.

| `type` | پارامترها | چه می‌کند | چه کسی می‌پردازد | منبع |
|---|---|---|---|---|
| `free_shipping_count` | `count_per_month`، `min_order_toman?`، `modes` (کدام روش ارسال) | n ارسال رایگان در هر ماه اشتراک؛ هر زیرسفارش/مرسوله یک فرصت | ارسال پلتفرم: پلتفرم؛ ارسال فروشنده: فقط فروشندگانی که «ارسال رایگان اعضا» را روشن کرده‌اند (خودشان) | [DK] ۴ ارسال/ماه، مرسولهٔ دوم = فرصت دوم، ارسال فروشنده شامل نیست |
| `free_shipping_threshold` | `min_order_toman`، `modes` | ارسال رایگان نامحدود بالای حداقل | همان بالا | [WM] حداقل $35، [SN] |
| `points_multiplier` | `percent` (مثلاً ۱۵۰ = ۱٫۵×) | ضریب روی امتیاز سفارش (روی ضریب سطح ضرب می‌شود) | پلتفرم (امتیاز) | [SH] ۳٪ کش‌بک سکه |
| `points_cashback` | `percent`، `cap_per_order`، `cap_per_month` | کش‌بک به شکل امتیاز، با سقف | پلتفرم | [SH] سقف ۱۰۰۰/سفارش، ۶۰۰۰/ماه |
| `monthly_points_grant` | `points` | امتیاز ماهانه که باید در صفحهٔ باشگاه «دریافت» شود؛ اگر در همان ماه نگیرد می‌سوزد | پلتفرم | [SH] ۴۰۰ سکه، [DK] دکمهٔ دریافت |
| `member_prices` | — | نمایش و اعمال «قیمت اعضا» روی پیشنهادهایی که فروشنده تعریف کرده | **فروشنده** (قیمت خودش را پایین آورده) | [SN] فودپرو، [AMZ] Prime-exclusive (ایده) |
| `member_discount` | `percent`، `cap_toman`، `min_order_toman`، `categories?` | تخفیف سطح سفارش برای اعضا (مثل کد تخفیف خودکار) | پلتفرم (مثل همهٔ تخفیف‌های فعلی: «discounts are borne by the platform» در §15) | [SN] پرو ۵–۲۰٪ |
| `early_access` | `hours` | دیدن/خرید پیشنهادهای ویژه N ساعت زودتر | — | [DK] یک ساعت زودتر شگفت‌انگیز، [WM]، [SH] |
| `exclusive_rewards` | — | جوایز فروشگاه امتیاز که فقط برای اعضا قابل خرید است (فیلد `members_only` روی reward) | پلتفرم | [DK] جوایز ویژه |
| `reward_discount` | `percent` | تخفیف قیمت امتیازی جوایز برای اعضا (مثل تخفیف سطح) | پلتفرم | [IS] سطح |
| `priority_support` | — | برچسب «عضو» روی تیکت‌های پشتیبانی در ادمین (`support_tickets`) و مرتب‌سازی اولویت‌دار | — | [DK]، [SH]، noon |
| `badge` | `label_fa` | نشان عضویت در هدر/پروفایل | — | — |

> ℹ «مهلت مرجوعی طولانی‌تر» [DK ۳۰ روز] بیرون می‌ماند: مرجوعی در دخانیات به فروشنده و قانون کالای پلمب‌شده وابسته است و پول فروشنده (PAYABLE_AFTER_DAYS) را عقب می‌اندازد (§۱۲).

**«دسترسی زودتر» (`early_access`) — در دخانیات الان جدول «فروش ویژه/حراج زمان‌دار» نیست**، پس در نسخهٔ اول این‌طور ساخته می‌شود: ادمین در «لیست دسترسی زودتر» کالا/پیشنهادهایی را با `public_starts_at` (زمان شروع عمومی) ثبت می‌کند. اعضای پلن‌هایی که مزیت `early_access` دارند آن را `hours` ساعت زودتر می‌بینند و می‌توانند بخرند؛ بقیه تا `public_starts_at` نمی‌بینند/نمی‌توانند بخرند (orders در checkout بررسی می‌کند). جدول در club (`early_access_items`)، وضعیت نمایش از `GET /club/early-access`.

**قواعد ارسال رایگان در مارکت‌پلیس (مهم‌ترین تصمیم):**
- دخانیات سه/چهار حالت ارسال دارد (`platform_warehouse`، `platform_fulfilment`، `vendor_direct`، `in_person_pickup`).
- **ارسال پلتفرم** (`platform_*`): هزینهٔ «parcel» را پلتفرم از مشتری نمی‌گیرد. چون ledger سطح سفارش = `total − Σ items − Σ shipping` است، اگر `orders.total_toman` کم شود و `vendor_orders.shipping_toman` تغییر نکند، **پلتفرم خودبه‌خود هزینه را جذب می‌کند و سهم فروشنده دست نمی‌خورد**. (در تست باید ثابت شود.)
- **ارسال فروشنده** (`vendor_direct`): فقط اگر فروشنده در برنامهٔ C گزینهٔ «ارسال رایگان برای اعضا» را روشن کرده باشد؛ آن‌وقت `vendor_orders.shipping_toman = 0` (فروشنده هزینه را می‌دهد). سوییچ ادمین «پلتفرم ارسال فروشنده را هم یارانه بدهد» = اختیاری (اگر روشن: پلتفرم مثل بالا جذب می‌کند).
- **تحویل حضوری**: هزینه‌ای ندارد؛ شمارش مصرف نمی‌شود.
- هر زیرسفارشی که رایگان شد = یک «فرصت» از `count_per_month` [DK]. اگر فرصت کم باشد، به ترتیب گران‌ترین ارسال اول.
- لغو زیرسفارش قبل از ارسال → فرصت برمی‌گردد. بعد از ارسال → برنمی‌گردد.

### ۱.۳ مأموریت‌ها و چالش‌ها (بخشی از نسخهٔ اول — تصمیم محمد مهدی)
فقط چند نوع ساده و قابل‌سنجش با داده‌های موجود [DK]:
| `type` | داده | پاداش |
|---|---|---|
| `first_order` | اولین زیرسفارش قطعی | امتیاز |
| `orders_in_month` | n سفارش قطعی در ماه شمسی | امتیاز اضافه برای سفارش‌های بعدی آن ماه [DK: بیش از ۳ خرید → +۲۵] |
| `verified_review` | نظر تأییدشده (`seller_reviews` / نظرات کالا) با سقف سالانه [DK ۲۴۰] | امتیاز |
| `buy_product` | خرید کالای مشخص در بازه | امتیاز |
| `subscription_purchase` | خرید/تمدید اشتراک [DK ۲۰ امتیاز] | امتیاز |
دکمهٔ «دریافت امتیاز» با مهلت (ادمین) [DK]. **گردونه و قرعه‌کشی** را نمی‌سازم (ریسک حقوقی ⚖ + منبع تصادفی قابل‌اعتماد لازم دارد).

---

## ۲. برنامهٔ B — خریداران عمده
| ویژگی | طراحی | منبع |
|---|---|---|
| عضویت | خودکار برای هر کاربری که `wholesale_access` فعال دارد (orders `b2b_models`) | — |
| سطح | جدول سطح جدا (`b2b_tiers`): حداقل خرید قطعی عمده در N روز (ادمین)؛ بازمحاسبهٔ روزانه | [DK بیزینس] تخفیف پلکانی |
| مزایای سطح | `discount_pct` + `cap_toman` روی سفارش عمده (پلتفرم می‌پردازد، مثل تخفیف سطح سفارش)؛ `quote_priority` (نشان روی پیش‌فاکتور در ادمین و پنل فروشنده)؛ `support_priority`؛ `badge` | [DK بیزینس] |
| تخفیف عمدهٔ فروشنده | فروشنده در برنامهٔ C می‌تواند برای سطح‌های عمده درصد اضافه بگذارد (**در نسخهٔ اول**، PR فروشندگان). جدول `vendor_b2b_tier_discounts`؛ قیمت عمدهٔ نهایی = قیمت عمدهٔ فعلی − درصد فروشنده (حداقل و حداکثر در ادمین). | [BS] مدل دوبخشی |
| **امتیاز عمده** (تصمیم محمد مهدی) | سفارش عمدهٔ (`channel=wholesale`) قطعی **امتیاز می‌گیرد** با **نرخ عمدهٔ جدا** (تنظیم ادمین `b2b_toman_per_point`، جدا از نرخ خرده `toman_per_point`). همان قواعد: pending تا تحویل + N روز، برگشت خودکار، FIFO و انقضا، هرگز منفی، `self_dealing` صفر. ضریب سطح خرده و مزایای اشتراک روی امتیاز عمده اعمال نمی‌شود. سقف امتیاز هر سفارش عمده جدا (`b2b_points_cap_per_order`، خالی = بدون سقف). سوییچ جدا «امتیاز عمده روشن/خاموش». پیش‌فاکتور عمده: طبق سوییچ ادمین (مثل خرده). | تصمیم محمد مهدی؛ [DK بیزینس] برای سطح |
| کیف و جوایز امتیاز عمده | **یک کیف مشترک**: امتیاز عمده و خرده در یک موجودی (`club_accounts.balance_cache`). **تصمیم طراحی: خریدار عمده از همان کاتالوگ جوایز استفاده می‌کند.** چون کد تخفیف صادرشده در orders فیلد کانال ندارد، برای جلوگیری از مصرف ناگهانی کد جایزه روی سفارش عمدهٔ بزرگ، هر جایزه سوییچ «قابل استفاده در سفارش عمده» دارد (پیش‌فرض: خاموش) که با ستون جدید `discount_codes.club_channel_scope` (all\|retail\|wholesale) در orders بررسی می‌شود. ادمین می‌تواند جایزهٔ مخصوص عمده بسازد. | — |
| پرداخت اعتباری/چک | **خارج از محدوده** (درگاه فقط آنلاین؛ ریسک) | [DK بیزینس] دارد، ما نه |

---

## ۳. برنامهٔ C — فروشندگان
| بخش | طراحی | منبع |
|---|---|---|
| **سطح/نشان خودکار** | ارزیابی ماهانه (روز اول ماه شمسی) روی N روز گذشته؛ معیارها از داده‌های موجود orders: تعداد زیرسفارش تحویلی، فروش خالص، نرخ لغو به تقصیر فروشنده (`cancel_fault=vendor`)، نرخ تأخیر (`on_time=false` / SLA)، نرخ مرجوعی، امتیاز فروشنده (`vendor_scores.score`)، حداقل سابقه (روز از اولین فروش). هر سطح: آستانه‌ها + مزایا. | [ETSY] بازبینی ماهانه روی ۳ ماه، حداقل ۵ سفارش/۹۰ روز سابقه؛ [SH] حداقل خریدار/سفارش + نرخ‌ها؛ [DK] برگزیده: ۶ ماه بدون تخلف + حداقل فروش |
| نمایش نشان | نشان روی buy box، «فروشندگان دیگر»، صفحهٔ فروشگاه | [DK]، [ETSY] |
| **مزایای سطح** | `commission_rebate_pct` (درصدی از کمیسیون ماه برگردد)، `featured_slots` (تعداد کالا در جایگاه ویژه)، `badge`، `support_priority`، `campaign_early_access` | [DK] مشوق فروش/بازپرداخت کمیسیون |
| **پلن پولی فروشنده** | **همان مدل اشتراک مشتری (تأیید محمد مهدی):** سطح‌های پلن فروشنده که ادمین تعریف می‌کند × مدت ۱/۳/۱۲ ماه، قیمت جدا برای هر خانه، تخفیف اختیاری روی هر قیمت (درصدی/مبلغ ثابت، بازهٔ تاریخ اختیاری)، نمایش خط‌خورده در پنل فروشنده، snapshot قیمت در خرید، همان قاعدهٔ ماه شمسی برای پایان دوره؛ مزایا از همان نوع‌ها (rebate، featured_slots، badge «فروشندهٔ ویژه»). پرداخت با درگاه از پنل فروشنده. | ایدهٔ ترکیبی (پلن عمومی پولی فروشنده در منابع ایرانی پیدا نشد) |
| **مشوق ورود** | کمپین ادمین برای فروشندهٔ جدید: «X روز بازپرداخت Y٪ کمیسیون تا سقف Z» | [DK] ۴ ماه کمیسیون رایگان/کاهشی با سقف؛ [AMZ] ۱۰٪ برگشت تا سقف |
| **مشارکت در اشتراک مشتری** | ۱) «قیمت اعضا» روی هر پیشنهاد (offer) یا درصد گروهی؛ ۲) «ارسال رایگان اعضا» برای ارسال خودش؛ ۳) قبول قوانین: هزینه با فروشنده، کمیسیون روی قیمت اعضا. در فهرست «فروشگاه‌های عضو لانژ» دیده می‌شود. | [SN] فودپرو |
| **کمپین حراج فروشندگان** | ادمین کمپین با بازهٔ زمانی، حداقل درصد تخفیف و دسته‌های مجاز می‌سازد؛ فروشنده عضو می‌شود و کالاهایی با تخفیف ≥ حداقل معرفی می‌کند؛ نمایش در بلوک صفحهٔ اول/دسته از `promoted_placements` (placement=`campaign`). تخفیف = قیمت پیشنهاد همان فروشنده (فروشنده می‌پردازد)؛ بدون مزایده. | [SN] FoodParty |
| **کمیسیون اضافهٔ همکاری در فروش** | درصد اضافه برای همکاران فروش روی همهٔ کالاها یا دسته/کالای خاص؛ از تراز فروشنده کسر | [BS]، [TT] |
| **جایگاه ویژه** | سهمیهٔ ثابت از سطح/پلن یا تخصیص ادمین؛ کالای انتخابی در بلوک «پیشنهاد ویژهٔ فروشندگان» صفحهٔ اول/دسته با برچسب «ویژه» | [SN] جایگاه اول (یک فروشگاه در هر محدوده)؛ مزایدهٔ CPC [DK Ads] بیرون می‌ماند (§۱۲) |
| گزارش | فروش اعضا، تخفیف اعضا که داده، فرصت‌های ارسال رایگان مصرف‌شده، فروش همکاران و کمیسیون اضافه، بازپرداخت کمیسیون، وضعیت سطح و فاصله تا سطح بعد | [ETSY] داشبورد Star Seller |

**پول فروشنده (بدون دست زدن به محاسبهٔ checkout):**
- بازپرداخت کمیسیون و کسر کمیسیون اضافهٔ همکاری در فروش → ردیف ledger در payments با `ref_key` یکتا (`club:rebate:{vendor}:{yyyymm}` / `club:aff:{commission_id}`)، seller ± و platform ∓؛ وارد «مالی» فروشنده و CSV واریز می‌شود. جزئیات در `03-infrastructure.md` §۵.
- قیمت اعضا = قیمت کالای همان خط (`order_items.unit_price_toman`) → کمیسیون و سهم فروشنده با همان قیمت کمتر حساب می‌شود (فروشنده می‌پردازد، بدون ردیف اضافه).

---

## ۴. برنامهٔ D — همکاری در فروش (کریتور / ناشر / مشتری)
| بخش | طراحی | منبع |
|---|---|---|
| همکاران | `creator` (کریتور تأییدشدهٔ سرویس creator)، `publisher` (سایت/کانال؛ درخواست + تأیید ادمین)، `customer` (اختیاری: هر مشتری با لینک کالا) | [BS] «همه می‌توانند»، [AF] انواع رسانه |
| لینک | لینک کوتاه `/r/{code}` به کالا، ویدیو، فروشگاه فروشنده یا صفحهٔ اول؛ ساخت از پنل کریتور و دکمهٔ «لینک من» روی صفحهٔ کالا | همه |
| ثبت کلیک | کوکی first-party `dkh_aff` + ذخیرهٔ کلیک (هش IP/UA، نه خام) | [AMZ]، [BS] |
| انتساب | **last-click** در پنجرهٔ N روز (ادمین؛ خالی = خاموش)؛ لینک همکار دیگر جایگزین می‌شود؛ پس از لاگین، کد روی سبد/چک‌اوت می‌نشیند و در `orders.affiliate_code` ذخیره می‌شود | [AMZ] ۲۴ ساعت + last click؛ [BS] ۳۰ روز |
| پایهٔ کمیسیون | مبلغ واقعی کالا بعد از تخفیف، بدون ارسال/مالیات، به ازای هر خط کالا | [TT] |
| نرخ | **پایهٔ پلتفرم** بر اساس دسته (جدول ادمین، با سقف ریالی اختیاری) + **پاداش سطح** همکار + **پاداش خرید مستقیم** (اگر کالای خریده‌شده همان کالای لینک/ویدیو باشد) + **اضافهٔ فروشنده** (برنامهٔ C) | [BS] پایه + اضافهٔ غرفه‌دار + سقف؛ [AF] +۵۰٪ خرید مستقیم؛ [AMZ] جدول دسته |
| قطعی شدن | زیرسفارش تحویل + همان N روز باشگاه، بدون مرجوعی باز → قطعی؛ لغو/مرجوعی → برگشت | [TT] تحویل + دورهٔ پس از فروش؛ [BS] ثبت رضایت |
| پرداخت | حالت همکار: `points` (پیش‌فرض؛ ۱ تومان کمیسیون = نسبت ادمین به امتیاز) یا `cash` (دسته‌های واریز دستی مثل واریز فروشندگان؛ شبا از پروفایل همکار) | [BS] کیف پول، [TT] نقد |
| سطح همکار | بر اساس سفارش قطعی ماه؛ ارتقا برای ماه بعد اعمال می‌شود؛ هر سطح پاداش درصدی | [AF] برنز/نقره/طلا (۷۰۰/۱۷۰۰ سفارش برای دیجی‌کالا) |
| ویدیوی کریتور | ویدیوهای تأییدشدهٔ کریتور زیر کالا (موجود در catalog/creator) دکمهٔ «خرید از این ویدیو» با کد کریتور می‌گیرند → خرید همان کالا = «خرید مستقیم» | [AMZ] Onsite: ویدیو دیده‌شده + همان کالا |
| فروشنده ← کریتور (Targeted، **در نسخهٔ اول** — PR همکاری در فروش) | فروشنده کریتور خاصی را با نرخ اختصاصی دعوت کند (Targeted، اولویت بر عمومی) | [TT] Targeted Collaboration |
| ضدتقلب | خرید با لینک خود ممنوع (user_id یکسان، تلفن یکسان، آدرس یکسان)؛ فروشنده روی کالای خودش کمیسیون نمی‌گیرد؛ سقف کمیسیون روزانه/ماهانه برای همکار جدید؛ کلیک‌های بیش از حد از یک هش IP نادیده؛ نگهداری کمیسیون تا قطعی شدن؛ تعلیق همکار با دلیل توسط ادمین؛ نرخ کم‌شده برای لینک‌های قبلی تا N روز اعمال نمی‌شود [TT ۳۰ روز] | [BS]، [TT]، [IS] |
| سن و محتوا | همکار باید ۱۸+ باشد (تأیید در درخواست)؛ قوانین محتوا (بدون هدف‌گیری زیر ۱۸) در متن شرایط ⚖ | — |

---

## ۵. مدل داده (پایگاه‌دادهٔ جدید `club` در سرویس `club`)
> نام جدول‌ها پیشنهادی است؛ مقادیر پولی BigInteger تومان، زمان‌ها timezone-aware. ارجاع به سرویس‌های دیگر فقط id است (بدون FK بین سرویس‌ها، مطابق §4 معماری).

### ۵.۱ مشترک
- `club_settings` (یک ردیف): همهٔ فیلدهای `loyalty_settings` [IS] + `points_cap_per_order`، `b2b_points_enabled`(bool)، `b2b_toman_per_point`(نرخ عمدهٔ جدا)، `b2b_points_cap_per_order`، `b2b_quote_earn`(bool: پیش‌فاکتور عمده امتیاز بگیرد)، `points_per_toman_affiliate`(نسبت کمیسیون→امتیاز)، `sub_enabled`، `sub_reminder_days_json`، `sub_refund_mode`(none|manual_prorata)، `wholesale_enabled`، `vendor_program_enabled`، `affiliate_enabled`، `affiliate_window_days`، `vendor_shipping_subsidy`(bool).
- `club_accounts`(user_id PK, balance_cache, pending_cache, tier_id, tier_spend, tier_until, b2b_tier_id, updated_at)
- `club_ledger` (append-only): id, user_id, kind(earn_pending|earn_final|reverse|spend|expire|adjust|referral|mission|sub_grant|cashback|affiliate), channel(retail|wholesale، default retail) برای تفکیک گزارش، points, ref_type, ref_id, note, actor, created_at; unique(kind, ref_type, ref_id) برای idempotency.
- `club_batches` (FIFO): id, user_id, points_total, points_left, earned_at, expires_at, source_ledger_id.
- `club_order_sync`: order_id, vendor_order_id, state(seen|pending|final|reversed), base_toman, points, finalize_at, last_status, updated_at; و `club_cursor`(name, value) برای خوراک orders.
- `club_events_processed`(event_key PK) برای dedupe.

### ۵.۲ برنامهٔ A
- `club_tiers`، `club_rewards`(+`members_only` bool، `channel_scope` all|retail|wholesale، پیش‌فرض all = مجاز بودن مصرف کد در کدام کانال)، `club_reward_purchases`، `club_referral_campaigns`، `club_referral_codes`، `club_referrals` — مثل [IS].
- `plan_levels`(id, code UNIQUE, title_fa, description_fa, trial_days, is_active, sort, created_at, updated_at) — سطح اشتراک
- `plan_prices`(id, level_id FK, duration_months CHECK IN (1,3,12), price_toman, discount_type[none|percent|fixed] default none, discount_value, discount_starts_at NULL, discount_ends_at NULL, active, created_at, updated_at; UNIQUE(level_id, duration_months))
- `sub_plan_perks`(id, level_id FK, type, params_json, sort) — مزایا روی سطح
- `subscriptions`(id, user_id, level_id, anchor_day, status[active|expired|revoked|refunded], source[purchase|trial|admin], duration_months, starts_at, ends_at, created_at; index(user_id, ends_at))
- `sub_purchases`(id, user_id, level_id, plan_price_id, duration_months, kind[new|renewal|trial], base_price_toman, discount_type, discount_value, final_price_toman (= amount_toman پرداختی), status[created|paid|failed|expired|refunded], payment_id, idempotency_key UNIQUE, expires_at, paid_at, subscription_id, age_confirmed_at, created_at)
- `sub_perk_usage`(id, subscription_id, user_id, perk_type, period_key(مثلاً 1405-09), order_id, vendor_order_id, checkout_token, amount_toman, funded_by[platform|vendor], status[reserved|consumed|released], reserved_until, created_at; unique(perk_type, vendor_order_id))
- `sub_monthly_claims`(subscription_id, period_key, points, claimed_at) PK(subscription_id, period_key)
- `early_access_items`(id, product_id, offer_id, public_starts_at, created_by, note)
- `missions`(id, type, params_json, points, starts_at, ends_at, claim_days, yearly_cap, is_active)، `mission_progress`(mission_id, user_id, period_key, count, completed_at, claimable_until, claimed_at)

### ۵.۳ برنامهٔ B
- `b2b_tiers`(id, name_fa, min_spend_toman, window_days, discount_pct, discount_cap_toman, quote_priority bool, support_priority bool, badge_fa, sort)
- (حساب در `club_accounts.b2b_tier_id` + `b2b_spend`، `b2b_recalc_at`)

### ۵.۴ برنامهٔ C
- `vendor_tiers`(id, code, name_fa, min_delivered, min_sales_toman, min_score, max_cancel_rate_bp, max_late_rate_bp, max_return_rate_bp, min_age_days, commission_rebate_pct, featured_slots, badge_fa, support_priority, sort)
- `vendor_status`(vendor_id PK, tier_id, evaluated_at, metrics_json, next_eval_at, manual_override_tier_id, override_reason)
- **پلن پولی فروشنده = همان مدل اشتراک مشتری (تأیید محمد مهدی):**
  - `vendor_plan_levels`(id, code UNIQUE, title_fa, description_fa, is_active, sort, created_at, updated_at) — سطح پلن فروشنده (تعریف ادمین)
  - `vendor_plan_prices`(id, level_id FK, duration_months CHECK IN (1,3,12), price_toman, discount_type[none|percent|fixed] default none, discount_value, discount_starts_at NULL, discount_ends_at NULL, active, created_at, updated_at; UNIQUE(level_id, duration_months))
  - `vendor_plan_level_perks`(id, level_id FK, type[commission_rebate_pct|featured_slots|badge|support_priority|campaign_early_access], params_json, sort) — مزایا روی **سطح**
  - `vendor_plan_subscriptions`(id, vendor_id, level_id, duration_months, anchor_day, status[active|expired|revoked], starts_at, ends_at, source[purchase|admin])
  - `vendor_plan_purchases`(id, vendor_id, payer_user_id, level_id, vendor_plan_price_id, duration_months, kind[new|renewal], base_price_toman, discount_type, discount_value, final_price_toman, status[created|paid|failed|expired|refunded], payment_id, idempotency_key UNIQUE, expires_at, paid_at, subscription_id, created_at) — snapshot قیمت
- `vendor_member_programs`(vendor_id PK, joined_at, terms_version, member_prices_enabled, member_free_shipping, wholesale_extra_pct, left_at)
- `vendor_affiliate_bonus`(id, vendor_id, scope[all|category|product], scope_id, extra_bp, starts_at, ends_at)
- `vendor_rebates`(id, vendor_id, period_key, source[tier|plan|campaign], commission_base_toman, pct, amount_toman, ledger_ref_key UNIQUE, status[computed|posted|failed], posted_at)
- `vendor_campaigns`(id, kind[new_seller_rebate], params_json, starts_at, ends_at) و `vendor_campaign_enrollments`
- `vendor_b2b_tier_discounts`(id, vendor_id, b2b_tier_id, extra_pct, starts_at, ends_at)
- `featured_slots`(id, vendor_id, product_id, offer_id, placement[home|category], category_id, source[tier|plan|admin], starts_at, ends_at, status)

### ۵.۵ برنامهٔ D
- `aff_partners`(id, user_id UNIQUE, kind[creator|publisher|customer], status[pending|active|suspended], level_id, payout_mode[points|cash], payout_iban_masked, display_name, age_confirmed_at, approved_by, created_at)
- `aff_levels`(id, name_fa, min_orders_month, bonus_bp, sort)
- `aff_category_rates`(id, category_id NULL=پیش‌فرض, subcategory_id, rate_bp, cap_toman)
- `aff_links`(id, code UNIQUE, partner_id, target_type[product|video|vendor|home], target_id, created_at, disabled_at)
- `aff_clicks`(id, link_id, partner_id, ip_hash, ua_hash, created_at) — نگهداری N روز
- `aff_attributions`(order_id PK, partner_id, link_id, click_id, code, attributed_at, rejected_reason)
- `aff_commissions`(id, order_id, vendor_order_id, order_item_id UNIQUE, partner_id, vendor_id, product_id, base_toman, platform_bp, level_bp, direct_bp, vendor_bp, amount_platform_toman, amount_vendor_toman, direct bool, status[pending|final|reversed|paid], finalize_at, ledger_ref_key)
- `aff_targeted_invites`(id, vendor_id, partner_id, scope[all|category|product], scope_id, rate_bp, status[invited|accepted|declined|revoked|expired], starts_at, ends_at, message_fa) — اولویت بر نرخ عمومی
- `aff_payouts`(id, status, total_toman, created_by, exported_at)، `aff_payout_items`(payout_id, partner_id, amount_toman, bank_reference, status)

### ۵.۶ تغییر در سرویس‌های موجود (حداقلی، همه nullable/با default تا رفتار قدیمی ثابت بماند)
| سرویس | تغییر | migration |
|---|---|---|
| orders | `discount_codes.source`(manual|club_reward|club_referral|club_sub) + `source_ref`، `discount_codes.club_channel_scope`(all|retail|wholesale، default all)؛ `orders.affiliate_code`، `orders.club_shipping_discount_toman`(default 0)، `orders.club_snapshot_json`(default '')؛ `order_items.list_unit_price_toman`(nullable)، `order_items.member_price_applied`(default false) | `020_club_hooks` (down_revision `019b_rating_identity`) |
| catalog | `offers.member_price_toman`(nullable)؛ `vendors.club_badge_fa`، `vendors.club_tier_code`(default '')؛ جدول `promoted_placements` | `026_club_hooks` (down_revision `025_creator_placements`) |
| payments | `payments.purpose`(default 'order')، `payments.subject_id`(nullable)؛ `ledger_entries` ردیف‌های `order_id=0` با kind های `club_rebate` و `affiliate_vendor_fee` | `005_club_purposes` (down_revision `004_channel`) |
| notifications | فقط افزودن event ها به `templates.EVENTS` (بدون migration) | — |

---

## ۶. APIها (به تفکیک سرویس)
> مسیرهای عمومی از gateway با پیشوند `/api/club/` می‌آیند. `/internal/*` فقط با `X-Internal-Token`. `/admin/*` فقط روی دامنهٔ ادمین (regex فعلی gateway خودکار می‌بندد).

### ۶.۱ سرویس `club`
**مشتری (JWT):**
- `GET /club/me` — موجودی، در انتظار، سطح، اشتراک فعال (سطح، مدت، تا کی، فرصت‌های ارسال باقی‌مانده)، b2b_tier، همکار بودن.
- `GET /club/me/wholesale` — سطح عمده، خرید بازه، تخفیف سطح، امتیاز (کل/در انتظار، با تفکیک خرده/عمده در تاریخچه)، امتیاز در انتظار سفارش‌های عمده.
- `GET /club/me/history?page=` — تاریخچهٔ امتیاز.
- `GET /club/rewards` ، `POST /club/rewards/{id}/buy` ، `GET /club/me/codes`
- `GET /club/tiers` (عمومی)
- `POST /club/referral/claim` ، `GET /club/me/referral`
- `GET /club/plans` (عمومی) → فهرست سطح‌های فعال، هر کدام مزایا + قیمت‌های فعال سه مدت: `[{level_code, title_fa, perks[], prices:[{plan_price_id, duration_months, base_price_toman, discount_active, discount_type, discount_value, discount_badge_fa, final_price_toman, per_month_toman, discount_ends_at}]}]` (تخفیف سمت سرور با زمان فعلی Asia/Tehran محاسبه می‌شود)
- `POST /club/subscriptions/checkout` {plan_price_id, age_confirmed, idempotency_key, expected_final_price_toman?} → {purchase_id, amount=final_price_toman, starts_at}؛ اگر `expected_final_price_toman` با قیمت فعلی فرق دارد → 409 با قیمت جدید (کاربر دوباره تأیید کند)
- `GET /club/me/subscription` ، `POST /club/me/subscription/claim-monthly`
- `GET /club/missions` ، `POST /club/missions/{id}/claim`
- `GET /club/me/orders/{order_id}` — امتیاز و مزایای یک سفارش
- `GET /club/r/{code}` → ثبت کلیک و redirect 302 به مقصد (gateway: `/r/{code}` → club)
**همکار (JWT، نقش creator یا partner فعال):**
- `POST /club/affiliate/apply` ، `GET /club/affiliate/me` ، `POST /club/affiliate/links` ، `GET /club/affiliate/links` ، `GET /club/affiliate/report?from&to` ، `PUT /club/affiliate/me/payout`
**ادمین:**
- همهٔ `/admin/club/*` معادل [IS] (settings, rewards, tiers, referral-campaigns, customers, adjust, reverse, referrals, report, run-now)
- `/admin/club/plan-levels` CRUD، `/admin/club/plan-levels/{id}/perks` CRUD
- `/admin/club/plan-levels/{id}/prices` GET/PUT ماتریس سه مدت (۱/۳/۱۲): برای هر مدت `price_toman, discount_type, discount_value, discount_starts_at, discount_ends_at, active`؛ اعتبارسنجی: مدت فقط ۱/۳/۱۲، درصد ≤ ۱۰۰، مبلغ ثابت ≤ قیمت پایه، پایان ≥ شروع `/admin/club/subscriptions?q&status`، `POST /admin/club/subscriptions/{id}/revoke` {refund: bool, reason}، `POST /admin/club/subscriptions/grant` {user_id, plan_id, days, reason}
- `/admin/club/b2b-tiers` CRUD، `/admin/club/b2b-points-settings` GET/PUT (روشن/خاموش، نرخ عمده، سقف، پیش‌فاکتور)
- `/admin/club/early-access` CRUD
- `/admin/club/vendor-tiers` CRUD، `/admin/club/vendors?q`، `/admin/club/vendors/{id}` (متریک‌ها، override)، `/admin/club/vendor-plan-levels` CRUD، `/admin/club/vendor-plan-levels/{id}/perks` CRUD، `/admin/club/vendor-plan-levels/{id}/prices` GET/PUT ماتریس ۱/۳/۱۲ (همان اعتبارسنجی ماتریس مشتری)، `/admin/club/vendor-plan-subscriptions?q&status`، `/admin/club/rebates?period`، `POST /admin/club/rebates/{period}/post`، `/admin/club/featured` CRUD، `/admin/club/vendor-campaigns` CRUD
- `/admin/club/affiliate/partners?status`، `POST …/{id}/approve|suspend`، `/admin/club/affiliate/levels` CRUD، `/admin/club/affiliate/rates` CRUD، `/admin/club/affiliate/commissions?status`، `/admin/club/affiliate/payouts` (ساخت، CSV، ثبت مرجع)
- `/admin/club/missions` CRUD، `/admin/club/report/overview`
**داخلی:**
- `POST /internal/club/checkout-quote` {user_id, channel, checkout_token, groups[], items[]} → مزایای قابل‌اعمال
- `POST /internal/club/perk-reservations` {checkout_token, user_id, reservations[]} ← رزرو قبل از commit سفارش؛ `POST /internal/club/perk-reservations/{token}/bind` {order_id, vendor_order_ids}
- `GET /internal/club/members/{user_id}` → {member: bool, plan_code, perks[], b2b_tier} (orders آن را ۶۰ ثانیه در Redis کش می‌کند)
- `GET /internal/club/purchases/{id}/payable` و `POST /internal/club/purchases/{id}/mark-paid` (برای payments؛ همین دو برای `vendor_plan_purchases` با پیشوند `vendor-`)
- `GET /internal/club/affiliate/resolve?code=` → partner_id معتبر یا 404
- `GET /internal/club/vendors/{vendor_id}/summary` (برای سرویس vendor/پنل فروشنده)، `PUT /internal/club/vendors/{vendor_id}/member-program`، `PUT /internal/club/vendors/{vendor_id}/affiliate-bonus`، `GET /internal/club/vendor-plans`، `POST /internal/club/vendors/{vendor_id}/plan-checkout`
- `GET /internal/club/creators/{user_id}/summary` (برای سرویس creator)
- `GET /club/early-access?user_id?` → کالا/پیشنهادهایی که الان برای این کاربر قابل نمایش‌اند (عضو early_access: از `public_starts_at − hours`؛ بقیه: از `public_starts_at`)
- `GET /health`

### ۶.۲ orders (افزوده)
- `GET /internal/club/order-feed?after=<cursor>&limit=` — سفارش‌های پرداخت‌شده/تغییرکرده با items (product_id, category, vendor_id, unit_price, list_price, qty, member_price_applied)، vendor_orders (status, delivered_at, cancel_fault, fulfillment_mode, shipping)، discount (code_id, source, amount)، channel، affiliate_code، returns (approved items). الگوی cursor همان `settlement-feed`.
- `GET /internal/club/vendor-metrics?days=N&vendor_id?` — متریک‌های سطح فروشنده.
- `GET /internal/club/b2b-spend?days=N&user_id?` — خرید عمدهٔ قطعی.
- order-feed فیلد `channel` دارد؛ club برای `wholesale` نرخ `b2b_toman_per_point` و برای `retail` نرخ خرده را به کار می‌برد (worker، `03` §۹).
- orders: هنگام اعمال کد تخفیف، اگر `discount_codes.club_channel_scope` با کانال سبد (`retail|wholesale`) سازگار نیست → خطای فارسی «این کد فقط برای سفارش خرده/عمده است».
- `POST /internal/club/discount-codes` (صدور کد شخصی) و `POST /internal/club/discount-codes/{id}/close|reopen` — مثل actions isense ولی از راه HTTP.
- `GET /internal/club/users/{id}/eligibility` — آیا سفارش قبلی دارد (برای دعوت).
- تغییر رفتار: `POST /checkout` و `/checkout/delivery-options` و نمای سبد، مزایای `checkout-quote` را اعمال و نشان می‌دهند (§۷).

### ۶.۳ catalog (افزوده)
- `PATCH /internal/vendors/{vid}/offers/{oid}` پذیرش `member_price_toman` (اعتبارسنجی: < price_toman، > 0).
- `PUT /internal/vendors/{vid}/club-badge` {badge_fa, tier_code}.
- `PUT /internal/promotions` (جایگزینی کامل لیست جایگاه‌های ویژه از club) ، `GET /promotions?placement=&category_id=` (عمومی، کش).
- خروجی عمومی offer/product: `member_price_toman` و `vendor_club_badge`.

### ۶.۴ payments (افزوده)
- `POST /pay` بدنه `purpose` (پیش‌فرض `order`) و `subject_id`. برای `club_subscription`/`vendor_plan`: payable را از club می‌پرسد؛ callback موفق → club `mark-paid`؛ redirect به `/club?paid=…` یا پنل فروشنده.
- `POST /internal/ledger/club-entries` {ref_key, vendor_id, kind, amount_toman, note_fa} — idempotent؛ دو ردیف seller/platform با `order_id=0`.
- `/admin/payments` فیلتر purpose؛ تطبیق روزانه (recon) پرداخت‌های غیرسفارشی را جدا گزارش می‌کند.

### ۶.۵ vendor (پروکسی برای پنل فروشنده)
- `GET /club` (خلاصهٔ برنامه، سطح، متریک‌ها، پلن)، `PUT /club/member-program`، `PUT /club/affiliate-bonus`، `GET /club/plans` (سطح‌های پلن فروشنده + قیمت‌های ۱/۳/۱۲ با تخفیف محاسبه‌شده، قیمت نهایی، نشان تخفیف، معادل ماهانه، مثل `/club/plans` مشتری)، `POST /club/plans/checkout` {vendor_plan_price_id, idempotency_key, expected_final_price_toman?} → {purchase_id, amount} (۴۰۹ اگر قیمت عوض شده)، `GET /club/plans/me` (پلن فعال، سطح، تا تاریخ)، `GET /club/report`، `PATCH /offers/{id}` با `member_price_toman` (همان مسیر فعلی).
### ۶.۶ creator (پروکسی برای پنل کریتور)
- `GET /affiliate`، `POST /affiliate/apply`، `POST /affiliate/links`، `GET /affiliate/report`، `PUT /affiliate/payout` → club internal.

---

## ۷. رویدادها و جریان‌ها بین سرویس‌ها
| جریان | چه کسی | چطور | اگر خراب شد |
|---|---|---|---|
| سفارش جدید/تغییر وضعیت/مرجوعی → امتیاز، کمیسیون، مصرف مزایا | club-worker | poll `orders /internal/club/order-feed` هر N ثانیه (مثل `shop-loyalty-worker` و `LEDGER_POLL_SEC`) | سفارش‌ها هیچ‌وقت منتظر باشگاه نمی‌مانند؛ worker بعداً جبران می‌کند |
| چک‌اوت → مزایا | orders → club | `checkout-quote` (timeout ۲ ثانیه) و `perk-reservations` قبل از commit، `bind` بعد از commit | club در دسترس نیست → سفارش **بدون مزایا** ثبت می‌شود (fail-open) و پیام «مزایای باشگاه موقتاً در دسترس نیست» نشان داده می‌شود؛ رزرو بدون bind بعد از TTL آزاد می‌شود |
| قیمت اعضا در سبد | orders → club (`members/{uid}` کش‌شده) + catalog (`member_price_toman`) | سبد/چک‌اوت | club نبود → قیمت عادی |
| خرید اشتراک | frontend → club (purchase) → payments (`/pay` purpose) → PSP → payments callback → club `mark-paid` | HTTP | mark-paid شکست → وضعیت `paid_club_sync_failed` در payments + هشدار ادمین + تلاش مجدد (مثل `paid_order_sync_failed`) |
| صدور/بستن کد | club → orders | HTTP idempotent با `source_ref` | تلاش مجدد worker؛ امتیاز تا تأیید صدور کم نمی‌شود (یا در یک تراکنش جبرانی برمی‌گردد) |
| بازپرداخت کمیسیون ماهانه / کسر کمیسیون همکاری | club → payments | `club-entries` با ref_key یکتا | وضعیت `failed` در `vendor_rebates`/`aff_commissions` و تلاش مجدد |
| نشان و جایگاه ویژهٔ فروشنده | club → catalog | `club-badge`، `promotions` بعد از هر ارزیابی/تغییر | catalog آخرین مقدار را نگه می‌دارد |
| اعلان‌ها | club → notifications | `/internal/send` با `idempotency_key` | best effort |

**رویدادهای اعلان جدید** (در `services/notifications/app/templates.py`):
`club_points_final`، `club_points_expiring`، `club_reward_code`، `club_sub_activated`، `club_sub_expiring`، `club_sub_expired`، `club_sub_monthly_claim`، `club_mission_claimable`، `club_b2b_tier_changed`، `vendor_club_tier_changed`، `vendor_club_rebate_posted`، `vendor_plan_expiring`، `aff_partner_approved`، `aff_commission_final`، `aff_payout_paid`. همه خاموش تا ادمین قالب را فعال کند (رفتار فعلی notifications).

---

## ۸. حالت‌های مرزی (edge cases)
| حالت | رفتار |
|---|---|
| پرداخت اشتراک موفق ولی خرید منقضی شده | payments `paid_needs_refund` + هشدار (مثل سفارش)؛ یا اگر ادمین بخواهد: فعال‌سازی دستی |
| پرداخت دوباره برای یک purchase | دومی `paid_needs_refund` |
| مبلغ purchase بعد از شروع پرداخت عوض شد (ادمین قیمت را تغییر داد) | purchase قیمت را snapshot دارد؛ تغییر پلن روی purchase باز اثر ندارد |
| اشتراک در میان سفارش تمام شد | ملاک «زمان ثبت سفارش» است؛ مزایای رزروشده معتبر می‌مانند |
| ابطال/بازپرداخت اشتراک | مزایای آینده حذف؛ مزایای مصرف‌شده برنمی‌گردد؛ امتیاز `sub_grant` خرج‌نشده برگشت می‌خورد (کسری مجاز نیست) |
| لغو زیرسفارشی که ارسال رایگان گرفته | قبل از ارسال: فرصت آزاد؛ بعد: مصرف‌شده |
| فروشنده از برنامهٔ اعضا خارج شد | `member_price_toman` پیشنهادهایش در catalog پاک می‌شود؛ سفارش‌های ثبت‌شده دست نمی‌خورند |
| قیمت اعضا ≥ قیمت عادی | catalog رد می‌کند (۴۲۲) |
| کد باشگاه + تخفیف اعضا | قاعدهٔ فعلی «یک کد در هر سفارش» حفظ؛ `member_discount` جدا از کد است ولی ادمین سوییچ «با کد جمع نشود» دارد (پیش‌فرض: جمع نشود) |
| ارسال رایگان + آستانهٔ `free_over_toman` پلتفرم | اگر ارسال پلتفرم از قبل رایگان شده، فرصتی مصرف نمی‌شود |
| مرجوعی بعد از قطعی شدن امتیاز/کمیسیون | امتیاز: برگشت با سقف موجودی و ثبت کسری؛ کمیسیون: اگر پرداخت‌نشده → reversed؛ اگر پرداخت‌شده → ردیف منفی در دورهٔ بعد همکار |
| خودارجاعی همکار | رد (user_id/تلفن/آدرس یکسان) با `rejected_reason` |
| کلیک‌سازی | محدودیت نرخ ثبت کلیک در gateway + نادیده گرفتن کلیک تکراری از یک hash در ۱ ساعت |
| دو تب خرید هم‌زمان با آخرین فرصت ارسال رایگان | رزرو با قفل ردیف؛ دومی بدون مزیت |
| club down در چک‌اوت | fail-open (بالا) |
| خرید عمده با اشتراک | مزایای اشتراک خرده (ارسال رایگان، تخفیف اعضا، ضریب) نه، مزایای سطح عمده بله؛ **امتیاز عمده با نرخ عمده** تعلق می‌گیرد |
| کد جایزهٔ `channel_scope=retail` در سبد عمده | رد با پیام فارسی |
| تخفیف اشتراک خارج از بازهٔ تاریخ | قیمت پایه؛ نشان تخفیف و خط‌خوردگی پنهان |
| تغییر قیمت/تخفیف اشتراک وسط پرداخت | purchase snapshot خودش را دارد؛ مبلغ درگاه با snapshot تطبیق می‌شود |
| فروشندهٔ پلتفرم (Vendor #1) | در سطح‌بندی فروشنده شرکت نمی‌کند (کمیسیون ندارد)؛ ولی می‌تواند قیمت اعضا و ارسال رایگان اعضا بدهد |
| کریتوری که فروشنده هم هست | روی کالای فروشگاه خودش کمیسیون نمی‌گیرد |
| فعال‌سازی بعدی | مثل [IS]: `activated_at` هر برنامه جدا؛ فقط سفارش‌های بعد از آن |

---

## ۹. UI/UX
> تم «Tobacco Lounge»: کرم `#F5F0E6`، سطح `#FFFBF3`، متن قهوه‌ای `#2C1810`، برند ماهون `#3D2817`، طلایی CTA `#C59949` (~۱۰٪؛ فقط CTA و قیمت)، حاشیه `#E4D8C4`؛ تیره: `#1A120C`/`#2C1E14`. هرگز متن طلایی روی کرم. RTL، موبایل‌اول، تاچ ≥ ۴۴px، ورودی ۱۶px، جدول‌ها داخل کارت اسکرول شوند (قواعد §7 معماری). از کامپوننت‌ها و توکن‌های موجود `frontend/src/styles/themes/tobacco-lounge.css` استفاده شود؛ رنگ جدید تعریف نشود.

### ۹.۱ فروشگاه (frontend)

**الف) صفحهٔ معرفی و خرید اشتراک — `/club/plans`** (برای همه؛ خرید نیاز به ورود)
```
┌──────────────────────────────────────┐
│  ☰   دخانیات              🛒  👤      │
├──────────────────────────────────────┤
│   ✦ اشتراک لانژ ✦                    │  ← عنوان از ادمین
│   «ارسال رایگان، قیمت اعضا، امتیاز بیشتر» │
│   [ میانگین صرفه‌جویی شما: — ]         │  ← فقط اگر ادمین متن بدهد؛ عدد ساختگی نه
├──────────────────────────────────────┤
│  مدت:  (۱ ماهه) [۳ ماهه] [۱۲ ماهه]    │  سوییچ مدت (segmented)، فقط مدت‌هایی که قیمت فعال دارند
├──────────────────────────────────────┤
│ ┌───────────┐ ┌───────────┐          │  کارت‌های سطح برای مدت انتخاب‌شده، اسکرول افقی در موبایل
│ │ سطح نقره‌ای│ │ سطح طلایی★│          │  ★ = «پیشنهاد ما» (فلگ ادمین روی سطح)
│ │ [۲۰٪ تخفیف]│ │           │          │  نشان تخفیف (فقط اگر تخفیف فعال)
│ │ ~~۰۰۰~~   │ │           │          │  قیمت اصلی خط‌خورده (فقط اگر تخفیف فعال)
│ │ ۰۰۰ تومان │ │ ۰۰۰ تومان │          │  قیمت نهایی با طلایی
│ │ ماهی ۰۰۰  │ │ ماهی ۰۰۰  │          │  معادل ماهانه = قیمت نهایی ÷ تعداد ماه
│ │ • n ارسال │ │ • n ارسال │          │  bullet ها از perks سطح تولید می‌شوند
│ │ • ۱٫۵× امت│ │ • ...     │          │
│ │ [ انتخاب ]│ │ [ انتخاب ]│          │
│ └───────────┘ └───────────┘          │
│ (نام سطح‌ها در طرح فقط نمونهٔ نمایشی است؛ نام و تعداد را ادمین تعیین می‌کند) │
├──────────────────────────────────────┤
│ مزایا (آیکن + توضیح کوتاه هر perk)     │
│ فروشگاه‌های عضو لانژ  [مشاهده ›]       │
│ سؤالات متداول (accordion) + شرایط      │  ← متن شرایط از ادمین؛ «غیرقابل استرداد» صریح
└──────────────────────────────────────┘
```
پنجرهٔ تأیید (bottom sheet): پلن، مبلغ، تاریخ شروع (اگر اشتراک فعال دارد: «از ۱۴۰۵/۱۰/۲۰ شروع می‌شود»)، ☐ «بالای ۱۸ سال هستم و شرایط را می‌پذیرم» → [پرداخت] → درگاه → برگشت به `/club?paid=…` با toast.

**ب) خانهٔ باشگاه — `/account/club`** (جایگزین/گسترش صفحهٔ isense)
```
┌──────────────────────────────────────┐
│ باشگاه من                             │
│ ┌──────────────────────────────────┐ │
│ │ ۱٬۲۳۰ امتیاز   │ ۳۴۰ در انتظار     │ │  کارت ماهونی، عدد بزرگ
│ │ سطح: نقره‌ای ▓▓▓▓░░ تا طلایی: …    │ │  نوار پیشرفت
│ │ ۸۰ امتیاز تا ۱۴۰۵/۱۰/۳۰ منقضی     │ │  هشدار انقضا
│ └──────────────────────────────────┘ │
│ ┌ اشتراک لانژ ─────────────────────┐ │
│ │ فعال تا ۱۴۰۵/۱۱/۰۲ (۲۳ روز)        │ │  یا «عضو نیستید [معرفی ›]»
│ │ ارسال رایگان این ماه: ۲ از ۴        │ │
│ │ [ دریافت امتیاز ماهانه ]            │ │  اگر monthly_points_grant
│ │ [ تمدید ]                           │ │  طلایی وقتی ≤ روزهای یادآوری
│ └──────────────────────────────────┘ │
│ تب‌ها: جایزه‌ها | مأموریت‌ها | تاریخچه | کدهای من | دعوت │
└──────────────────────────────────────┘
```
- **جایزه‌ها:** کارت هر جایزه (عنوان، تخفیف، حداقل خرید، قیمت امتیازی، قیمت اعضا/سطح خط‌خورده، برچسب «ویژهٔ اعضا»)، دکمهٔ «دریافت با ۲۰۰ امتیاز» → تأیید → کد در «کدهای من» با دکمهٔ کپی و تاریخ انقضا [SN جوایز من، DK صندوقچه].
- **تاریخچه:** لیست زمانی: +۱۲۰ «سفارش #۱۲۳۴ — فروشگاه X» (در انتظار/قطعی)، −۲۰۰ «جایزه»، −۸۰ «انقضا»؛ فیلتر نوع.
- **مأموریت‌ها:** کارت با پیشرفت (۲ از ۳ سفارش این ماه) و دکمهٔ «دریافت امتیاز» با شمارش معکوس مهلت [DK].
- **دعوت:** لینک/کد شخصی، دکمهٔ اشتراک‌گذاری، قوانین کمپین، لیست دعوت‌ها (در انتظار/موفق).

**پ) نشان‌ها در محصول، سبد و چک‌اوت**
```
صفحهٔ کالا (buy box):
  ۴۵۰٬۰۰۰ تومان
  ✦ قیمت اعضا: ۴۲۰٬۰۰۰   [عضو شوید ›]     ← اگر offer.member_price_toman؛ برای عضو: قیمت اعضا اصلی و عادی خط‌خورده
  فروشنده: X  🏅 فروشندهٔ برگزیده           ← نشان برنامهٔ C
  🚚 ارسال رایگان برای اعضا                 ← اگر ارسال پلتفرم یا فروشنده opt-in
  +۴۵ امتیاز باشگاه (۶۸ برای اعضا)          ← پیش‌نمایش، فقط اگر باشگاه روشن
سبد:
  هر گروه فروشنده: «ارسال: ۳۵٬۰۰۰ → رایگان (لانژ)» یا «با عضویت لانژ این ارسال رایگان می‌شد»
  جمع: ... | «صرفه‌جویی اعضا در این سفارش: ۶۵٬۰۰۰»
چک‌اوت:
  خلاصه: کالا، تخفیف، ارسال (با خط «ارسال رایگان لانژ −۳۵٬۰۰۰»)، مالیات، جمع
  ردیف «امتیاز این سفارش: ۶۸ (پس از تحویل + N روز)»
  chip های کد باشگاه زیر جعبهٔ کد (همان ClubCodesPicker isense)
  اگر club در دسترس نبود: نوار کرم «مزایای باشگاه موقتاً در دسترس نیست»
```

**ت) همکاری در فروش برای مشتری** (اگر `customer` partner روشن باشد): دکمهٔ «اشتراک با لینک من» روی صفحهٔ کالا → ثبت‌نام سریع (تأیید ۱۸+) → لینک کوتاه.

**ث) حساب عمده** `/account/wholesale` (موجود):
```
┌ حساب عمده ────────────────────────────────┐
│ سطح عمده: …، تخفیف سطح X٪ تا سقف Y         │
│ ▓▓▓▓░░ تا سطح بعد: … تومان خرید عمده       │
│ اولویت پیش‌فاکتور: بله/خیر                  │
├ امتیاز من ─────────────────────────────────┤  ← فقط اگر «امتیاز عمده» روشن
│ ۱٬۲۳۰ امتیاز   │ ۳۴۰ در انتظار              │  همان کیف مشترک
│ +۴۵ «سفارش عمده #…» (در انتظار)             │  برچسب «عمده» روی ردیف‌های عمده
│ [ خرج امتیاز در جوایز باشگاه › ]             │  → /account/club تب جایزه‌ها
└────────────────────────────────────────────┘
```
در سبد/چک‌اوت عمده: ردیف «امتیاز این سفارش عمده: … (پس از تحویل + N روز)». در «کدهای من» کدهایی که `channel_scope=retail` دارند در سبد عمده برچسب «فقط سفارش خرده» می‌گیرند.

### ۹.۲ ادمین (admin-frontend) — منوی «باشگاه و برنامه‌ها»
زیرمنوها: **باشگاه مشتریان** (تب‌های isense: تنظیمات، جایزه‌ها، سطح‌ها، دعوت، مشتریان، گزارش) | **اشتراک‌ها** | **باشگاه عمده** | **برنامهٔ فروشندگان** | **همکاری در فروش** | **مأموریت‌ها**.

```
اشتراک‌ها
├ سطح‌های اشتراک: جدول (کد، عنوان، قیمت‌های فعال ۱/۳/۱۲ ماه، تخفیف فعال، مشترکین فعال) [+ سطح]
│   فرم سطح: عنوان، توضیح، trial، ترتیب، فعال، «پیشنهاد ما»
│   مزایا: لیست perk های سطح با [+ مزیت] → انتخاب نوع → فرم پارامترها (اعتبارسنجی هر نوع)
│   جدول قیمت‌گذاری (ماتریس سطح × مدت):
│   ┌──────────┬──────────┬───────────┬──────────┬─────────────┬─────────────┬──────┐
│   │ مدت      │ قیمت پایه │ نوع تخفیف │ مقدار    │ شروع تخفیف │ پایان تخفیف │ فعال │
│   ├──────────┼──────────┼───────────┼──────────┼─────────────┼─────────────┼──────┤
│   │ ۱ ماهه   │          │ ندارد/٪/تومان │        │ (اختیاری، شمسی) │ (اختیاری) │ ☐   │
│   │ ۳ ماهه   │          │           │          │             │             │ ☐   │
│   │ ۱۲ ماهه  │          │           │          │             │             │ ☐   │
│   └──────────┴──────────┴───────────┴──────────┴─────────────┴─────────────┴──────┘
│   ستون محاسبه‌شده (فقط نمایش): قیمت نهایی، نشان تخفیف، معادل ماهانه — همان چیزی که فروشگاه می‌بیند
│   [ذخیره]  — خطا: درصد > ۱۰۰، مبلغ ثابت > قیمت پایه، پایان < شروع
├ مشترکین: جستجو با موبایل/شناسه، فیلتر وضعیت، ستون «تا»، «فرصت‌های مصرف‌شده»
│   فایل مشترک: تاریخچهٔ خرید، مزایای مصرف‌شده، [ابطال] (با/بدون بازپرداخت + دلیل) [اعطای دستی]
├ تنظیمات: روشن/خاموش، متن شرایط، روزهای یادآوری، حالت بازپرداخت، «جمع شدن تخفیف اعضا با کد»، یارانهٔ ارسال فروشنده
└ گزارش: فروش اشتراک به تفکیک پلن و ماه، مشترکین فعال، نرخ تمدید، هزینهٔ مزایا (ارسال رایگان پلتفرم، تخفیف اعضا، امتیاز اعطایی) در برابر درآمد اشتراک
```
**باشگاه عمده:** سطح‌ها CRUD، لیست خریداران با سطح، خرید بازه و امتیاز، گزارش تخفیف داده‌شده؛ **تنظیمات امتیاز عمده:** روشن/خاموش، `b2b_toman_per_point` (نرخ عمدهٔ جدا از خرده)، سقف امتیاز هر سفارش عمده، امتیاز برای پیش‌فاکتور عمده، روزهای قطعی (اگر جدا از خرده لازم شد؛ پیش‌فرض همان N روز خرده)؛ در فرم جایزه: «قابل استفاده در سفارش عمده» (channel_scope). در «مشتریان» باشگاه: فیلتر کانال ردیف‌های ledger (خرده/عمده).
**برنامهٔ فروشندگان:** سطح‌ها (آستانه + مزایا)، لیست فروشندگان (سطح، متریک‌ها، override با دلیل)، **سطح‌های پلن پولی فروشنده + جدول ماتریس قیمت سطح × مدت (۱/۳/۱۲) با نوع/مقدار/بازهٔ تخفیف و ستون محاسبه‌شدهٔ قیمت نهایی/نشان/معادل ماهانه** (همان فرم ماتریس اشتراک مشتری)، پلن‌های فعال فروشندگان، کمپین فروشندهٔ جدید، بازپرداخت‌های ماه (پیش‌نمایش → [ثبت در مالی])، جایگاه‌های ویژه، فروشگاه‌های عضو لانژ.
**همکاری در فروش:** درخواست‌ها (تأیید/رد/تعلیق)، سطح‌ها، نرخ دسته‌ها، کمیسیون‌ها (فیلتر وضعیت؛ رد دستی با دلیل)، واریزها (ساخت دسته، CSV، ثبت مرجع)، گزارش ضدتقلب (کلیک‌های مشکوک، خودارجاعی).
همهٔ فرم‌ها: پیام خطای فارسی، لیست «موارد ناقص» قبل از روشن کردن (مثل isense که با کمبود ۴۲۲ می‌دهد).

### ۹.۳ پنل فروشنده (vendor-panel) — منوی جدید «باشگاه و رشد»
```
┌ وضعیت شما ───────────────────────────┐
│ سطح: نقره‌ای 🏅  ارزیابی بعدی: ۱ دی     │
│ تحویل ۹۰ روز: ۴۲/۵۰  ▓▓▓▓▓░            │  هر معیار با هدف سطح بعد [ETSY داشبورد]
│ لغو به تقصیر شما: ۱٫۲٪ (هدف ≤ …)       │
│ تأخیر: …   مرجوعی: …   امتیاز: ۴٫۶     │
│ مزایای فعلی: بازپرداخت X٪ کمیسیون، ۲ جایگاه ویژه │
└──────────────────────────────────────┘
تب‌ها: عضویت لانژ | همکاری در فروش | جایگاه ویژه | پلن ویژه | گزارش
```
- **عضویت لانژ:** وضعیت (عضو/نیست)، شرایط (هزینهٔ قیمت اعضا و ارسال رایگان با شماست، کمیسیون روی قیمت اعضا)، ☐ قبول، سوییچ «ارسال رایگان اعضا برای ارسال خودم»، «قیمت اعضا»: (الف) درصد گروهی → پیش‌نمایش روی پیشنهادها → اعمال؛ (ب) ستون «قیمت اعضا» در صفحهٔ پیشنهادها (`/offers`).
- **همکاری در فروش:** «کمیسیون اضافه برای همکاران» روی همه/دسته/کالا با تاریخ؛ گزارش فروش از همکاران و مبلغ کسرشده.
- **جایگاه ویژه:** سهمیهٔ باقی‌مانده، انتخاب کالا و محل (صفحهٔ اول/دسته)، تاریخ.
- **پلن ویژه:** همان چیدمان `/club/plans` مشتری: سوییچ مدت (۱ ماهه/۳ ماهه/۱۲ ماهه)، کارت هر سطح پلن با **قیمت اصلی خط‌خورده** (فقط با تخفیف فعال)، **قیمت نهایی**، **نشان تخفیف**، **معادل ماهانه**؛ پلن فعلی (سطح، تا تاریخ شمسی)، [خرید]/[تمدید] → درگاه → برگشت `${VENDOR_PANEL_URL}/club?paid=…`. قیمت‌ها فقط از سرور.
- **گزارش:** فروش به اعضا، تخفیف اعضا، ارسال‌های رایگان داده‌شده، فروش همکاران، بازپرداخت کمیسیون (با لینک به «مالی»).

### ۹.۴ پنل کریتور (creator-panel) — منوی جدید «همکاری در فروش»
```
┌ درآمد شما ───────────────────────────┐
│ در انتظار: ۱۲۰٬۰۰۰ │ قطعی: ۳۴۰٬۰۰۰     │
│ پرداخت: امتیاز ▾ (یا واریز به شبا)      │
│ سطح: برنزی — ۱۸ سفارش این ماه تا نقره‌ای │
└──────────────────────────────────────┘
[+ لینک جدید]  جستجوی کالا یا انتخاب ویدیوی خودم
لیست لینک‌ها: کالا/ویدیو، کلیک، سفارش، کمیسیون، [کپی]
گزارش: نمودار ساده ۳۰ روزه (کلیک، سفارش، کمیسیون)، جدول سفارش‌ها (بدون اطلاعات شخصی خریدار)
قوانین: ۱۸+، ممنوعیت خودارجاعی، پنجرهٔ انتساب، نرخ‌ها (جدول دسته‌ها از ادمین)
```
ویدیوهای تأییدشدهٔ کریتور: ستون «لینک خرید» خودکار.

---

## ۱۰. تصمیم‌هایی که فقط محمد مهدی می‌تواند بگیرد
1. عددهای قیمت ماتریس سطح × مدت (ساختارش را محمد مهدی تعیین کرده: چند سطح، هر کدام ۱/۳/۱۲ ماه، تخفیف جدا روی هر قیمت)، trial دارد یا نه، و متن شرایط/استرداد.
2. کدام مزایا در پلن‌ها روشن شوند (همه ساخته می‌شوند): تعداد ارسال رایگان در ماه یا آستانهٔ نامحدود؛ ضریب امتیاز؛ تخفیف اعضا (پلتفرم) یا فقط قیمت اعضا (فروشنده).
3. **ارسال رایگان روی ارسال فروشنده:** فقط فروشندهٔ داوطلب بپردازد (پیشنهاد من) یا پلتفرم یارانه بدهد؟
4. درصد/سقف سطح‌های عمده و نرخ امتیاز عمده.
5. فروشنده: آستانه‌های سطح، درصد بازپرداخت کمیسیون هر سطح، عددهای قیمت پلن پولی فروشنده (ساختارش مثل اشتراک مشتری قطعی شد: سطح × ۱/۳/۱۲)، کمپین فروشندهٔ جدید.
6. همکاری در فروش: نرخ پایهٔ هر دسته و سقف، پنجرهٔ انتساب، پاداش خرید مستقیم، پرداخت نقد یا فقط امتیاز، مشتری عادی هم همکار شود یا فقط کریتور/ناشر.
7. نسبت تبدیل کمیسیون به امتیاز (و ارزش ریالی هر امتیاز در جوایز).
8. متن‌های حقوقی: ۱۸+ و تبلیغ دخانیات توسط کریتورها ⚖ — نیاز به مشاور حقوقی.

---

## ۱۱. برنامهٔ PRهای نسخهٔ اول (کامل — تصمیم محمد مهدی: «نسخهٔ اول رو هم سعی کن کامل کامل بزنی»)
هر ردیف یک شاخه و یک PR قابل بازبینی است؛ همه «خاموش تحویل». هیچ مکانیزمی به بعد از نسخهٔ اول موکول نشده، جز موارد §۱۲.
| PR | شاخه | محتوا |
|---|---|---|
| P1 | `feat/club-p1-foundation` | سرویس club + DB + موتور امتیاز خرده **و عمده (نرخ جدا، کیف مشترک)** + قلاب‌های orders (feed با channel، کد با source و club_channel_scope) |
| P2 | `feat/club-p2-subscription` | اشتراک با **ماتریس سطح × مدت (۱/۳/۱۲)** و تخفیف هر قیمت + payments purpose + مزایا در checkout (ارسال رایگان، ضریب، کش‌بک، تخفیف اعضا، دسترسی زودتر) |
| P3 | `feat/club-p3-admin` | ادمین برنامهٔ A، اشتراک (ماتریس قیمت)، تنظیمات امتیاز عمده، مأموریت‌ها (تعریف) |
| P4 | `feat/club-p4-storefront` | فروشگاه: `/club/plans` (سوییچ مدت، خط‌خورده، نشان تخفیف، معادل ماهانه)، `/account/club` با تب مأموریت‌ها |
| P5 | `feat/club-p5-wholesale` | سطح‌های عمده، تخفیف عمده، نمایش امتیاز عمده در `/account/wholesale` |
| P6 | `feat/club-p6-sellers` | برنامهٔ فروشندگان: سطح ماهانه، بازپرداخت، پلن پولی، مشوق فروشندهٔ جدید، قیمت/ارسال اعضا، **تخفیف عمدهٔ فروشنده برای سطح‌های عمده**، جایگاه ویژهٔ سهمیه‌ای، **کمپین حراج فروشندگان (سبک فودپارتی: فروشنده با حداقل درصد تخفیف عضو می‌شود؛ بلوک «حراج فروشندگان» با زمان شروع/پایان)** |
| P7 | `feat/club-p7-affiliate` | همکاری در فروش: لینک، انتساب، کمیسیون دوبخشی، سطح، ویدیو، پرداخت امتیاز/نقد دستی، **همکاری هدفمند فروشنده ← کریتور (Targeted)** |
| P8 | `feat/club-p8-missions-smoke` | **مأموریت‌ها و چالش‌ها** (کامل) + smoke API + runbook + مانیتورینگ |

## ۱۲. چیزهایی که در نسخهٔ اول نمی‌آیند (و دلیل)
| مورد | دلیل |
|---|---|
| گردونه و قرعه‌کشی | ریسک حقوقی ⚖ (ممکن است مجوز بخواهد)؛ تصمیم قبلی: ساخته نشود |
| مزایدهٔ تبلیغاتی CPC (مثل Digikala Ads) | نیاز به سیستم حراج، شمارش کلیک معتبر و صورتحساب تبلیغاتی جدا؛ وابستگی و ریسک بالا. جایگاه ویژهٔ سهمیه‌ای در نسخهٔ اول هست |
| تمدید خودکار با کارت ذخیره‌شده/برداشت مستقیم | درگاه دخانیات کارت ذخیره‌شده/برداشت مستقیم ندارد → تمدید دستی + یادآوری |
| پرداخت اعتباری/چک خریداران عمده | درگاه فقط آنلاین؛ ریسک مالی |
| شرکای بیرونی اشتراک (فیلیمو و…) | وابسته به قرارداد و API شرکت بیرونی |
| «مهلت مرجوعی طولانی‌تر» برای اعضا | به قانون کالای پلمب‌شده و زمان تسویهٔ فروشنده (PAYABLE_AFTER_DAYS) وابسته است و منطق مرجوعی/تسویهٔ موجود را تغییر می‌دهد → پایداری |
