"""Built-in Persian templates (RTL HTML + text) and rendering.

Placeholders are {name}. Admin overrides live in the `templates` table; a
missing row means the default below. Variables are HTML-escaped in the HTML
part, so customer input can never inject markup into an email.
"""
from __future__ import annotations

import html
import re
from urllib.parse import urlsplit

from sqlalchemy.orm import Session

from app.config import settings
from app.messages import MESSAGES, spec_for
from app.models import Template

CHANNELS = ("email", "sms")
_VAR = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}")

# event -> metadata. audience: who receives it. vars: documented placeholders.
EVENTS: dict[str, dict] = {
    "otp_signup": {"label": "کد تأیید ثبت‌نام", "audience": "customer", "vars": ["code", "ttl_min"]},
    "otp_login": {"label": "کد ورود", "audience": "customer", "vars": ["code", "ttl_min"]},
    "otp_add_identifier": {"label": "کد تأیید ایمیل/موبایل جدید", "audience": "customer", "vars": ["code", "ttl_min"]},
    "otp_reset": {"label": "کد بازیابی رمز عبور", "audience": "customer", "vars": ["code", "ttl_min"]},
    "order_placed": {"label": "ثبت سفارش (مشتری)", "audience": "customer",
                     "vars": ["order_id", "total", "tracking_code", "order_url", "customer_name"]},
    "order_status": {"label": "تغییر وضعیت سفارش (مشتری)", "audience": "customer",
                     "vars": ["order_id", "status_fa", "tracking_code", "note", "order_url", "customer_name"]},
    "wallet_topup": {"label": "شارژ کیف پول مشتری", "audience": "customer",
                     "vars": ["amount", "wallet_url"]},
    "consult_received": {"label": "دریافت درخواست (مشتری)", "audience": "customer",
                         "vars": ["consult_id", "contact_name", "project_type_fa", "consult_url"]},
    "quote_sent": {"label": "ارسال پیش‌فاکتور (مشتری)", "audience": "customer",
                   "vars": ["quote_number", "version", "consult_id", "quote_url"]},
    "ticket_created": {"label": "ثبت تیکت (مشتری)", "audience": "customer",
                       "vars": ["ticket_id", "subject", "ticket_url", "customer_name"]},
    "ticket_replied": {"label": "پاسخ به تیکت (مشتری)", "audience": "customer",
                       "vars": ["ticket_id", "subject", "reply_excerpt", "status_fa", "ticket_url", "customer_name"]},
    "staff_new_order": {"label": "سفارش جدید (تیم)", "audience": "staff",
                        "vars": ["order_id", "total", "customer_name", "admin_url"]},
    "staff_new_consult": {"label": "درخواست جدید (تیم)", "audience": "staff",
                          "vars": ["consult_id", "contact_name", "phone", "email", "project_type_fa",
                                   "section", "visit_date", "details", "note", "admin_url"]},
    "staff_new_ticket": {"label": "تیکت جدید (تیم)", "audience": "staff",
                         "vars": ["ticket_id", "subject", "category_fa", "excerpt", "customer_name", "admin_url"]},
    "staff_alert": {"label": "اعلان عمومی تیم (پیش‌فاکتور، پاسخ مشتری و …)", "audience": "staff",
                    "vars": ["title", "body", "admin_url"]},
    "vendor_new_suborder": {"label": "سفارش جدید (فروشنده)", "audience": "vendor",
                            "vars": ["suborder_id", "order_id", "shop_name_vendor", "item_count", "subtotal",
                                     "fulfillment_fa", "panel_url"]},
    "vendor_onboarding_status": {"label": "وضعیت ثبت‌نام / فروش (فروشنده)", "audience": "vendor",
                                 "vars": ["shop_name_vendor", "status_fa", "reason", "panel_url"]},
    "vendor_license_expiring": {"label": "یادآوری انقضای مجوز (فروشنده)", "audience": "vendor",
                                "vars": ["shop_name_vendor", "license_fa", "expires_at", "days_left", "panel_url"]},
    "vendor_license_expired": {"label": "انقضای مجوز (فروشنده)", "audience": "vendor",
                               "vars": ["shop_name_vendor", "license_fa", "expires_at", "panel_url"]},
    "vendor_wallet_debt_reminder": {"label": "یادآوری بدهی کیف پول (فروشنده)", "audience": "vendor",
                                    "vars": ["shop_name_vendor", "debt_toman", "panel_url"]},
    "vendor_return_update": {"label": "درخواست مرجوعی (فروشنده)", "audience": "vendor",
                             "vars": ["shop_name_vendor", "return_id", "order_id", "status_fa", "reason_fa", "panel_url"]},
    "vendor_fulfilment_update": {"label": "تحویل به انبار فروشگاه (فروشنده)", "audience": "vendor",
                                 "vars": ["shop_name_vendor", "suborder_id", "status_fa", "scheduled_for", "note", "panel_url"]},
    "vendor_email_verify": {"label": "کد تأیید ایمیل اعلان‌ها (فروشنده)", "audience": "vendor",
                            "vars": ["code", "ttl_min", "shop_name_vendor"]},
    "suborder_status": {"label": "تغییر وضعیت زیرسفارش (مشتری)", "audience": "customer",
                         "vars": ["order_id", "suborder_id", "vendor_name", "status_fa", "tracking_code", "carrier", "order_url", "variant"]},
    "return_status": {"label": "وضعیت مرجوعی (مشتری)", "audience": "customer",
                       "vars": ["return_id", "status_fa", "reason", "order_id", "variant"]},
    "withdrawal_status": {"label": "وضعیت درخواست برداشت", "audience": "vendor",
                           "vars": ["amount_toman", "status_fa", "withdrawal_id", "variant"]},
    "creator_review_status": {"label": "نتیجهٔ بررسی تولیدکننده", "audience": "creator",
                               "vars": ["item_fa", "status_fa", "reason"]},
    "staff_vendor_application": {"label": "درخواست فروشگاه برای بررسی", "audience": "staff",
                                 "vars": ["shop_name_vendor", "vendor_id", "admin_url"]},
    "staff_withdrawal_request": {"label": "درخواست برداشت برای بررسی", "audience": "staff",
                                 "vars": ["amount_toman", "holder_type_fa", "holder_id", "withdrawal_id", "admin_url"]},
    "account_security": {"label": "هشدار امنیتی حساب", "audience": "customer", "vars": ["action_fa", "time_hm"]},
    "club_points_final": {"label": "قطعی شدن امتیاز باشگاه", "audience": "customer", "vars": ["points", "balance"]},
    "club_points_expiring": {"label": "نزدیک شدن انقضای امتیاز باشگاه", "audience": "customer", "vars": ["points", "expires_at"]},
    "club_reward_code": {"label": "کد جایزه باشگاه", "audience": "customer", "vars": ["code", "reward_title"]},
    "test": {"label": "پیام آزمایشی", "audience": "test", "vars": ["message"]},
}

