import os

os.environ.setdefault("INTERNAL_API_TOKEN", "test-internal-token")
os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("ORDERS_SERVICE_URL", "")  # no admin-alert calls in tests unless a test sets it
for k in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "KAVENEGAR_API_KEY", "MAIL_PROVIDER", "SMS_PROVIDER"):
    os.environ.pop(k, None)

INTERNAL_HEADERS = {"X-Internal-Token": os.environ["INTERNAL_API_TOKEN"]}
