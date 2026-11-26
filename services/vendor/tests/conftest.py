import os
import tempfile

os.environ.setdefault("INTERNAL_API_TOKEN", "test-internal-token")
os.environ.setdefault("OTP_PEPPER", "test-pepper-0123456789abcdef")
os.environ.setdefault("REDIS_URL", "memory://")
os.environ.setdefault("VENDOR_DATA_KEY", "test-vendor-data-key-0123456789")
os.environ.setdefault("VENDOR_MEDIA_DIR", tempfile.mkdtemp(prefix="vendor-media-"))

INTERNAL_HEADERS = {"X-Internal-Token": os.environ["INTERNAL_API_TOKEN"]}