_OTP_HTML = (
    "<p>سلام،</p>"
    "<p>{intro}</p>"
    '<p style="font-size:28px;font-weight:700;letter-spacing:6px;direction:ltr;text-align:center;'
    'background:#fbf7f2;border-radius:12px;padding:14px 0;margin:18px 0;color:#a67730">{code}</p>'
    "<p>این کد تا {ttl_min} دقیقه معتبر است. آن را در اختیار هیچ‌کس قرار ندهید.</p>"
    '<p style="color:#877868;font-size:13px">اگر شما این درخواست را نداده‌اید، این پیام را نادیده بگیرید.</p>'
)


def _otp(subject: str, intro: str, sms_label: str) -> dict:
    return {
        "email": {"subject": subject,
                  "text": intro + "\nکد: {code}\nاعتبار: {ttl_min} دقیقه. این کد را به کسی ندهید.",
                  "html": _OTP_HTML.replace("{intro}", intro)},
        "sms": {"subject": "", "text": sms_label + ": {code}\n{shop_name}", "html": ""},
    }


DEFAULTS: dict[str, dict[str, dict]] = {
    "otp_signup": _otp("کد تأیید ثبت‌نام در {shop_name}", "برای تکمیل ثبت‌نام در فروشگاه {shop_name}، کد زیر را وارد کنید:", "کد تأیید ثبت‌نام {shop_name}"),
    "otp_login": _otp("کد ورود به {shop_name}", "کد ورود شما به فروشگاه {shop_name}:", "کد ورود {shop_name}"),
    "vendor_email_verify": _otp("تأیید ایمیل اعلان‌های فروشگاه در {shop_name}", "برای دریافت اعلان‌های فروشگاه «{shop_name_vendor}» با ایمیل، کد زیر را در پنل فروشندگان وارد کنید:", "کد تأیید ایمیل {shop_name}"),
    "otp_add_identifier": _otp("تأیید شناسه جدید در {shop_name}", "برای تأیید این ایمیل/شماره در حساب {shop_name}، کد زیر را وارد کنید:", "کد تأیید شناسه {shop_name}"),
    "otp_reset": _otp("بازیابی رمز عبور {shop_name}", "برای تعیین رمز عبور جدید، کد زیر را وارد کنید:", "کد بازیابی رمز {shop_name}"),
    "order_placed": {
        "email": {"subject": "سفارش #{order_id} ثبت شد",
                  "text": "{customer_name} عزیز، سفارش #{order_id} با مبلغ {total} تومان ثبت شد.\nکد پیگیری: {tracking_code}\nپیگیری سفارش: {order_url}",
                  "html": "<p>{customer_name} عزیز،</p><p>سفارش <b>#{order_id}</b> با مبلغ <b>{total} تومان</b> ثبت شد و پس از بررسی، پذیرش آن به شما اطلاع داده می‌شود.</p>"
                          "<p>کد پیگیری: <b dir=\"ltr\">{tracking_code}</b></p>{button:order_url:مشاهده سفارش}"},
        "sms": {"subject": "", "text": "سفارش #{order_id} در {shop_name} ثبت شد. کد پیگیری: {tracking_code}", "html": ""},
    },
    "order_status": {
        "email": {"subject": "وضعیت سفارش #{order_id}: {status_fa}",
                  "text": "{customer_name} عزیز، وضعیت سفارش #{order_id} به «{status_fa}» تغییر کرد.\n{note}\nکد پیگیری: {tracking_code}\n{order_url}",
                  "html": "<p>{customer_name} عزیز،</p><p>وضعیت سفارش <b>#{order_id}</b> به <b>«{status_fa}»</b> تغییر کرد.</p>"
                          "<p>{note}</p><p>کد پیگیری: <b dir=\"ltr\">{tracking_code}</b></p>{button:order_url:مشاهده سفارش}"},
        "sms": {"subject": "", "text": "سفارش #{order_id} {shop_name}: {status_fa}. کد پیگیری: {tracking_code}", "html": ""},
    },
    "wallet_topup": {
        "email": {"subject": "شارژ کیف پول شما تکمیل شد",
                  "text": "کیف پول شما با مبلغ {amount} تومان شارژ شد.\nموجودی و جزئیات: {wallet_url}",
                  "html": "<p>کیف پول شما با مبلغ <b>{amount} تومان</b> شارژ شد.</p>{button:wallet_url:مشاهده کیف پول}"},
        "sms": {"subject": "", "text": "کیف پول شما با مبلغ {amount} تومان شارژ شد.", "html": ""},
    },
    "consult_received": {
        "email": {"subject": "درخواست #{consult_id} دریافت شد",
                  "text": "{contact_name} عزیز، درخواست شما ({project_type_fa}) با شماره #{consult_id} ثبت شد. همکاران ما به‌زودی با شما تماس می‌گیرند.\n{consult_url}",
                  "html": "<p>{contact_name} عزیز،</p><p>درخواست شما برای <b>{project_type_fa}</b> با شماره <b>#{consult_id}</b> ثبت شد.</p>"
                          "<p>کارشناسان {shop_name} به‌زودی برای هماهنگی با شما تماس می‌گیرند.</p>{button:consult_url:پیگیری درخواست}"},
        "sms": {"subject": "", "text": "درخواست #{consult_id} در {shop_name} ثبت شد. به‌زودی با شما تماس می‌گیریم.", "html": ""},
    },
    "quote_sent": {
        "email": {"subject": "پیش‌فاکتور {quote_number} آماده است",
                  "text": "پیش‌فاکتور {quote_number} (نسخه {version}) برای درخواست #{consult_id} آماده است.\n{quote_url}",
                  "html": "<p>سلام،</p><p>پیش‌فاکتور <b dir=\"ltr\">{quote_number}</b> (نسخه {version}) برای درخواست <b>#{consult_id}</b> آماده شد.</p>"
                          "{button:quote_url:مشاهده پیش‌فاکتور}"},
        "sms": {"subject": "", "text": "پیش‌فاکتور {quote_number} {shop_name} ارسال شد. برای مشاهده وارد حساب خود شوید.", "html": ""},
    },
    "ticket_created": {
        "email": {"subject": "تیکت #{ticket_id} ثبت شد: {subject}",
                  "text": "{customer_name} عزیز، تیکت #{ticket_id} با موضوع «{subject}» ثبت شد. پاسخ پشتیبانی را از همین ایمیل و حساب کاربری دریافت می‌کنید.\n{ticket_url}",
                  "html": "<p>{customer_name} عزیز،</p><p>تیکت <b>#{ticket_id}</b> با موضوع <b>«{subject}»</b> ثبت شد.</p>"
                          "<p>پاسخ پشتیبانی به شما اطلاع داده می‌شود.</p>{button:ticket_url:مشاهده تیکت}"},
        "sms": {"subject": "", "text": "تیکت #{ticket_id} در {shop_name} ثبت شد.", "html": ""},
    },
    "ticket_replied": {
        "email": {"subject": "پاسخ جدید در تیکت #{ticket_id}",
                  "text": "{customer_name} عزیز، پشتیبانی {shop_name} به تیکت #{ticket_id} («{subject}») پاسخ داد:\n\n{reply_excerpt}\n\nوضعیت: {status_fa}\n{ticket_url}",
                  "html": "<p>{customer_name} عزیز،</p><p>پشتیبانی {shop_name} به تیکت <b>#{ticket_id}</b> («{subject}») پاسخ داد:</p>"
                          '<blockquote style="margin:12px 0;padding:10px 14px;background:#fcf9f5;border-right:4px solid #a67730;border-radius:8px">{reply_excerpt}</blockquote>'
                          "<p>وضعیت: {status_fa}</p>{button:ticket_url:مشاهده و پاسخ}"},
        "sms": {"subject": "", "text": "پاسخ جدید در تیکت #{ticket_id} {shop_name}. برای مشاهده وارد حساب خود شوید.", "html": ""},
    },
    "vendor_new_suborder": {
        "email": {"subject": "سفارش جدید #{suborder_id} برای {shop_name_vendor}",
                  "text": "سفارش جدید #{suborder_id} (سفارش مشتری #{order_id}) پرداخت شد.\nتعداد اقلام: {item_count}\nمبلغ: {subtotal} تومان\nنحوه تحویل: {fulfillment_fa}\nلطفاً آن را در پنل فروشندگان بپذیرید.\n{panel_url}",
                  "html": "<p>سفارش جدید <b>#{suborder_id}</b> (سفارش مشتری #{order_id}) برای <b>{shop_name_vendor}</b> پرداخت شد.</p>"
                          "<p>تعداد اقلام: {item_count}<br>مبلغ: <b>{subtotal} تومان</b><br>نحوه تحویل: {fulfillment_fa}</p>"
                          "<p>لطفاً آن را در پنل فروشندگان بپذیرید.</p>{button:panel_url:باز کردن پنل فروشنده}"},
        "sms": {"subject": "", "text": "سفارش جدید #{suborder_id} در پنل فروشندگان {shop_name} — {subtotal} تومان", "html": ""},
    },
    "vendor_onboarding_status": {
        "email": {"subject": "وضعیت فروشگاه {shop_name_vendor}: {status_fa}",
                  "text": "وضعیت فروشگاه شما: {status_fa}\n{reason}\n{panel_url}",
                  "html": "<p>وضعیت فروشگاه <b>{shop_name_vendor}</b>: <b>{status_fa}</b></p><p>{reason}</p>{button:panel_url:باز کردن پنل فروشنده}"},
        "sms": {"subject": "", "text": "وضعیت فروشگاه {shop_name_vendor}: {status_fa}", "html": ""},
    },
    "vendor_license_expiring": {
        "email": {"subject": "یادآوری: {license_fa} تا {days_left} روز دیگر منقضی می‌شود",
                  "text": "{license_fa} فروشگاه {shop_name_vendor} در تاریخ {expires_at} منقضی می‌شود ({days_left} روز مانده). برای ادامهٔ فروش مجوز تمدیدشده را بارگذاری کنید.\n{panel_url}",
                  "html": "<p><b>{license_fa}</b> فروشگاه <b>{shop_name_vendor}</b> در تاریخ {expires_at} منقضی می‌شود ({days_left} روز مانده).</p><p>برای ادامهٔ فروش، مجوز تمدیدشده را در پنل بارگذاری کنید.</p>{button:panel_url:بارگذاری مجوز}"},
        "sms": {"subject": "", "text": "{license_fa} شما {days_left} روز دیگر منقضی می‌شود؛ مجوز تمدیدشده را در پنل بارگذاری کنید.", "html": ""},
    },
    "vendor_license_expired": {
        "email": {"subject": "{license_fa} منقضی شد — فروش متوقف است",
                  "text": "{license_fa} فروشگاه {shop_name_vendor} در تاریخ {expires_at} منقضی شد و فروش تا تأیید مجوز جدید متوقف است.\n{panel_url}",
                  "html": "<p><b>{license_fa}</b> فروشگاه <b>{shop_name_vendor}</b> منقضی شد و فروش تا تأیید مجوز جدید متوقف است.</p>{button:panel_url:بارگذاری مجوز جدید}"},
        "sms": {"subject": "", "text": "{license_fa} شما منقضی شد و فروش متوقف است؛ مجوز جدید را در پنل بارگذاری کنید.", "html": ""},
    },
    "vendor_wallet_debt_reminder": {
        "email": {"subject": "یادآوری بدهی کیف پول فروشگاه {shop_name_vendor}",
                  "text": "ماندهٔ بدهی کیف پول فروشگاه {shop_name_vendor} برابر {debt_toman} تومان است. برای بررسی و تسویه وارد پنل فروشنده شوید.\n{panel_url}",
                  "html": "<p>ماندهٔ بدهی کیف پول فروشگاه <b>{shop_name_vendor}</b> برابر <b>{debt_toman} تومان</b> است.</p>{button:panel_url:بررسی کیف پول}"},
        "sms": {"subject": "", "text": "بدهی کیف پول فروشگاه {shop_name_vendor}: {debt_toman} تومان. برای بررسی وارد پنل فروشنده شوید.", "html": ""},
    },
    "vendor_return_update": {
        "email": {"subject": "مرجوعی #{return_id} — {status_fa}",
                  "text": "درخواست مرجوعی #{return_id} (سفارش #{order_id}) برای {shop_name_vendor}: {status_fa}\nدلیل: {reason_fa}\n{panel_url}",
                  "html": "<p>درخواست مرجوعی <b>#{return_id}</b> (سفارش #{order_id}) برای <b>{shop_name_vendor}</b>: <b>{status_fa}</b></p>"
                          "<p>دلیل: {reason_fa}</p>{button:panel_url:بررسی در پنل فروشنده}"},
        "sms": {"subject": "", "text": "مرجوعی #{return_id} در پنل فروشندگان {shop_name}: {status_fa}", "html": ""},
    },
    "vendor_fulfilment_update": {
        "email": {"subject": "زیرسفارش #{suborder_id}: {status_fa}",
                  "text": "زیرسفارش #{suborder_id} فروشگاه {shop_name_vendor}: {status_fa}\n{scheduled_for}\n{note}\n{panel_url}",
                  "html": "<p>زیرسفارش <b>#{suborder_id}</b> فروشگاه <b>{shop_name_vendor}</b>: <b>{status_fa}</b></p>"
                          "<p>{scheduled_for}</p><p>{note}</p>{button:panel_url:باز کردن پنل فروشنده}"},
        "sms": {"subject": "", "text": "زیرسفارش #{suborder_id}: {status_fa} — {shop_name}", "html": ""},
    },
    "staff_new_order": {
        "email": {"subject": "سفارش جدید #{order_id} — {total} تومان",
                  "text": "مشتری: {customer_name}\nمبلغ: {total} تومان — در انتظار پذیرش\n{admin_url}",
                  "html": "<p>در انتظار پذیرش است.</p><p>مشتری: {customer_name}<br>مبلغ: <b>{total} تومان</b></p>{button:admin_url:باز کردن در پنل}"},
        "sms": {"subject": "", "text": "سفارش جدید #{order_id}. مبلغ {total} تومان — در انتظار پذیرش", "html": ""},
    },
    "staff_new_consult": {
        "email": {"subject": "درخواست جدید #{consult_id} — {project_type_fa}",
                  "text": "نام: {contact_name}\nموبایل: {phone}\nایمیل: {email}\nنوع درخواست: {project_type_fa}\nبخش: {section}\nزمان بازدید: {visit_date}\n\nجزئیات:\n{details}\n\nتوضیحات: {note}\n{admin_url}",
                  "html": ""
                          '<table style="border-collapse:collapse;width:100%;font-size:14px">'
                          '<tr><td style="padding:4px 0;color:#877868;width:120px">نام</td><td>{contact_name}</td></tr>'
                          '<tr><td style="padding:4px 0;color:#877868">موبایل</td><td dir="ltr" style="text-align:right">{phone}</td></tr>'
                          '<tr><td style="padding:4px 0;color:#877868">ایمیل</td><td dir="ltr" style="text-align:right">{email}</td></tr>'
                          '<tr><td style="padding:4px 0;color:#877868">نوع درخواست</td><td>{project_type_fa}</td></tr>'
                          '<tr><td style="padding:4px 0;color:#877868">بخش</td><td>{section}</td></tr>'
                          '<tr><td style="padding:4px 0;color:#877868">زمان بازدید</td><td>{visit_date}</td></tr>'
                          "</table>"
                          '<p style="margin-top:14px"><b>جزئیات</b></p><p style="background:#fcf9f5;border-radius:8px;padding:10px 14px">{details}</p>'
                          "<p><b>توضیحات:</b> {note}</p>{button:admin_url:باز کردن در پنل}"},
        "sms": {"subject": "", "text": "درخواست جدید #{consult_id}: {contact_name} {phone} — {project_type_fa}", "html": ""},
    },
    "staff_new_ticket": {
        "email": {"subject": "تیکت جدید #{ticket_id}: {subject}",
                  "text": "مشتری: {customer_name}\nدسته: {category_fa}\nموضوع: {subject}\n\n{excerpt}\n{admin_url}",
                  "html": "<p>دسته: {category_fa}<br>موضوع: <b>{subject}</b></p>"
                          '<blockquote style="margin:12px 0;padding:10px 14px;background:#fcf9f5;border-right:4px solid #a67730;border-radius:8px">{excerpt}</blockquote>'
                          "{button:admin_url:پاسخ در پنل}"},
        "sms": {"subject": "", "text": "تیکت جدید #{ticket_id}. {subject}", "html": ""},
    },
    "staff_alert": {
        "email": {"subject": "{title}", "text": "{admin_url}",
                  "html": "{button:admin_url:باز کردن در پنل}"},
        "sms": {"subject": "", "text": "{title}. {body}", "html": ""},
    },
    "staff_vendor_application": {
        "email": {"subject": "درخواست فروشگاه برای بررسی",
                  "text": "درخواست فروشگاه تازه از {shop_name_vendor} برای بررسی ثبت شد.\n{admin_url}",
                  "html": "<p>درخواست فروشگاه تازه از <b>{shop_name_vendor}</b> برای بررسی ثبت شد.</p>"
                          "{button:admin_url:بررسی درخواست فروشگاه در پنل}"},
    },
    "staff_withdrawal_request": {
        "email": {"subject": "درخواست برداشت برای بررسی", "text": "{admin_url}",
                  "html": "{button:admin_url:بررسی درخواست برداشت در پنل}"},
    },
    "test": {
        "email": {"subject": "پیام آزمایشی {shop_name}",
                  "text": "این یک پیام آزمایشی از سرویس اعلان‌های {shop_name} است.\n{message}",
                  "html": "<p>این یک پیام آزمایشی از سرویس اعلان‌های {shop_name} است.</p><p>{message}</p>"},
        "sms": {"subject": "", "text": "پیام آزمایشی {shop_name}. {message}", "html": ""},
    },
}

