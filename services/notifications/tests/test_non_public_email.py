import pytest

from app.outbox import is_public_email, normalize_address
from app.providers.base import DeliveryError, OutMessage
from app.providers.smtp import SmtpProvider


@pytest.mark.parametrize("addr", ["admin@marketplace.test", "x@host.local", "a@localhost", "b@shop.internal", "c@example.com"])
def test_non_public_rejected(addr):
    assert not is_public_email(addr)
    assert normalize_address("email", addr) == ""


def test_public_ok():
    assert normalize_address("email", " MahdiSalim@Live.com ") == "mahdisalim@live.com"


def test_smtp_refuses_non_public(monkeypatch):
    monkeypatch.setenv("SMTP_USER", "u@gmail.com")
    monkeypatch.setenv("SMTP_PASSWORD", "x")
    with pytest.raises(DeliveryError) as e:
        SmtpProvider().send(OutMessage(channel="email", to="admin@marketplace.test", subject="s", text="b"))
    assert e.value.permanent and "invalid recipient" in str(e.value)
