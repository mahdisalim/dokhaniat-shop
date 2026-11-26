import os

os.environ.setdefault("INTERNAL_API_TOKEN", "test-internal-token")
os.environ.setdefault("OTP_PEPPER", "test-pepper-0123456789abcdef")
os.environ.setdefault("REDIS_URL", "memory://")

INTERNAL_HEADERS = {"X-Internal-Token": os.environ["INTERNAL_API_TOKEN"]}
os.environ.setdefault("RL_GUEST_CART_IP", "100000/60")
os.environ.setdefault("RL_CONSULT_IP", "100000/60")
os.environ.setdefault("RL_CONSULT_USER", "100000/60")
os.environ.setdefault("RL_TICKET_IP", "100000/60")
os.environ.setdefault("RL_TICKET_USER", "100000/60")
