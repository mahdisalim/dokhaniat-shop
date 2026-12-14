"""Read-only projection of public site copy when seller pickup is unavailable.

The saved CMS payload is never modified. The administrator must see the raw
payload when editing, otherwise a later save could destroy their changes.
"""
from __future__ import annotations

from copy import deepcopy

import httpx

from app.config import settings
from app.internal_auth import internal_headers


def pickup_available() -> bool:
    """Ask checkout, the authority for new orders; a failure is unavailable."""
    try:
        for configured in (settings.orders_service_url, settings.vendor_service_url):
            base = configured.strip().rstrip("/")
            if not base:
                return False
            response = httpx.get(f"{base}/internal/capabilities/delivery", headers=internal_headers(), timeout=1.0)
            if response.status_code != 200 or response.json().get("vendor_pickup_enabled") is not True:
                return False
        return True
    except (httpx.HTTPError, ValueError, AttributeError):
        return False


# These substitutions preserve the other delivery methods in the default copy.
_EXACT = {
    "• تحویل حضوری: کالا را از فروشگاه فروشنده تحویل می‌گیرید.": "",
    "ارسال یا تحویل حضوری": "روش‌های ارسال",
    "از انبار بازارچه، با پیک و پست خودتان یا تحویل حضوری از فروشگاه.": "از انبار بازارچه یا با پیک و پست خودتان.",
    "ارسال از انبار بازارچه، ارسال توسط فروشنده یا تحویل از فروشگاه.": "ارسال از انبار بازارچه یا توسط فروشنده.",
    "بسته به فروشنده: ارسال از انبار بازارچه، ارسال توسط خود فروشنده یا تحویل حضوری از فروشگاه. روش‌های هر فروشنده در صفحهٔ کالا آمده است.": "بسته به فروشنده: ارسال از انبار بازارچه یا توسط خود فروشنده. روش‌های هر فروشنده در صفحهٔ کالا آمده است.",
    "هزینه و زمان ارسال در مرحلهٔ تسویه اعلام می‌شود. سفارش عمده هم با یکی از همین سه روش تحویل می‌شود؛ برای قیمت عمده از فرم «خرید عمده» استفاده کنید.": "هزینه و زمان ارسال در مرحلهٔ تسویه اعلام می‌شود. روش‌های قابل انتخاب سفارش عمده نیز هنگام ثبت سفارش نمایش داده می‌شوند.",
    "سیگار و سیگار برگ، قلیان و تنباکو، پاد و ویپ، پیپ و توتون؛ قیمت فروشنده‌ها را روی هر کالا مقایسه کنید و با ارسال یا تحویل حضوری بخرید.": "سیگار و سیگار برگ، قلیان و تنباکو، پاد و ویپ، پیپ و توتون؛ قیمت فروشنده‌ها را روی هر کالا مقایسه کنید و با روش‌های ارسال موجود بخرید.",
    "بازارچهٔ آنلاین دخانیات: سیگار و سیگار برگ، قلیان و تنباکو، پاد و ویپ، پیپ و توتون و لوازم جانبی از چند فروشنده؛ مقایسهٔ قیمت فروشنده‌ها روی هر کالا، ارسال یا تحویل حضوری. فروش فقط به افراد بالای ۱۸ سال.": "بازارچهٔ آنلاین دخانیات: سیگار و سیگار برگ، قلیان و تنباکو، پاد و ویپ، پیپ و توتون و لوازم جانبی از چند فروشنده؛ مقایسهٔ قیمت فروشنده‌ها روی هر کالا و روش‌های ارسال موجود. فروش فقط به افراد بالای ۱۸ سال.",
}
def public_copy(value, available: bool):
    """Project known delivery copy in site content, never arbitrary strings.

    Other CMS edits require an editorial review; they are not silently changed.
    """
    if available or not isinstance(value, dict):
        return value
    result = deepcopy(value)

    def replace_field(parent, key):
        if isinstance(parent, dict) and isinstance(parent.get(key), str):
            parent[key] = _EXACT.get(parent[key], parent[key])

    site = result.get("site") if isinstance(result.get("site"), dict) else {}
    replace_field(site.get("seo"), "description")
    home = result.get("home") if isinstance(result.get("home"), dict) else {}
    replace_field(home.get("hero"), "body")
    why = home.get("why_us") if isinstance(home.get("why_us"), dict) else {}
    for item in why.get("items", []) if isinstance(why.get("items"), list) else []:
        replace_field(item, "title")
        replace_field(item, "body")
    vendor_page = site.get("vendor_page") if isinstance(site.get("vendor_page"), dict) else {}
    for item in vendor_page.get("benefits", []) if isinstance(vendor_page.get("benefits"), list) else []:
        replace_field(item, "body")
    for page in site.get("pages", []) if isinstance(site.get("pages"), list) else []:
        if isinstance(page, dict) and page.get("slug") == "shipping" and isinstance(page.get("body"), list):
            page["body"] = [_EXACT.get(p, p) if isinstance(p, str) else p for p in page["body"]
                            if not (isinstance(p, str) and p in _EXACT and _EXACT[p] == "")]
    faq = result.get("faq") if isinstance(result.get("faq"), dict) else {}
    for group in faq.get("groups", []) if isinstance(faq.get("groups"), list) else []:
        if isinstance(group, dict) and group.get("id") == "shipping":
            for item in group.get("items", []) if isinstance(group.get("items"), list) else []:
                replace_field(item, "a")
    return result