# Default on/off per (event, channel). Customer SMS stays on only where it matters.
DEFAULT_ENABLED: dict[tuple[str, str], bool] = {
    ("ticket_created", "sms"): False,
    ("wallet_credit", "email"): False, ("wallet_credit", "sms"): False,
    ("account_security", "sms"): False,
    # Club notifications remain off until an administrator explicitly enables each channel.
    ("club_points_final", "email"): False, ("club_points_final", "sms"): False,
    ("club_points_expiring", "email"): False, ("club_points_expiring", "sms"): False,
    ("club_reward_code", "email"): False, ("club_reward_code", "sms"): False,
}

# Keep the canonical copy visible to the admin editor and at the start of every
# built-in email. Preserve the older detail blocks and action buttons below it.
for _event, _spec in MESSAGES.items():
    if _event not in EVENTS:
        EVENTS[_event] = {"label": _event.replace("_", " "), "audience": "customer", "vars": list(_spec.variables)}
    _base = DEFAULTS.setdefault(_event, {})
    _email = _base.get("email") or {}
    _detail_text = str(_email.get("text") or "")
    _detail_html = str(_email.get("html") or "")
    _url_match = re.search(r"\{([a-zA-Z_][a-zA-Z0-9_]*_url)\}", _detail_text)
    # Staff messages keep their full text details after the canonical first line.
    # Customer plain text stays short and may carry one useful link line.
    _text = (_detail_text if _event.startswith("staff_") else
             _spec.text + (f"\n{{{_url_match.group(1)}}}" if _url_match else ""))
    _base["email"] = {
        "subject": _spec.subject,
        "text": _text,
        "html": _detail_html,
    }
    _base.setdefault("sms", {"subject": "", "text": _spec.text, "html": ""})


