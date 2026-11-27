import os

os.environ.setdefault("INTERNAL_API_TOKEN", "test-internal-token")
os.environ.setdefault("OTP_PEPPER", "test-pepper-0123456789abcdef")
os.environ.setdefault("REDIS_URL", "memory://")

INTERNAL_HEADERS = {"X-Internal-Token": os.environ["INTERNAL_API_TOKEN"]}
os.environ.setdefault("RECON_AUTO", "false")
os.environ.setdefault("LEDGER_AUTO", "false")
