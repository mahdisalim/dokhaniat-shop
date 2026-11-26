"""Round 6: consultation / quote request types and per-type field validation.

Single source of truth for the storefront multi-step form (GET /consultations/types) and
for server-side validation of POST /consultations. Labels are Persian (storefront UI).
"""
from __future__ import annotations

from app.branding import BRAND_FA
from typing import Any


def _opt(*pairs: tuple[str, str]) -> list[dict]:
    return [{"value": v, "label_fa": l} for v, l in pairs]


STAGE = _opt(("design", "در مرحلهٔ طراحی"), ("construction", "در حال ساخت"),
             ("ready", "ساخته‌شده / در حال بهره‌برداری"), ("renovation", "بازسازی"))
CITY = {"key": "city", "kind": "text", "label_fa": "شهر", "required": True, "max_len": 64,
        "placeholder_fa": "مثلاً تهران"}

TYPES: dict[str, dict[str, Any]] = {
    "smart_home": {
        "label_fa": "خانه هوشمند",
        "intro_fa": "برای طراحی و اجرای خانهٔ هوشمند، چند مشخصهٔ کلی خانه را بگویید.",
        "auto_package": True,
        "steps": [
            {"title_fa": "مشخصات خانه", "fields": [
                {"key": "property_type", "kind": "select", "label_fa": "نوع ملک", "required": True,
                 "options": _opt(("apartment", "آپارتمان"), ("villa", "ویلا"), ("office", "دفتر کار"))},
                {"key": "area_sqm", "kind": "number", "label_fa": "متراژ تقریبی (متر مربع)", "required": True, "min": 20, "max": 5000},
                {"key": "stage", "kind": "select", "label_fa": "وضعیت ساختمان", "required": True, "options": STAGE},
            ]},
            {"title_fa": "نیازها", "fields": [
                {"key": "needs", "kind": "multi", "label_fa": "چه بخش‌هایی هوشمند شود؟", "required": True,
                 "options": _opt(("lighting", "روشنایی"), ("curtain", "پرده برقی"), ("hvac", "سرمایش و گرمایش"),
                                 ("security", "امنیت و دوربین"), ("remote", "کنترل از راه دور"), ("other", "سایر"))},
                CITY,
            ]},
        ],
    },
    "bms": {
        "label_fa": "سیستم مدیریت هوشمند ساختمان (BMS)",
        "intro_fa": "پروژهٔ BMS به بررسی فنی نیاز دارد؛ مشخصات کلی ساختمان را وارد کنید.",
        "steps": [
            {"title_fa": "مشخصات ساختمان", "fields": [
                {"key": "building_type", "kind": "select", "label_fa": "نوع ساختمان", "required": True,
                 "options": _opt(("office", "اداری"), ("commercial", "تجاری"), ("residential", "برج / مجتمع مسکونی"),
                                 ("medical", "درمانی"), ("public", "عمومی / آموزشی"), ("other", "سایر"))},
                {"key": "floors", "kind": "number", "label_fa": "تعداد طبقات", "required": True, "min": 1, "max": 200},
                {"key": "area_sqm", "kind": "number", "label_fa": "زیربنای تقریبی (متر مربع)", "required": False, "min": 50, "max": 1000000},
                {"key": "stage", "kind": "select", "label_fa": "وضعیت پروژه", "required": True, "options": STAGE},
            ]},
            {"title_fa": "سامانه‌ها", "fields": [
                {"key": "systems", "kind": "multi", "label_fa": "کدام سامانه‌ها مدیریت شوند؟", "required": True,
                 "options": _opt(("hvac", "سرمایش، گرمایش و تهویه"), ("lighting", "روشنایی"), ("pumps", "پمپ‌ها و موتورخانه"),
                                 ("energy", "پایش انرژی"), ("fire", "اعلام حریق"), ("access", "کنترل تردد"), ("elevator", "آسانسور"))},
                CITY,
            ]},
        ],
    },
    "hotel": {
        "label_fa": "هوشمندسازی هتل (GRMS)",
        "intro_fa": "برای پیشنهاد GRMS، ظرفیت و نیازهای هتل را مشخص کنید.",
        "steps": [
            {"title_fa": "مشخصات هتل", "fields": [
                {"key": "rooms_count", "kind": "number", "label_fa": "تعداد اتاق‌ها", "required": True, "min": 1, "max": 5000},
                {"key": "hotel_class", "kind": "select", "label_fa": "درجهٔ هتل", "required": False,
                 "options": _opt(("1-2", "۱ تا ۲ ستاره"), ("3", "۳ ستاره"), ("4", "۴ ستاره"), ("5", "۵ ستاره"), ("other", "هتل آپارتمان / اقامتگاه"))},
                {"key": "stage", "kind": "select", "label_fa": "وضعیت پروژه", "required": True,
                 "options": _opt(("new", "هتل نوساز"), ("renovation", "بازسازی هتل موجود"), ("operating", "در حال بهره‌برداری"))},
            ]},
            {"title_fa": "قابلیت‌ها", "fields": [
                {"key": "features", "kind": "multi", "label_fa": "قابلیت‌های مورد نیاز", "required": True,
                 "options": _opt(("key_card", "کارت هتلی و کنترل برق اتاق"), ("room_control", "کنترل روشنایی، پرده و تهویه"),
                                 ("room_status", "وضعیت اتاق (DND / MUR)"), ("pms", "اتصال به پذیرش / PMS"),
                                 ("energy", "صرفه‌جویی انرژی اتاق خالی"), ("lock", "قفل هوشمند درب"))},
                CITY,
            ]},
        ],
    },
    "building": {
        "label_fa": "تجهیزات ساختمان هوشمند",
        "intro_fa": "برای استعلام قیمت یا مشاورهٔ تجهیزات (کلید و پنل، ماژول، انرژی، امنیت و راهکارهای ویژه).",
        "steps": [
            {"title_fa": "پروژه", "fields": [
                {"key": "building_type", "kind": "select", "label_fa": "نوع ساختمان", "required": True,
                 "options": _opt(("apartment", "آپارتمان"), ("villa", "ویلا"), ("office", "اداری"), ("commercial", "تجاری"), ("hotel", "هتل"), ("other", "سایر"))},
                {"key": "interest", "kind": "multi", "label_fa": "به چه تجهیزاتی نیاز دارید؟", "required": True,
                 "options": _opt(("switches", "کلید و پنل هوشمند"), ("modules", "ماژول‌ها و کنترلرها"), ("energy", "مدیریت انرژی"),
                                 ("security", "امنیت و کنترل تردد"), ("special", "آینه هوشمند / موتور پرده"), ("other", "سایر"))},
            ]},
            {"title_fa": "جزئیات", "fields": [
                {"key": "quantity_note", "kind": "text", "label_fa": "تعداد یا مشخصات تقریبی", "required": False, "max_len": 300,
                 "placeholder_fa": "مثلاً ۱۲ کلید لمسی و ۴ ماژول رله"},
                CITY,
            ]},
        ],
    },
    "smart_lock": {
        "label_fa": "دستگیره هوشمند",
        "intro_fa": "برای استعلام قیمت دستگیرهٔ هوشمند، نوع کاربری و تعداد را بگویید.",
        "steps": [
            {"title_fa": "نیاز شما", "fields": [
                {"key": "usage", "kind": "select", "label_fa": "محل استفاده", "required": True,
                 "options": _opt(("home", "خانه"), ("office", "دفتر کار"), ("hotel", "هتل / اقامتگاه"), ("other", "سایر"))},
                {"key": "door_type", "kind": "select", "label_fa": "نوع درب", "required": True,
                 "options": _opt(("wood", "چوبی"), ("metal", "فلزی / ضدسرقت"), ("glass", "شیشه‌ای"), ("unknown", "مطمئن نیستم"))},
                {"key": "quantity", "kind": "number", "label_fa": "تعداد", "required": True, "min": 1, "max": 10000},
            ]},
            {"title_fa": "روش باز کردن", "fields": [
                {"key": "unlock", "kind": "multi", "label_fa": "روش‌های مورد علاقه", "required": False,
                 "options": _opt(("fingerprint", "اثر انگشت"), ("code", "رمز"), ("card", "کارت"), ("app", "اپلیکیشن"), ("key", "کلید مکانیکی پشتیبان"))},
                CITY,
            ]},
        ],
    },
    "industrial": {
        "label_fa": "هوشمندسازی صنعتی",
        "intro_fa": "پروژه‌های صنعتی پس از بررسی نیاز و بازدید پیشنهاد می‌شوند؛ اطلاعات کلی سایت را وارد کنید.",
        "steps": [
            {"title_fa": "سایت صنعتی", "fields": [
                {"key": "industry", "kind": "select", "label_fa": "نوع صنعت", "required": True,
                 "options": _opt(("manufacturing", "تولیدی / کارخانه"), ("mining", "معدن"), ("oil_gas", "نفت، گاز و پتروشیمی"),
                                 ("power", "نیروگاه و تأسیسات"), ("warehouse", "انبار و لجستیک"), ("other", "سایر"))},
                {"key": "solutions", "kind": "multi", "label_fa": "راهکارهای مورد نیاز", "required": True,
                 "options": _opt(("env", "پایش شرایط محیطی"), ("rtls", "موقعیت‌یابی نیروی انسانی (RTLS)"),
                                 ("asset", "ردیابی تجهیزات و دارایی‌ها"), ("dashboard", "نرم‌افزار و داشبورد مدیریتی"))},
            ]},
            {"title_fa": "مقیاس", "fields": [
                {"key": "headcount", "kind": "number", "label_fa": "تعداد تقریبی نیروی انسانی یا تجهیزات", "required": False, "min": 1, "max": 1000000},
                {"key": "site_area", "kind": "text", "label_fa": "وسعت سایت", "required": False, "max_len": 100, "placeholder_fa": "مثلاً ۲ هکتار یا ۳ سالن"},
                CITY,
            ]},
        ],
    },
    "solar": {
        "label_fa": "نیروگاه خورشیدی",
        "intro_fa": "برای امکان‌سنجی نیروگاه خورشیدی، نوع سامانه و میزان مصرف را مشخص کنید.",
        "steps": [
            {"title_fa": "نوع سامانه", "fields": [
                {"key": "system", "kind": "select", "label_fa": "نوع سامانه", "required": True,
                 "options": _opt(("hybrid", "سیستم خورشیدی هیبریدی"), ("commercial", "نیروگاه صنعتی و تجاری"),
                                 ("residential", "نیروگاه خانگی"), ("unknown", "نیاز به راهنمایی دارم"))},
                {"key": "location", "kind": "select", "label_fa": "محل نصب", "required": True,
                 "options": _opt(("roof", "پشت‌بام"), ("ground", "زمین"), ("unknown", "مطمئن نیستم"))},
            ]},
            {"title_fa": "مصرف و فضا", "fields": [
                {"key": "capacity_kw", "kind": "number", "label_fa": "ظرفیت مورد نظر (کیلووات) — اختیاری", "required": False, "min": 1, "max": 100000},
                {"key": "space_sqm", "kind": "number", "label_fa": "فضای در دسترس (متر مربع) — اختیاری", "required": False, "min": 1, "max": 10000000},
                {"key": "backup", "kind": "select", "label_fa": "برق پشتیبان در زمان قطعی لازم است؟", "required": False,
                 "options": _opt(("yes", "بله"), ("no", "خیر"))},
                CITY,
            ]},
        ],
    },
    "general": {
        "label_fa": "سایر / مشاورهٔ عمومی",
        "intro_fa": "سؤال یا نیاز خود را بنویسید تا کارشناسان " + BRAND_FA + " با شما تماس بگیرند.",
        "steps": [
            {"title_fa": "موضوع", "fields": [
                {"key": "topic", "kind": "text", "label_fa": "موضوع درخواست", "required": True, "max_len": 120},
                CITY,
            ]},
        ],
    },
}