def default_enabled(event: str, channel: str) -> bool:
    return DEFAULT_ENABLED.get((event, channel), True)


def get_template(db: Session, event: str, channel: str) -> dict:
    base = DEFAULTS.get(event, {}).get(channel) or {"subject": "", "text": "", "html": ""}
    row = db.query(Template).filter(Template.event == event, Template.channel == channel).first()
    if not row:
        return {"event": event, "channel": channel, "enabled": default_enabled(event, channel),
                "subject": base["subject"], "body_text": base["text"], "body_html": base["html"],
                "customized": False, "updated_at": None, "updated_by": ""}
    return {"event": event, "channel": channel, "enabled": bool(row.enabled),
            "subject": row.subject, "body_text": row.body_text, "body_html": row.body_html,
            "customized": True, "updated_at": row.updated_at.isoformat() if row.updated_at else None,
            "updated_by": row.updated_by or ""}


def _sub(template: str, data: dict, *, escape: bool) -> str:
    def val(name: str) -> str:
        v = data.get(name)
        s = "" if v is None else str(v)
        if escape:
            s = html.escape(s).replace("\n", "<br>")
        return s

    def button(m: re.Match) -> str:
        url = str(data.get(m.group(1)) or "")
        if not url:
            return ""
        return (f'<p style="margin:22px 0"><a href="{html.escape(url, quote=True)}" '
                'style="background:#a67730;color:#ffffff;text-decoration:none;padding:10px 22px;'
                f'border-radius:10px;display:inline-block;font-weight:600">{html.escape(m.group(2))}</a></p>')

    if escape:
        template = re.sub(r"\{button:([a-zA-Z_][a-zA-Z0-9_]*):([^}]*)\}", button, template)
    return _VAR.sub(lambda m: val(m.group(1)), template)


