import os

os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "test-secret")

from app import notify_client


def test_creator_review_and_withdrawal_notifications_build_idempotent_payloads(monkeypatch):
    calls = []
    monkeypatch.setattr(notify_client, "recorders", [calls.append])

    notify_client.review_status(
        user_id=42,
        item_fa="پروفایل تولیدکننده",
        status_fa="تأیید شد",
        reason="",
        key="creator-review:decision-7",
    )
    notify_client.withdrawal_status(
        user_id=42,
        data={"withdrawal_id": 9, "amount_toman": 125000, "status_fa": "واریز شد", "variant": "paid"},
        key="wallet-withdrawal:9:paid",
    )
    notify_client.withdrawal_status(
        user_id=42,
        data={"withdrawal_id": 10, "amount_toman": 80000, "status_fa": "رد شد", "variant": "rejected"},
        key="wallet-withdrawal:10:rejected",
    )
    notify_client.withdrawal_status(
        user_id=42,
        data={"withdrawal_id": 11, "amount_toman": 50000, "status_fa": "در حال بررسی", "variant": "requested"},
        key="wallet-withdrawal:11:requested",
    )

    assert calls == [
        {
            "event": "creator_review_status",
            "user_id": 42,
            "user_realm": "creator",
            "channels": ["email"],
            "data": {"item_fa": "پروفایل تولیدکننده", "status_fa": "تأیید شد", "reason": ""},
            "idempotency_key": "creator-review:decision-7",
        },
        {
            "event": "withdrawal_status",
            "user_id": 42,
            "user_realm": "creator",
            "channels": ["email", "sms"],
            "data": {"withdrawal_id": 9, "amount_toman": 125000, "status_fa": "واریز شد", "variant": "paid"},
            "idempotency_key": "wallet-withdrawal:9:paid",
        },
        {
            "event": "withdrawal_status",
            "user_id": 42,
            "user_realm": "creator",
            "channels": ["email", "sms"],
            "data": {"withdrawal_id": 10, "amount_toman": 80000, "status_fa": "رد شد", "variant": "rejected"},
            "idempotency_key": "wallet-withdrawal:10:rejected",
        },
        {
            "event": "withdrawal_status",
            "user_id": 42,
            "user_realm": "creator",
            "channels": ["email"],
            "data": {"withdrawal_id": 11, "amount_toman": 50000, "status_fa": "در حال بررسی", "variant": "requested"},
            "idempotency_key": "wallet-withdrawal:11:requested",
        },
    ]
