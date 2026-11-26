"""Idempotent Uptime Kuma setup for the shop monitor (#16).

Creates the admin user (password read from a file, never printed), the shop
monitors, a push monitor for check-shop.sh, and a read-only status page that
is the landing page of http://monitor.isense.lan. No notifications are added.
"""
import os
import sys

from uptime_kuma_api import UptimeKumaApi, MonitorType

URL = os.environ.get("KUMA_URL", "http://isense-monitor:3001")
USER = os.environ.get("KUMA_USER", "admin")
PASS_FILE = os.environ.get("KUMA_PASS_FILE", "/run/kpass")
OUT = os.environ.get("KUMA_OUT", "/out/push.env")
SLUG = "shop"

with open(PASS_FILE, encoding="utf-8") as fh:
    PW = fh.read().strip()
if len(PW) < 16:
    sys.exit("password file too short")

HTTP = [
    ("فروشگاه — shop.isense.lan", "http://shop.isense.lan/"),
    ("پنل مدیریت — admin.shop.isense.lan", "http://admin.shop.isense.lan/login"),
    ("API auth /health", "http://shop.isense.lan/api/auth/health"),
    ("API catalog /health", "http://shop.isense.lan/api/catalog/health"),
    ("API orders /health", "http://shop.isense.lan/api/orders/health"),
    ("API payments /health", "http://shop.isense.lan/api/payments/health"),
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
        api.add_status_page(SLUG, "وضعیت فروشگاه آی‌سنس")
    api.save_status_page(
        SLUG,
        title="وضعیت فروشگاه آی‌سنس",
        description="داشبورد فقط‌خواندنی؛ هشدار بیرونی ارسال نمی‌شود.",
        showPoweredBy=False,
        publicGroupList=[{"name": "فروشگاه", "weight": 1, "monitorList": [{"id": i} for i in ids]}],
    )
    settings = api.get_settings()
    settings["entryPage"] = f"statusPage-{SLUG}"
    settings["checkUpdate"] = False
    settings["serverTimezone"] = "Asia/Tehran"
    settings["trustProxy"] = True
    settings["primaryBaseURL"] = "http://monitor.isense.lan"
    settings["searchEngineIndex"] = False
    settings.pop("password", None)
    api.set_settings(**{k: v for k, v in settings.items() if k in {
        "checkUpdate", "checkBeta", "keepDataPeriodDays", "entryPage", "searchEngineIndex",
        "primaryBaseURL", "steamAPIKey", "nscd", "dnsCache", "tlsExpiryNotifyDays",
        "disableAuth", "trustProxy", "serverTimezone", "chromeExecutable"}})
    print(f"ok monitors={len(ids)} status_page=/status/{SLUG}")
finally:
    api.disconnect()