# Marketplace-generic request types (any vertical). Copy can be adjusted per brand via BRAND_FA.
TYPES["vendor_lead"] = {
    "label_fa": "همکاری با ما / فروشنده شوید",
    "intro_fa": "اگر فروشگاه، عمده‌فروشی یا نمایندگی دارید و می‌خواهید محصولاتتان را در " + BRAND_FA
                + " بفروشید، مشخصات کلی کسب‌وکارتان را بفرستید تا برای ادامهٔ همکاری با شما تماس بگیریم.",
    "steps": [
        {"title_fa": "کسب‌وکار شما", "fields": [
            {"key": "business_name", "kind": "text", "label_fa": "نام فروشگاه یا شرکت", "required": True, "max_len": 120},
            {"key": "business_kind", "kind": "select", "label_fa": "نوع فعالیت", "required": True,
             "options": _opt(("retail", "فروشگاه خرده‌فروشی"), ("wholesale", "عمده‌فروش / پخش"),
                             ("importer", "واردکننده / نمایندگی رسمی"), ("producer", "تولیدکننده"), ("other", "سایر"))},
            {"key": "license", "kind": "select", "label_fa": "مجوز فعالیت", "required": True,
             "options": _opt(("yes", "مجوز / پروانهٔ کسب دارم"), ("in_progress", "در حال اخذ مجوز"), ("no", "ندارم"))},
        ]},
        {"title_fa": "محصولات و ارسال", "fields": [
            {"key": "categories_note", "kind": "text", "label_fa": "چه محصولاتی عرضه می‌کنید؟", "required": True, "max_len": 300,
             "placeholder_fa": "مثلاً تنباکوی قلیان، ذغال و لوازم قلیان"},
            # Sales channel (pricing model) — separate from delivery modes below.
            {"key": "sales_channel", "kind": "select", "label_fa": "به چه کسانی می‌فروشید؟", "required": False,
             "options": _opt(("retail", "مشتری تکی (خرده)"), ("wholesale", "فروشگاه و کافه (عمده)"), ("both", "هر دو"))},
            {"key": "fulfillment", "kind": "multi", "label_fa": "روش‌های تحویل", "required": False,
             "options": _opt(("platform", "ارسال از انبار بازارچه"), ("own_shipping", "ارسال توسط خودم"),
                             ("pickup", "تحویل حضوری از فروشگاه"))},
            CITY,
        ]},
    ],
}
TYPES["wholesale"] = {
    "label_fa": "خرید عمده",
    "intro_fa": "برای خرید عمده یا سفارش برای فروشگاه و کافه، محصول و تعداد تقریبی را بنویسید.",
    "steps": [
        {"title_fa": "سفارش عمده", "fields": [
            {"key": "items_note", "kind": "text", "label_fa": "محصول و تعداد تقریبی", "required": True, "max_len": 300},
            {"key": "buyer_kind", "kind": "select", "label_fa": "خریدار", "required": True,
             "options": _opt(("shop", "فروشگاه"), ("cafe", "کافه / لانژ"), ("company", "شرکت"), ("other", "سایر"))},
            CITY,
        ]},
    ],
}
TYPES["product_inquiry"] = {
    "label_fa": "استعلام موجودی یا قیمت کالا",
    "intro_fa": "نام کالا یا برندی را که دنبالش هستید بنویسید تا موجودی و قیمت را از فروشنده‌ها استعلام کنیم.",
    "steps": [
        {"title_fa": "کالا", "fields": [
            {"key": "product_note", "kind": "text", "label_fa": "نام کالا / برند", "required": True, "max_len": 200},
            CITY,
        ]},
    ],
}

