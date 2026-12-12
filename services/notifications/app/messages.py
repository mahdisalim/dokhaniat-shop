"""Canonical short Persian copy shared by email and Kavenegar Verify Lookup.

SMS templates can include vertical-specific brand text configured outside this service.
Email rendering substitutes ``{shop_name}`` from the white-label settings.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SmsSpec:
    template: str
    tokens: dict[str, str]


@dataclass(frozen=True)
class MessageSpec:
    text: str
    subject: str
    variables: tuple[str, ...]
    sms: SmsSpec | None = None
    variants: dict[str, "MessageSpec"] | None = None


def _sms(template: str, **tokens: str) -> SmsSpec:
    return SmsSpec(template, tokens)


MESSAGES: dict[str, MessageSpec] = {
    "order_placed": MessageSpec(
        "{shop_name}: سفارش {order_id} ثبت شد. کد پیگیری: {tracking_code}",
        "سفارش #{order_id} ثبت شد", ("order_id", "tracking_code", "total", "customer_name", "order_url"),
        _sms("order-placed", token="order_id", token2="tracking_code")),
    "order_status": MessageSpec(
        "{shop_name}: وضعیت سفارش {order_id} به «{status_fa}» تغییر کرد.",
        "وضعیت سفارش #{order_id}: {status_fa}", ("order_id", "status_fa", "tracking_code", "note"),
        variants={
            "cancelled": MessageSpec("{shop_name}: سفارش {order_id} لغو شد. جزئیات در حساب کاربری شماست.",
                                      "سفارش #{order_id} لغو شد", ("order_id",),
                                      _sms("order-cancelled", token="order_id")),
            "rejected": MessageSpec("{shop_name}: سفارش {order_id} لغو شد. جزئیات در حساب کاربری شماست.",
                                     "سفارش #{order_id} انجام نمی‌شود", ("order_id",),
                                     _sms("order-cancelled", token="order_id")),
        }),
    "suborder_status": MessageSpec(
        "{shop_name}: سفارش {order_id} {status_fa}.", "به‌روزرسانی سفارش #{order_id}",
        ("order_id", "suborder_id", "vendor_name", "status_fa", "tracking_code", "carrier", "order_url"),
        variants={
            "shipped": MessageSpec("{shop_name}: سفارش {order_id} ارسال شد. کد رهگیری مرسوله: {tracking_code}",
                                    "سفارش #{order_id} ارسال شد", ("order_id", "tracking_code"),
                                    _sms("order-shipped", token="order_id", token2="tracking_code")),
            "tracking_updated": MessageSpec("{shop_name}: کد رهگیری مرسوله سفارش {order_id} اصلاح شد: {tracking_code}",
                                             "کد رهگیری سفارش #{order_id} به‌روز شد", ("order_id", "tracking_code"),
                                             _sms("order-tracking-updated", token="order_id", token2="tracking_code")),
            "ready_for_pickup": MessageSpec("{shop_name}: سفارش {order_id} آماده تحویل حضوری است. کد پیگیری: {tracking_code}",
                                             "سفارش #{order_id} آمادهٔ تحویل حضوری است", ("order_id", "tracking_code"),
                                             _sms("order-ready-pickup", token="order_id", token2="tracking_code")),
            "cancelled": MessageSpec("{shop_name}: سفارش {order_id} لغو شد. جزئیات در حساب کاربری شماست.",
                                      "سفارش #{order_id} لغو شد", ("order_id",),
                                      _sms("order-cancelled", token="order_id")),
            "rejected": MessageSpec("{shop_name}: سفارش {order_id} لغو شد. جزئیات در حساب کاربری شماست.",
                                     "سفارش #{order_id} انجام نمی‌شود", ("order_id",),
                                     _sms("order-cancelled", token="order_id")),
        }),
    "wallet_topup": MessageSpec(
        "{shop_name}: کیف پول شما با مبلغ {amount} تومان شارژ شد.", "شارژ کیف پول تکمیل شد",
        ("amount", "wallet_url"), _sms("wallet-topup", token="amount")),
    "wallet_credit": MessageSpec(
        "{shop_name}: {amount} تومان به کیف پول شما اضافه شد.", "اعتبار کیف پول اضافه شد", ("amount", "wallet_url")),
    "consult_received": MessageSpec(
        "{shop_name}: درخواست {consult_id} شما ثبت شد. به‌زودی با شما تماس می‌گیریم.",
        "درخواست #{consult_id} دریافت شد", ("consult_id", "contact_name", "project_type_fa", "consult_url")),
    "quote_sent": MessageSpec(
        "{shop_name}: پیش‌فاکتور {quote_number} آماده است.", "پیش‌فاکتور {quote_number} آماده است",
        ("quote_number", "version", "consult_id", "quote_url")),
    "ticket_created": MessageSpec(
        "{shop_name}: تیکت {ticket_id} شما ثبت شد.", "تیکت #{ticket_id} ثبت شد", ("ticket_id", "subject", "ticket_url")),
    "ticket_replied": MessageSpec(
        "{shop_name}: پشتیبانی به تیکت {ticket_id} پاسخ داد.", "پاسخ جدید در تیکت #{ticket_id}",
        ("ticket_id", "subject", "reply_excerpt", "status_fa", "ticket_url", "customer_name"),
        _sms("ticket-replied", token="ticket_id")),
    "back_in_stock": MessageSpec(
        "{shop_name}: {product_name} دوباره موجود شد. کد کالا: {sku}", "موجودی کالا به‌روز شد",
        ("product_name", "sku", "product_url"), _sms("back-in-stock", token="sku", token10="product_name")),
    "vendor_new_suborder": MessageSpec(
        "{shop_name}: سفارش جدید {suborder_id} برای فروشگاه شما ثبت شد. مبلغ: {subtotal} تومان",
        "سفارش جدید #{suborder_id} برای فروشگاه شما", ("suborder_id", "subtotal", "order_id", "shop_name_vendor"),
        _sms("vendor-new-order", token="suborder_id", token2="subtotal")),
    "vendor_onboarding_status": MessageSpec(
        "{shop_name}: وضعیت فروشگاه شما: {status_fa} (کد {vendor_id})", "وضعیت فروشگاه شما: {status_fa}",
        ("vendor_id", "status_fa", "reason", "shop_name_vendor"),
        _sms("vendor-review-status", token="vendor_id", token10="status_fa")),
    "vendor_license_expired": MessageSpec(
        "{shop_name}: {license_fa} فروشگاه شما در تاریخ {expires_at} منقضی شد و فروش متوقف است.",
        "مجوز فروشگاه منقضی شد", ("expires_at", "license_fa", "shop_name_vendor"),
        _sms("vendor-license-expired", token="expires_at", token10="license_fa")),
    "vendor_license_expiring": MessageSpec(
        "{shop_name}: {license_fa} شما {days_left} روز دیگر منقضی می‌شود.", "یادآوری انقضای مجوز",
        ("license_fa", "days_left", "expires_at", "shop_name_vendor")),
    "vendor_wallet_debt_reminder": MessageSpec(
        "{shop_name}: بدهی کیف پول فروشگاه شما {debt_toman} تومان است.", "یادآوری بدهی کیف پول فروشگاه",
        ("debt_toman", "shop_name_vendor")),
    "vendor_return_update": MessageSpec(
        "{shop_name}: مرجوعی {return_id} (سفارش {order_id}): {status_fa}", "وضعیت مرجوعی #{return_id}",
        ("return_id", "order_id", "status_fa", "reason_fa", "shop_name_vendor")),
    "vendor_fulfilment_update": MessageSpec(
        "{shop_name}: زیرسفارش {suborder_id}: {status_fa}", "به‌روزرسانی زیرسفارش #{suborder_id}",
        ("suborder_id", "status_fa", "scheduled_for", "note", "shop_name_vendor")),
    "return_status": MessageSpec(
        "{shop_name}: درخواست مرجوعی {return_id} به وضعیت {status_fa} رسید.", "وضعیت مرجوعی #{return_id}",
        ("return_id", "status_fa", "reason", "order_id"),
        _sms("return-status", token="return_id", token10="status_fa"), variants={
            "refunded": MessageSpec("{shop_name}: مبلغ مرجوعی {return_id} بازپرداخت شد.",
                                     "بازپرداخت مرجوعی #{return_id}", ("return_id", "status_fa"),
                                     _sms("return-refunded", token="return_id")),
        }),
    "withdrawal_status": MessageSpec(
        "{shop_name}: درخواست برداشت {amount_toman} تومان: {status_fa}", "وضعیت درخواست برداشت",
        ("amount_toman", "status_fa", "withdrawal_id"), variants={
            "paid": MessageSpec("{shop_name}: برداشت {amount_toman} تومان به حساب شما واریز شد.",
                                 "برداشت شما واریز شد", ("amount_toman",), _sms("withdrawal-paid", token="amount_toman")),
            "rejected": MessageSpec("{shop_name}: درخواست برداشت {amount_toman} تومان رد شد. جزئیات در پنل شماست.",
                                     "درخواست برداشت رد شد", ("amount_toman",), _sms("withdrawal-rejected", token="amount_toman")),
        }),
    "creator_review_status": MessageSpec(
        "{shop_name}: نتیجهٔ بررسی {item_fa}: {status_fa}", "نتیجهٔ بررسی {item_fa}",
        ("item_fa", "status_fa", "reason")),
    "club_points_final": MessageSpec(
        "{shop_name}: {points} امتیاز باشگاه شما قطعی شد. موجودی: {balance}", "امتیاز باشگاه قطعی شد", ("points", "balance")),
    "club_points_expiring": MessageSpec(
        "{shop_name}: {points} امتیاز باشگاه شما تا {expires_at} منقضی می‌شود.", "امتیاز باشگاه در آستانهٔ انقضا", ("points", "expires_at")),
    "club_reward_code": MessageSpec(
        "{shop_name}: کد جایزهٔ «{reward_title}» شما: {code}", "کد جایزهٔ باشگاه شما", ("reward_title", "code")),
    "staff_new_order": MessageSpec(
        "سفارش جدید #{order_id}، مبلغ {total} تومان، مشتری: {customer_name}", "سفارش تازه برای بررسی", ("order_id", "total", "customer_name")),
    "staff_new_consult": MessageSpec(
        "درخواست تازه #{consult_id} از {contact_name} ({phone})", "درخواست تازه برای بررسی", ("consult_id", "contact_name", "phone", "project_type_fa")),
    "staff_new_ticket": MessageSpec(
        "تیکت تازه #{ticket_id}: {subject} از {customer_name}", "تیکت تازه برای بررسی", ("ticket_id", "subject", "customer_name")),
    "staff_alert": MessageSpec("{title}: {body}", "{title}", ("title", "body")),
    "staff_vendor_application": MessageSpec(
        "درخواست فروشگاه تازه از {shop_name_vendor} برای بررسی ثبت شد.", "درخواست فروشگاه تازه", ("shop_name_vendor", "vendor_id")),
    "staff_withdrawal_request": MessageSpec(
        "درخواست برداشت {amount_toman} تومان از {holder_type_fa} {holder_id} برای بررسی ثبت شد.",
        "درخواست برداشت تازه", ("amount_toman", "holder_type_fa", "holder_id", "withdrawal_id")),
    "account_security": MessageSpec(
        "{shop_name}: {action_fa} در حساب شما ساعت {time_hm} انجام شد. اگر شما نبودید فوراً با پشتیبانی تماس بگیرید.",
        "هشدار امنیتی حساب", ("action_fa", "time_hm"),
        _sms("account-security", token="time_hm", token10="action_fa")),
    "test": MessageSpec("{shop_name}: {message}", "پیام آزمایشی", ("message",)),
}


def spec_for(event: str, data: dict | None = None) -> MessageSpec | None:
    spec = MESSAGES.get(event)
    if not spec:
        return None
    values = data or {}
    variant = str(values.get("variant") or "").strip()
    if not variant and event == "order_status":
        status = str(values.get("status") or "").strip().lower()
        variant = status if status in {"cancelled", "rejected", "canceled"} else ""
        if variant == "canceled":
            variant = "cancelled"
    if variant and spec.variants:
        # A variant event must be explicitly catalogued. Falling back to its
        # generic template could send the wrong SMS for an unknown state.
        return spec.variants.get(variant)
    return spec


def sms_mapping(event: str, data: dict | None = None) -> dict | None:
    spec = spec_for(event, data)
    if not spec or not spec.sms:
        return None
    return {"template": spec.sms.template, "tokens": dict(spec.sms.tokens)}
