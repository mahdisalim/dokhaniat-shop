import os

os.environ.setdefault("INTERNAL_API_TOKEN", "test-internal-token")
os.environ.setdefault("OTP_PEPPER", "test-pepper-0123456789abcdef")
os.environ.setdefault("REDIS_URL", "memory://")
os.environ.setdefault("PUBLIC_BASE_URL", "http://shop.local")
os.environ.setdefault("ADMIN_BASE_URL", "http://admin.shop.local")

INTERNAL_HEADERS = {"X-Internal-Token": os.environ["INTERNAL_API_TOKEN"]}
