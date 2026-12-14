import os

os.environ.setdefault("INTERNAL_API_TOKEN", "test-internal-token")
os.environ.setdefault("AUTH_REALM", "legacy")
os.environ.setdefault("OTP_PEPPER", "test-pepper-0123456789abcdef")
os.environ.setdefault("REDIS_URL", "memory://")

INTERNAL_HEADERS = {"X-Internal-Token": os.environ["INTERNAL_API_TOKEN"]}
os.environ.setdefault("OTP_DEV_ECHO_ALLOWLIST", "*")
os.environ.setdefault("PHONE_SIGNUP_MODE", "on")
# generous per-IP limits for the bulk of the suite; dedicated tests tighten them
for _rule in ("LOGIN", "REGISTER", "OTP_SEND", "OTP_VERIFY"):
    os.environ.setdefault(f"RL_{_rule}_IP", "100000/60")
os.environ.setdefault("RL_OTP_SEND_DAY_IP", "100000/60")
os.environ.setdefault("RL_OTP_SEND_DAY_GLOBAL", "100000/60")
os.environ.setdefault("OTP_RESEND_COOLDOWN_SEC", "0")
