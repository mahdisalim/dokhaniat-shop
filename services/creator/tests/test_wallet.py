from app import wallet
from app.config import settings


def _valid_iran_iban():
    account = "1234567890123456789012"
    rearranged = account + "182700"
    check_digits = f"{98 - (int(rearranged) % 97):02d}"
    return f"IR{check_digits}{account}"


def test_iranian_iban_normalizes_persian_and_arabic_digits():
    iban = _valid_iran_iban()
    mixed = "IR " + iban[2:8].translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")) + "-" + iban[8:]
    normalized = wallet._normalize_iban(mixed.lower())
    assert normalized == iban
    assert wallet._valid_iban(normalized)


def test_creator_payout_account_encryption_never_returns_plain_iban(monkeypatch):
    monkeypatch.setattr(settings, "creator_data_key", "test-only-creator-data-key")
    iban = _valid_iran_iban()
    encrypted = wallet._key().encrypt(iban.encode()).decode()
    assert encrypted != iban
    assert wallet._key().decrypt(encrypted.encode()).decode() == iban
    assert wallet._account_out(None) == {"iban_masked": "", "holder_name": "", "bank_name": ""}