_ALL_ORDER = ["product_inquiry", "wholesale", "vendor_lead", "smart_home", "bms", "hotel", "building", "smart_lock",
              "industrial", "solar", "general"]


def enabled_types() -> list[str]:
    """CONSULT_TYPES (comma list, config) selects which request types the storefront offers.
    Empty -> every type (legacy behaviour). Unknown keys are ignored; "general" is always kept."""
    import os
    raw = [x.strip() for x in (os.environ.get("CONSULT_TYPES") or "").split(",") if x.strip()]
    keys = [k for k in raw if k in TYPES] or list(_ALL_ORDER)
    if "general" not in keys:
        keys.append("general")
    return keys


def public_types() -> list[dict]:
    return [{"key": k, **TYPES[k]} for k in enabled_types()]


def label_for(project_type: str) -> str:
    return (TYPES.get(project_type) or TYPES["general"])["label_fa"]


def _fields(project_type: str) -> list[dict]:
    return [f for st in TYPES[project_type]["steps"] for f in st["fields"]]


def validate_details(project_type: str, details: dict | None, *, relaxed: bool = False) -> tuple[dict, dict[str, str]]:
    """Return (clean_details, errors{key: message_fa}). Unknown keys are dropped.

    relaxed=True (builder package attached): required flags are not enforced; values still checked.
    """
    if project_type not in TYPES:
        return {}, {"project_type": "نوع پروژه نامعتبر است"}
    details = details or {}
    clean: dict[str, Any] = {}
    errors: dict[str, str] = {}
    for f in _fields(project_type):
        key, kind = f["key"], f["kind"]
        raw = details.get(key)
        empty = raw is None or raw == "" or raw == []
        if empty:
            if f.get("required") and not relaxed:
                errors[key] = f"«{f['label_fa']}» را وارد کنید"
            continue
        if kind == "select":
            allowed = {o["value"] for o in f["options"]}
            if str(raw) not in allowed:
                errors[key] = f"گزینهٔ «{f['label_fa']}» نامعتبر است"
                continue
            clean[key] = str(raw)
        elif kind == "multi":
            if not isinstance(raw, list):
                raw = [raw]
            allowed = {o["value"] for o in f["options"]}
            vals = [str(v) for v in raw]
            bad = [v for v in vals if v not in allowed]
            if bad:
                errors[key] = f"گزینهٔ «{f['label_fa']}» نامعتبر است"
                continue
            clean[key] = sorted(set(vals), key=vals.index)
        elif kind == "number":
            try:
                DIG = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
                num = float(str(raw).translate(DIG).replace(",", ""))
            except ValueError:
                errors[key] = f"«{f['label_fa']}» باید عدد باشد"
                continue
            if num < f.get("min", 0) or num > f.get("max", 10**12):
                errors[key] = f"«{f['label_fa']}» باید بین {f.get('min', 0)} و {f.get('max')} باشد"
                continue
            clean[key] = int(num) if num.is_integer() else num
        else:  # text
            s = str(raw).strip()
            if len(s) > f.get("max_len", 500):
                errors[key] = f"«{f['label_fa']}» بیش از حد طولانی است"
                continue
            if s:
                clean[key] = s
            elif f.get("required") and not relaxed:
                errors[key] = f"«{f['label_fa']}» را وارد کنید"
    return clean, errors


def describe(project_type: str, details: dict) -> list[dict]:
    """Human-readable [{label_fa, value_fa}] for admin."""
    if project_type not in TYPES:
        return []
    out = []
    for f in _fields(project_type):
        if f["key"] not in details:
            continue
        v = details[f["key"]]
        if f["kind"] in ("select", "multi"):
            m = {o["value"]: o["label_fa"] for o in f["options"]}
            vals = v if isinstance(v, list) else [v]
            text = "، ".join(m.get(str(x), str(x)) for x in vals)
        else:
            text = str(v)
        out.append({"key": f["key"], "label_fa": f["label_fa"], "value_fa": text})
    return out