_PRIVATE_HOST = re.compile(
    r"^(localhost|127\.|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|0\.0\.0\.0)|"
    r"\.(lan|local|localhost|localdomain|internal|intranet|home|corp|test|invalid|example)$", re.I)


def public_url(url: str) -> str:
    """Return url only when it points at a public host; LAN links (.lan etc.) hurt deliverability."""
    u = str(url or "").strip()
    m = re.match(r"^https?://([^/:?#]+)", u, re.I)
    if not m:
        return ""
    host = m.group(1).lower()
    return "" if ("." not in host or _PRIVATE_HOST.search(host)) else u


def _trusted_admin_url(url: str) -> bool:
    try:
        candidate = urlsplit(str(url or "").strip())
        configured = urlsplit(str(settings.admin_base_url or "").strip())
    except ValueError:
        return False
    return (
        configured.scheme.lower() in {"http", "https"}
        and bool(configured.netloc)
        and configured.username is None
        and configured.password is None
        and candidate.scheme.lower() in {"http", "https"}
        and candidate.scheme.lower() == configured.scheme.lower()
        and candidate.netloc.casefold() == configured.netloc.casefold()
        and bool(candidate.netloc)
        and candidate.username is None
        and candidate.password is None
    )


def _strip_private_urls(data: dict) -> dict:
    out = dict(data)
    for k, v in data.items():
        if (k.endswith("_url") or k == "site_url") and isinstance(v, str):
            if k == "admin_url":
                candidate = v.strip()
                if _trusted_admin_url(candidate):
                    out[k] = candidate
                elif candidate.startswith("/") and not candidate.startswith("//") and "\\" not in candidate:
                    configured = str(settings.admin_base_url or "").strip().rstrip("/")
                    absolute = f"{configured}{candidate}"
                    out[k] = absolute if _trusted_admin_url(absolute) else ""
                else:
                    out[k] = ""
            else:
                out[k] = public_url(v)
    return out


