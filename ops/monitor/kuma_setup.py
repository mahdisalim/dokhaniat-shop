"""Idempotent Uptime Kuma setup for the marketplace monitor.

Creates the admin user (password read from a file, never printed), the shop
monitors, a push monitor for check-shop.sh, and a read-only status page that
is the landing page of MONITOR_DOMAIN. No notifications are added.
"""
import os
import sys

from uptime_kuma_api import UptimeKumaApi, MonitorType

MONITOR_CONTAINER = os.environ.get("MONITOR_CONTAINER", "marketplace-monitor")
MONITOR_DOMAIN = os.environ.get("MONITOR_DOMAIN", "monitor.shop.local")
SHOP_DOMAIN = os.environ.get("SHOP_DOMAIN", "shop.local")
ADMIN_DOMAIN = os.environ.get("ADMIN_DOMAIN", "admin.shop.local")
BRAND_NAME_FA = (os.environ.get("BRAND_NAME_FA") or "فروشگاه").strip() or "فروشگاه"
URL = os.environ.get("KUMA_URL", f"http://{MONITOR_CONTAINER}:3001")
USER = os.environ.get("KUMA_USER", "admin")
PASS_FILE = os.environ.get("KUMA_PASS_FILE", "/run/kpass")
OUT = os.environ.get("KUMA_OUT", "/out/push.env")
SLUG = "shop"

with open(PASS_FILE, encoding="utf-8") as fh:
    PW = fh.read().strip()
if len(PW) < 16:
    sys.exit("password file too short")

HTTP = [
    (f"فروشگاه {BRAND_NAME_FA}", f"http://{SHOP_DOMAIN}/"),
    (f"پنل مدیریت {BRAND_NAME_FA}", f"http://{ADMIN_DOMAIN}/login"),
    ("API auth /health", f"http://{SHOP_DOMAIN}/api/auth/health"),
    ("API catalog /health", f"http://{SHOP_DOMAIN}/api/catalog/health"),
    ("API orders /health", f"http://{SHOP_DOMAIN}/api/orders/health"),
    ("API payments /health", f"http://{SHOP_DOMAIN}/api/payments/health"),
]
PUSH_NAME = "سرور و کانتینرها (push هر ۵ دقیقه)"

api = UptimeKumaApi(URL, timeout=30, wait_events=0.5)
try:
    if api.need_setup():
        api.setup(USER, PW)
    api.login(USER, PW)
    existing = {m["name"]: m for m in api.get_monitors()}
    ids = []

    def ensure(name, **kw):
        if name in existing:
            ids.append(existing[name]["id"])
            return existing[name]
        r = api.add_monitor(name=name, **kw)
        ids.append(r["monitorID"])
        return api.get_monitor(r["monitorID"])

    for name, url in HTTP:
        ensure(name, type=MonitorType.HTTP, url=url, interval=60, retryInterval=30,
               maxretries=2, timeout=15, accepted_statuscodes=["200-299"])
    ensure("Postgres (shop-postgres:5432)", type=MonitorType.PORT, hostname="shop-postgres",
           port=5432, interval=60, retryInterval=30, maxretries=2)
    ensure("Redis (shop-redis)", type=MonitorType.REDIS,
           databaseConnectionString="redis://shop-redis:6379", interval=60, retryInterval=30, maxretries=2)
    # the library generates the push token
    push = ensure(PUSH_NAME, type=MonitorType.PUSH, interval=360, maxretries=0)
    token = push.get("pushToken")
    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write(f"PUSH_URL=http://127.0.0.1:3001/api/push/{token}\n")
    os.chmod(OUT, 0o600)

    slugs = [s["slug"] for s in api.get_status_pages()]
    if SLUG not in slugs:
        api.add_status_page(SLUG, f"وضعیت فروشگاه {BRAND_NAME_FA}")
    api.save_status_page(
        SLUG,
        title=f"وضعیت فروشگاه {BRAND_NAME_FA}",
        description="داشبورد فقط‌خواندنی؛ هشدار بیرونی ارسال نمی‌شود.",
        showPoweredBy=False,
        publicGroupList=[{"name": "فروشگاه", "weight": 1, "monitorList": [{"id": i} for i in ids]}],
    )
    settings = api.get_settings()
    settings["entryPage"] = f"statusPage-{SLUG}"
    settings["checkUpdate"] = False
    settings["serverTimezone"] = "Asia/Tehran"
    settings["trustProxy"] = True
    settings["primaryBaseURL"] = f"http://{MONITOR_DOMAIN}"
    settings["searchEngineIndex"] = False
    settings.pop("password", None)
    api.set_settings(**{k: v for k, v in settings.items() if k in {
        "checkUpdate", "checkBeta", "keepDataPeriodDays", "entryPage", "searchEngineIndex",
        "primaryBaseURL", "steamAPIKey", "nscd", "dnsCache", "tlsExpiryNotifyDays",
        "disableAuth", "trustProxy", "serverTimezone", "chromeExecutable"}})
    print(f"ok monitors={len(ids)} status_page=/status/{SLUG}")
finally:
    api.disconnect()
