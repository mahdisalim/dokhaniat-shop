"""Phase 3b: seller «مالی» proxy (masked IBAN only) + payout accounts for the payments CSV (internal, audited)."""
from types import SimpleNamespace

import test_vendor_service as base
from conftest import INTERNAL_HEADERS
from app import core, kyc
from app.main import app, require_approved
from app.models import VendorAuditLog, VendorPayoutAccount, VendorProfile


def test_phase3b_finance_and_payout_accounts(monkeypatch):
    db = base.Session()
    p = VendorProfile(user_id=7701, shop_name_fa="فروشگاه مالی", slug="fin-shop", catalog_vendor_id=77)
    db.add(p); db.flush()
    db.add(VendorPayoutAccount(profile_id=p.id, iban_enc=kyc.encrypt("IR120170000000123456789012"), iban_last4="9012", holder_name="مریم", bank_name="ملی"))
    db.commit(); pid = p.id
    calls = []
    def fake(method, b, path, **k):
        calls.append(path)
        if path == "/internal/vendors/77/finance":
            return 200, {"vendor_id": 77, "balances": {"pending": 10, "payable": 20, "in_payout": 0, "paid": 30}, "entries": [], "payouts": []}
        return 404, {}
    monkeypatch.setattr(core, "request", fake)
    app.dependency_overrides[require_approved] = lambda: db.get(VendorProfile, pid)
    try:
        r = base.client.get("/finance").json()
        assert r["balances"]["payable"] == 20 and r["payout_account"]["iban_masked"].endswith("9012")
        assert "IR120170000000123456789012" not in str(r)
        monkeypatch.setattr(core, "request", lambda *a, **k: (503, {}))
        assert base.client.get("/finance").status_code == 502
    finally:
        app.dependency_overrides.pop(require_approved, None)
    assert base.client.get("/internal/payout-accounts", params={"catalog_vendor_ids": "77"}).status_code in (401, 403)
    a = base.client.get("/internal/payout-accounts", params={"catalog_vendor_ids": "77,999"}, headers=INTERNAL_HEADERS).json()["accounts"]
    assert a == {"77": {"shop_name_fa": "فروشگاه مالی", "holder_name": "مریم", "bank_name": "ملی", "iban": "IR120170000000123456789012"}}
    db2 = base.Session()
    assert db2.query(VendorAuditLog).filter(VendorAuditLog.profile_id == pid, VendorAuditLog.action == "iban_read_for_payout").count() == 1
    # clean up: later tests share this database
    db2.query(VendorAuditLog).filter(VendorAuditLog.profile_id == pid).delete()
    db2.query(VendorPayoutAccount).filter(VendorPayoutAccount.profile_id == pid).delete()
    db2.query(VendorProfile).filter(VendorProfile.id == pid).delete()
    db2.commit(); db2.close(); db.close()