def _tidy_text(s: str) -> str:
    return re.sub(r"\n{3,}", "\n\n", "\n".join(ln.rstrip() for ln in s.splitlines())).strip()


def _mail_colors() -> dict[str, str]:
    defaults = {
        "brand": "#a67730",
        "background": "#fcf9f5",
        "text": "#2a1c0f",
        "muted": "#877868",
        "border": "#f0e9e2",
        "soft_background": "#fbf7f2",
        "footer_background": "#fcfaf8",
    }
    fields = {
        "brand": "mail_brand_color",
        "background": "mail_bg_color",
        "text": "mail_text_color",
        "muted": "mail_muted_color",
        "border": "mail_border_color",
        "soft_background": "mail_soft_bg_color",
        "footer_background": "mail_footer_bg_color",
    }
    return {
        key: value if re.fullmatch(r"#[0-9a-fA-F]{6}", value := str(getattr(settings, fields[key], ""))) else default
        for key, default in defaults.items()
    }


def wrap_html(inner: str, data: dict) -> str:
    shop = html.escape(str(data.get("shop_name") or settings.shop_name_fa))
    site_url = public_url(str(data.get("site_url") or ""))
    colors = _mail_colors()
    replacements = {
        "#a67730": colors["brand"],
        "#fcf9f5": colors["background"],
        "#2a1c0f": colors["text"],
        "#877868": colors["muted"],
        "#f0e9e2": colors["border"],
        "#fbf7f2": colors["soft_background"],
        "#fcfaf8": colors["footer_background"],
    }

    def recolor_styles(match: re.Match) -> str:
        style = match.group(0)
        for old, new in replacements.items():
            style = style.replace(old, new)
        return style

    inner = re.sub(r'style="[^"]*"', recolor_styles, inner)
    logo_url = public_url(str(settings.mail_logo_url or ""))
    logo_html = (f'<img src="{html.escape(logo_url, quote=True)}" alt="" width="32" height="32" '
                 'style="object-fit:contain;vertical-align:middle;margin-inline-start:10px">' if logo_url else "")
    footer_shop = (f'<a href="{html.escape(site_url, quote=True)}" style="color:{colors["brand"]}">{shop}</a>'
                   if site_url else shop)
    # Simple, self-contained HTML: no remote images, fonts or tracking.
    return (
        '<!doctype html><html lang="fa" dir="rtl"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{shop}</title></head>'
        f'<body style="margin:0;padding:0;background:{colors["background"]};font-family:Tahoma,Arial,sans-serif;color:{colors["text"]}">'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{colors["background"]};padding:24px 0">'
        '<tr><td align="center">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" dir="rtl" '
        f'style="max-width:560px;background:#ffffff;border-radius:16px;overflow:hidden;border:1px solid {colors["border"]}">'
        f'<tr><td style="background:{colors["brand"]};color:#ffffff;padding:18px 24px;font-size:20px;font-weight:700;text-align:right">{logo_html}{shop}</td></tr>'
        f'<tr><td style="padding:24px;font-size:15px;line-height:1.9;text-align:right">{inner}</td></tr>'
        f'<tr><td style="padding:14px 24px;background:{colors["footer_background"]};color:{colors["muted"]};font-size:12px;text-align:right">'
        f'این پیام به‌صورت خودکار از {footer_shop} ارسال شده است.'
        "</td></tr></table></td></tr></table></body></html>"
    )


