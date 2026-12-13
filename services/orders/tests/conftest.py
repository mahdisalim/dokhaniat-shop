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


def checkout_with_saved_address(client, path: str = "/checkout", *args, **kwargs):
    """Test helper for the customer contract: save an address, then checkout by address_id."""
    import re

    payload = kwargs.get("json") or {}
    body = dict(payload)
    legacy = str(body.pop("shipping_address", "") or "")
    city = re.split(r"[|،,]", legacy, maxsplit=1)[0].strip() or "تهران"
    headers = kwargs.get("headers") or {}
    saved = client.post("/addresses", json={
        "label": "آدرس آزمون", "full_name": "گیرندهٔ آزمون", "phone": "۰۹۱۲-۳۴۵۶۷۸۹",
        "province": "تهران", "city": city, "line1": "نشانی آزمایشی، پلاک ۱",
        "postal_code": "۱۲۳۴۵-۶۷۸۹۰", "is_default": True,
    }, headers=headers)
    assert saved.status_code == 200, saved.text
    body["address_id"] = saved.json()["id"]
    kwargs["json"] = body
    return client.post(path, *args, **kwargs)
