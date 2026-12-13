"""Read-only projection of public site copy when seller pickup is unavailable.

The saved CMS payload is never modified. The administrator must see the raw
payload when editing, otherwise a later save could destroy their changes.
"""
from __future__ import annotations

import re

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
_PICKUP = re.compile(r"حضوری|تحویل\s+(?:از|در)\s+(?:محل|فروشگاه)|دریافت\s+(?:از|در)\s+(?:محل|فروشگاه)")
_FALLBACK = "روش‌های قابل انتخاب هنگام ثبت سفارش نمایش داده می‌شوند."


def public_copy(value, available: bool):
    """Project JSON without mutating it; unknown pickup wording is hidden.

    Free-form wording still requires editorial review: no keyword matcher can
    reliably detect every possible implicit promise in arbitrary prose.
    """
    if available:
        return value
    if isinstance(value, str):
        return _EXACT.get(value, _FALLBACK if _PICKUP.search(value) else value)
    if isinstance(value, dict):
        return {key: public_copy(item, False) for key, item in value.items()}
    if isinstance(value, list):
        return [public_copy(item, False) for item in value if not (isinstance(item, str) and item in _EXACT and _EXACT[item] == "")]
    return value