def render(db: Session, event: str, channel: str, data: dict) -> dict:
    t = get_template(db, event, channel)
    full = _strip_private_urls({"shop_name": settings.shop_name_fa, "site_url": settings.public_base_url, **(data or {})})
    canonical = spec_for(event, full) if channel == "email" and not t["customized"] else None
    body_text_template = t["body_text"]
    body_html_template = t["body_html"]
    if canonical and event.startswith("staff_"):
        defaults = DEFAULTS.get(event, {}).get("email", {})
        body_text_template = defaults.get("text", body_text_template)
        body_html_template = defaults.get("html", body_html_template)
    subject_template = canonical.subject if canonical else t["subject"]
    if canonical:
        text_template = canonical.text
        if event.startswith("staff_") and body_text_template.strip():
            text_template += "\n" + body_text_template.strip()
        elif not event.startswith("staff_"):
            url_match = re.search(r"\{([a-zA-Z_][a-zA-Z0-9_]*_url)\}", body_text_template)
            if url_match:
                text_template += "\n{" + url_match.group(1) + "}"
        html_template = "<p>" + canonical.text + "</p>" + body_html_template
    else:
        text_template = body_text_template
        html_template = body_html_template
    out = {
        "enabled": t["enabled"],
        "subject": _sub(subject_template, full, escape=False).replace("\n", " ").strip()[:250],
        "text": _tidy_text(_sub(text_template, full, escape=False)),
        "html": "",
    }
    if channel == "email" and html_template.strip():
        out["html"] = wrap_html(_sub(html_template, full, escape=True), full)
    return out
