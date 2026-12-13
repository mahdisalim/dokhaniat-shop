"""Vendor service: onboarding → approval (catalog + auth sync) → offers → events → status write-back."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "test-secret")

import jwt
from datetime import date, timedelta
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from conftest import INTERNAL_HEADERS
from app import core
from app.config import settings
from app.db import Base, get_db
from app.main import app

engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base.metadata.create_all(bind=engine)


def _db():
    db = Session()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = _db
client = TestClient(app)


class FakeCore:
    def __init__(self):
        self.calls = []
        self.offers = []
        self.notified = []
        self.logos = []
        self.pf = False
        self.notify_status = "queued"
        self.checkout_pickup = True

    def __call__(self, method, base, path, *, json=None, params=None, files=None, timeout=None):
        self.calls.append((method, path, json))
        if path == "/internal/capabilities/delivery":
            return 200, {"vendor_pickup_enabled": self.checkout_pickup}
        if path == "/internal/vendors" and method == "POST":
            return 200, {"id": 9, "slug": json["slug"], "status": json["status"]}
        if path.startswith("/internal/vendors/9/offers") and method == "POST":
            o = {"id": 50, **json, "reserved": 0}
            self.offers.append(o)
            return 200, o
        if path == "/internal/vendors/9/offers":
            return 200, self.offers
        if path == "/internal/vendors/9/logo":
            self.logos.append(method)
            return 200, {"logo_url": "/media/vendor-9.png"}
        if path.startswith("/internal/vendors/") and method == "PATCH":
            return 200, {"id": int(path.split("/")[3]), **(json or {})}
        if path.startswith("/internal/users/"):
            return 200, {"user_id": int(path.split("/")[3]), "role": json["role"]}
        if path == "/products":
            return 200, [{"id": 1, "sku": "A1", "name_fa": "تنباکو", "slug": "t", "image_path": None, "price_toman": 1000}]
        if path.startswith("/internal/products/"):
            return (200, {"id": 1}) if path.endswith("/1") else (404, {"detail": "no"})
        if path == "/internal/send":
            self.notified.append(json)
            return 200, {"ok": True, "messages": [{"status": self.notify_status}]}
        if path.startswith("/internal/vendor-orders/") and path.endswith("/status"):
            return 200, {**SNAP, "status": json["status"], "tracking_code": json.get("tracking_code"), "version": 3}
        if path == "/internal/vendor-orders":
            return 200, [SNAP]
        if path == "/internal/vendors/9" and method == "GET":
            return 200, {"id": 9, "platform_fulfilment_allowed": self.pf}
        if path == "/internal/vendors/9/delivery" and method == "PUT":
            return 200, {"id": 9, **json}
        if path.startswith("/internal/returns/") and path.endswith("/decision"):
            st = {"approve": "approved", "reject": "rejected", "received": "received", "complete": "refund_pending"}[json["action"]]
            return 200, {**RET, "status": st, "status_fa": st, "version": RET["version"] + 1}
        return 404, {"detail": "unexpected"}


SNAP = {"id": 700, "order_id": 70, "vendor_id": 9, "status": "new", "payment_status": "unpaid",
        "fulfillment_mode": "vendor_shipping", "subtotal_toman": 1600, "tracking_code": None, "version": 1,
        "items": [{"product_id": 1, "offer_id": 50, "name_fa": "تنباکو", "qty": 2, "unit_price_toman": 800}]}


RET = {"id": 801, "order_id": 70, "vendor_order_id": 700, "vendor_id": 9, "status": "requested", "status_fa": "در انتظار بررسی",
       "decider": "vendor", "reason": "damaged", "reason_fa": "آسیب‌دیده", "version": 1, "items": []}


def tok(sub, role="customer"):
    return {"Authorization": "Bearer " + jwt.encode({"sub": str(sub), "role": role, "type": "access"}, "test-secret", algorithm="HS256")}


PDF = b"%PDF-1.4\n% test document\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def iban_for(bban: str) -> str:
    """Valid IR IBAN for a 22-digit BBAN (ISO 13616 check digits)."""
    num = int("".join(str(int(c, 36)) for c in bban + "IR00"))
    return f"IR{98 - num % 97:02d}{bban}"


IBAN = iban_for("0170000000123456789012")
NID = "0499370899"  # checksum-valid test national code


def test_pickup_capability_fails_closed_when_checkout_is_down(monkeypatch):
    from app.pickup_capability import pickup_available
    monkeypatch.setattr(settings, "vendor_pickup_enabled", True)
    monkeypatch.setattr(core, "request", lambda *args, **kwargs: (503, {"detail": "unavailable"}))
    assert pickup_available() is False


def _fill_wizard(u, app_body=None, monkeypatch=None):
    r = client.post("/applications", json=app_body or {"shop_name_fa": "فروشگاه نمونه", "slug": "sample-shop"}, headers=u)
    assert r.status_code == 200 and r.json()["status"] == "draft", r.text
    st = client.get("/me/onboarding", headers=u).json()
    assert st["can_submit"] is False and st["sections"]["identity"]["missing"]
    assert client.post("/me/onboarding/submit", headers=u).status_code == 422
    bad = {"entity_type": "person", "first_name": "علی", "last_name": "نمونه", "national_id": "1234567890"}
    assert client.put("/me/onboarding/identity", json=bad, headers=u).status_code == 422
    r = client.put("/me/onboarding/identity", json={**bad, "national_id": "۰۴۹۹۳۷۰۸۹۹"}, headers=u)
    assert r.status_code == 200 and r.json()["identity"]["national_id_masked"].endswith("0899")
    store = {"shop_name_fa": "فروشگاه نمونه", "phone": "09120000000", "email": "v@example.test", "city": "تهران",
             "address": "خیابان نمونه ۱", "postal_code": "1234567890",
             "warehouse": {"city": "تهران", "address": "انبار شماره ۱", "postal_code": "1234567890"}}
    assert client.put("/me/onboarding/store", json={**store, "phone": "123"}, headers=u).status_code == 422
    no_store_postal = {**store, "postal_code": ""}
    assert client.put("/me/onboarding/store", json=no_store_postal, headers=u).json()["detail"]["code"] == "bad_postal_code"
    no_warehouse_postal = {**store, "warehouse": {"city": "تهران", "address": "انبار شماره ۱"}}
    assert client.put("/me/onboarding/store", json=no_warehouse_postal, headers=u).json()["detail"]["code"] == "bad_warehouse_postal_code"
    assert client.put("/me/onboarding/store", json=store, headers=u).status_code == 200
    assert client.put("/me/onboarding/finance", json={"iban": "IR000000000000000000000000", "holder_name": "علی نمونه"}, headers=u).status_code == 422
    r = client.put("/me/onboarding/finance", json={"iban": IBAN, "holder_name": "علی نمونه", "bank_name": "بانک"}, headers=u)
    assert r.status_code == 200 and r.json()["finance"]["iban_masked"].endswith(IBAN[-4:])
    ops = {"sales_mode": "both", "delivery_modes": ["vendor_shipping", "in_person_pickup"], "coverage_cities": ["تهران"]}
    blocked = client.put("/me/onboarding/operations", json=ops, headers=u)
    assert blocked.status_code == 422 and blocked.json()["detail"]["code"] == "vendor_pickup_disabled"
    assert client.put("/me/onboarding/operations", json={**ops, "delivery_modes": ["vendor_shipping"]}, headers=u).status_code == 200
    monkeypatch.setattr(settings, "vendor_pickup_enabled", True)
    missing_pickup_postal = client.put("/me/onboarding/operations", json={**ops,
        "delivery_modes": ["vendor_shipping", "in_person_pickup"], "pickup_address": "تهران، نشانی آزمون"}, headers=u)
    assert missing_pickup_postal.status_code == 422
    assert missing_pickup_postal.json()["detail"]["code"] == "bad_pickup_postal_code"
    enabled_ops = client.put("/me/onboarding/operations", json={**ops,
        "delivery_modes": ["vendor_shipping", "in_person_pickup"], "pickup_address": "تهران، نشانی آزمون",
        "pickup_postal_code": "۱۲۳۴۵۶۷۸۹۰"}, headers=u)
    assert enabled_ops.status_code == 200
    monkeypatch.setattr(settings, "vendor_pickup_enabled", False)
    edited = client.put("/me/onboarding/operations", json={**ops, "delivery_modes": ["vendor_shipping"]}, headers=u)
    assert edited.status_code == 200
    assert edited.json()["operations"]["pickup_address"] == "تهران، نشانی آزمون"
    assert edited.json()["operations"]["pickup_postal_code"] == "1234567890"
    assert edited.json()["operations"]["pickup_enabled"] is False
    monkeypatch.setattr(settings, "vendor_pickup_enabled", True)
    assert "in_person_pickup" in client.get("/me/onboarding", headers=u).json()["operations"]["delivery_modes"]
    exp = (date.today() + timedelta(days=400)).isoformat()
    for t in ("business_license", "sales_permit"):
        st = client.post("/me/licenses", json={"type": t, "number": "12345", "expires_at": exp}, headers=u).json()
        lid = st["licenses"][-1]["id"]
        assert client.post("/me/documents", files={"file": ("x.exe", b"MZ\x90\x00", "application/pdf")},
                           data={"license_id": str(lid)}, headers=u).status_code == 422
        r = client.post("/me/documents", files={"file": ("permit.pdf", PDF, "application/pdf")}, data={"license_id": str(lid)}, headers=u)
        assert r.status_code == 200, r.text
    assert client.post("/me/licenses", json={"type": "sales_permit", "number": "1", "expires_at": "2000-01-01"}, headers=u).status_code == 422
    r = client.post("/me/logo", files={"file": ("logo.png", PNG, "image/png")}, headers=u)
    assert r.status_code == 200 and r.json()["store"]["logo_url"].startswith("/vendor/logos/")
    st = r.json()
    assert st["can_submit"] is True, st["sections"]
    return st


def test_onboarding_review_approve_and_licence_gate(monkeypatch):
    from app.config import settings

    # This integration test checks the notification delivery request. The
    # production default remains disabled; enable it explicitly for the test.
    monkeypatch.setattr(settings, "notif_sms_non_otp_enabled", True)
    fake = FakeCore()
    monkeypatch.setattr(core, "request", fake)
    u, admin = tok(31), tok(1, "super_admin")
    assert client.get("/me", headers=u).status_code == 404
    st = _fill_wizard(u, monkeypatch=monkeypatch)
    # sensitive values are encrypted at rest
    from app.models import VendorPayoutAccount, VendorProfile
    db = Session()
    prof = db.query(VendorProfile).filter(VendorProfile.user_id == 31).one()
    assert NID not in prof.national_id_enc and prof.national_id_enc
    assert IBAN not in db.query(VendorPayoutAccount).one().iban_enc
    db.close()
    # files: owner can read, others cannot; public logo
    doc_id = st["documents"][0]["id"]
    assert client.get(f"/me/documents/{doc_id}/file", headers=u).content == PDF
    assert client.get(f"/me/documents/{doc_id}/file", headers=tok(32)).status_code == 404
    assert client.get(st["store"]["logo_url"].replace("/vendor", "")).status_code == 200
    # submit -> locked
    assert client.post("/me/onboarding/submit", headers=u).json()["profile"]["status"] == "submitted"
    assert client.put("/me/onboarding/store", json={"shop_name_fa": "xx", "phone": "09120000000", "city": "a", "address": "abc",
                                                    "warehouse": {"city": "a", "address": "abc"}}, headers=u).status_code == 409
    assert client.get("/offers", headers=u).status_code == 403
    # admin review: reject identity + one document, approve finance, request changes
    pid = prof.id
    assert client.get(f"/admin/vendors/{pid}/onboarding", headers=u).status_code == 403
    rv = client.get(f"/admin/vendors/{pid}/onboarding", headers=admin).json()
    assert rv["identity"]["national_id_masked"].endswith("0899") and rv["audit"]
    assert client.post(f"/admin/vendors/{pid}/request-changes", json={}, headers=admin).status_code == 422
    assert client.post(f"/admin/vendors/{pid}/sections/identity", json={"decision": "rejected"}, headers=admin).status_code == 422
    client.post(f"/admin/vendors/{pid}/sections/identity", json={"decision": "rejected", "reason": "نام با کارت ملی یکی نیست"}, headers=admin)
    client.post(f"/admin/vendors/{pid}/sections/finance", json={"decision": "approved"}, headers=admin)
    client.post(f"/admin/documents/{doc_id}/decision", json={"decision": "rejected", "reason": "تصویر ناخوانا"}, headers=admin)
    assert client.get(f"/admin/documents/{doc_id}/file", headers=admin).content == PDF
    assert client.post(f"/admin/vendors/{pid}/approve", json={}, headers=admin).status_code == 409  # identity rejected
    r = client.post(f"/admin/vendors/{pid}/request-changes", json={"note": "لطفاً اصلاح کنید"}, headers=admin)
    assert r.json()["profile"]["status"] == "needs_changes"
    # vendor fixes only what was rejected; approved finance is locked
    st = client.get("/me/onboarding", headers=u).json()
    assert st["sections"]["identity"]["reason"] and st["sections"]["finance"]["editable"] is False
    assert client.put("/me/onboarding/finance", json={"holder_name": "x y"}, headers=u).status_code == 409
    assert client.put("/me/onboarding/identity", json={"entity_type": "person", "first_name": "علی", "last_name": "نمونه‌زاده"},
                      headers=u).status_code == 200
    lid = st["licenses"][0]["id"]
    client.post("/me/documents", files={"file": ("permit2.pdf", PDF, "application/pdf")}, data={"license_id": str(lid)}, headers=u)
    assert client.post("/me/onboarding/submit", headers=u).json()["profile"]["status"] == "submitted"
    # approve -> catalog + role + logo
    r = client.post(f"/admin/vendors/{pid}/approve", json={"note": ""}, headers=admin)
    assert r.status_code == 200, r.text
    assert r.json()["profile"]["status"] == "approved" and r.json()["profile"]["catalog_vendor_id"] == 9
    assert ("POST", "/internal/users/31/role", {"role": "vendor"}) in fake.calls
    assert "PUT" in fake.logos
    from app.models import VendorLocation
    db = Session()
    prof = db.query(VendorProfile).filter(VendorProfile.user_id == 31).one()
    wh = db.query(VendorLocation).filter(VendorLocation.profile_id == prof.id, VendorLocation.kind == "warehouse").one()
    prof.postal_code, wh.postal_code = None, ""
    db.commit()
    db.close()
    legacy_postal_state = client.get("/me/onboarding", headers=u).json()
    assert legacy_postal_state["can_sell"] is True and legacy_postal_state["postal_warnings"]
    legacy_store_body = {
        "shop_name_fa": legacy_postal_state["store"]["shop_name_fa"],
        "phone": legacy_postal_state["store"]["phone"],
        "email": legacy_postal_state["store"]["email"],
        "landline": legacy_postal_state["store"]["landline"],
        "city": legacy_postal_state["store"]["city"],
        "address": legacy_postal_state["store"]["address"],
        "postal_code": "",
        "warehouse": {**legacy_postal_state["store"]["warehouse"], "postal_code": ""},
    }
    legacy_store = client.put("/me/onboarding/store", json=legacy_store_body, headers=u)
    assert legacy_store.status_code == 200 and legacy_store.json()["can_sell"] is True
    assert legacy_store.json()["postal_warnings"]
    # sells
    r = client.post("/offers", json={"product_id": 1, "price_toman": 800, "stock": 5}, headers=u)
    assert r.status_code == 200 and r.json()["sale_mode"] == "retail"
    # licence expiry blocks selling (admin data correction to yesterday, then the gate runs)
    lic_ids = [x["id"] for x in client.get(f"/admin/vendors/{pid}/onboarding", headers=admin).json()["licenses"]]
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    r = client.patch(f"/admin/licenses/{lic_ids[0]}", json={"expires_at": yesterday}, headers=admin)
    assert r.json()["selling_blocked_reason"] == "license_expired"
    assert ("PATCH", "/internal/vendors/9", {"status": "suspended"}) in fake.calls
    r = client.post("/offers", json={"product_id": 1, "price_toman": 800, "stock": 5}, headers=u)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "license_expired"
    assert client.get("/suborders", headers=u).status_code == 200  # can still fulfil existing orders
    # renewal: approved vendor adds a new licence + document, admin approves it -> unblocked
    lic_type = client.get(f"/admin/vendors/{pid}/onboarding", headers=admin).json()["licenses"][0]["type"]
    st = client.post("/me/licenses", json={"type": lic_type, "number": "999", "expires_at": (date.today() + timedelta(days=5)).isoformat()},
                     headers=u).json()
    new_id = st["licenses"][-1]["id"]
    client.post("/me/documents", files={"file": ("renew.pdf", PDF, "application/pdf")}, data={"license_id": str(new_id)}, headers=u)
    r = client.post(f"/admin/licenses/{new_id}/decision", json={"decision": "approved"}, headers=admin)
    assert r.json()["selling_blocked_reason"] == "" and r.json()["can_sell"] is True, (r.status_code, r.json().get("licenses"), r.json().get("detail"))
    assert fake.calls[-1][:2] == ("PATCH", "/internal/vendors/9") or ("PATCH", "/internal/vendors/9", {"status": "active"}) in fake.calls
    # reminders (5 days left -> "7" threshold), sent once
    n0 = len(fake.notified)
    assert client.post("/admin/maintenance/license-sweep", headers=admin).json()["reminders"] == 2  # renewal (7-day) + expired one
    assert client.post("/admin/maintenance/license-sweep", headers=admin).json()["reminders"] == 0
    assert any(x["event"] == "vendor_license_expiring" for x in fake.notified[n0:])
    # reveal is audit-logged
    assert client.post(f"/admin/vendors/{pid}/reveal", json={"field": "national_id"}, headers=admin).json()["value"] == NID
    assert client.post(f"/admin/vendors/{pid}/reveal", json={"field": "iban"}, headers=admin).json()["value"] == IBAN
    actions = [a["action"] for a in client.get(f"/admin/vendors/{pid}/audit", headers=admin).json()]
    for a in ("submitted", "section_rejected", "changes_requested", "approved", "selling_blocked", "selling_unblocked", "revealed_national_id"):
        assert a in actions, a
    # events / inbox / status write-back still work
    ev = {"event_id": "ev-00000001", "type": "suborder.upsert", "data": SNAP}
    assert client.post("/internal/events", json=ev).status_code == 403
    assert client.post("/internal/events", json=ev, headers=INTERNAL_HEADERS).json()["applied"] is True
    assert client.post("/internal/events", json=ev, headers=INTERNAL_HEADERS).json()["duplicate"] is True
    paid = {**SNAP, "payment_status": "paid", "version": 2}
    client.post("/internal/events", json={"event_id": "ev-00000002", "type": "suborder.upsert", "data": paid}, headers=INTERNAL_HEADERS)
    assert any(x["event"] == "vendor_new_suborder" for x in fake.notified)
    r = client.post("/suborders/700/status", json={"status": "accepted"}, headers=u)
    assert r.status_code == 200 and r.json()["status"] == "accepted"
    # suspend / reactivate
    assert client.post(f"/admin/vendors/{pid}/suspend", json={"note": "x"}, headers=admin).json()["profile"]["status"] == "suspended"
    assert client.get("/offers", headers=u).status_code == 403
    assert client.post(f"/admin/vendors/{pid}/reactivate", headers=admin).json()["profile"]["status"] == "approved"
    detail = client.get(f"/admin/vendors/{pid}", headers=admin).json()
    assert detail["offers"] and detail["documents"]
    # Phase 2b: delivery terms per mode (vendor-written), platform fulfilment only when the platform enabled it
    d = client.get("/me/delivery", headers=u).json()
    assert d["modes"] == ["vendor_direct", "in_person_pickup"] and d["platform_fulfilment_allowed"] is False
    assert any(m["value"] == "in_person_pickup" for m in d["available_modes"])
    assert "روش‌های ارسال توسط خودم" in d["missing"]
    body = {"modes": ["vendor_direct"],
            "vendor_direct": {"terms_fa": "ارسال با پیک در همان روز", "rate_toman": 50000, "eta_days_min": 1, "eta_days_max": 2,
                              "coverage_cities": ["تهران"]},
            "in_person_pickup": {"address": "تهران، خیابان نمونه", "hours_fa": "۱۰ تا ۱۸", "map_url": "https://x"}}
    # Pickup is disabled by default (covered in _fill_wizard); enable it explicitly
    # for the legacy delivery-edit flow exercised below.
    monkeypatch.setattr(settings, "vendor_pickup_enabled", True)
    pickup = client.put("/me/delivery", json={**body, "modes": ["vendor_direct", "in_person_pickup"]}, headers=u)
    assert pickup.status_code == 200
    # Checkout's flag wins when the vendor flag is on but the two disagree.
    fake.checkout_pickup = False
    assert not any(m["value"] == "in_person_pickup" for m in client.get("/me/delivery", headers=u).json()["available_modes"])
    assert client.put("/me/delivery", json=body, headers=u).status_code == 200
    fake.checkout_pickup = True
    assert client.get("/me/delivery", headers=u).json()["in_person_pickup"]["address"] == "تهران، خیابان نمونه"
    monkeypatch.setattr(settings, "vendor_pickup_enabled", False)
    assert client.put("/me/delivery", json={**body, "vendor_direct": {**body["vendor_direct"], "rate_toman": None}},
                      headers=u).json()["detail"]["code"] == "rate_required"
    assert client.put("/me/delivery", json={**body, "modes": ["platform_fulfilment"]}, headers=u).json()["detail"]["code"] == \
        "platform_fulfilment_not_allowed"
    r = client.put("/me/delivery", json=body, headers=u)
    assert r.status_code == 200 and r.json()["missing"] == []
    # Editing another delivery mode while pickup is disabled must not erase the
    # seller's old pickup configuration; it returns when the flag is enabled.
    assert "in_person_pickup" not in r.json()["modes"]
    monkeypatch.setattr(settings, "vendor_pickup_enabled", True)
    restored = client.get("/me/delivery", headers=u).json()
    assert "in_person_pickup" in restored["modes"]
    assert restored["in_person_pickup"]["address"] == "تهران، خیابان نمونه"
    assert restored["in_person_pickup"]["hours_fa"] == "۱۰ تا ۱۸"
    monkeypatch.setattr(settings, "vendor_pickup_enabled", False)
    m = r.json()["vendor_direct"]["methods"]  # old client single rate -> one default flat method
    assert len(m) == 1 and m[0]["pricing"] == "flat" and m[0]["flat_toman"] == 50000 and m[0]["eta_days_max"] == 2
    # Phase 2b.1: 1–4 shipping methods, one pricing rule each; weight bands must be ascending and open-ended
    vd = {"terms_fa": "ارسال در روزهای کاری", "coverage_cities": ["تهران"]}
    peyk = {"name_fa": "پیک", "pricing": "flat", "flat_toman": 60000, "eta_days_min": 0, "eta_days_max": 1, "coverage": "vendor_city"}
    post = {"name_fa": "پست پیشتاز", "pricing": "weight", "eta_days_min": 2, "eta_days_max": 5, "free_over_toman": 3000000,
            "bands": [{"max_grams": 1000, "fee_toman": 45000}, {"max_grams": 3000, "fee_toman": 70000}, {"max_grams": None, "fee_toman": 120000}]}
    code = lambda ms: client.put("/me/delivery", json={**body, "vendor_direct": {**vd, "methods": ms}}, headers=u).json().get("detail", {}).get("code")
    assert code([{**post, "bands": post["bands"][:2]}]) == "bands_incomplete"
    assert code([{**post, "bands": [{"max_grams": 3000, "fee_toman": 1}, {"max_grams": 1000, "fee_toman": 2}, {"max_grams": None, "fee_toman": 3}]}]) == "bands_not_ascending"
    assert code([{**peyk, "name_fa": ""}]) == "method_name_required"
    assert code([peyk, {**peyk}]) == "method_name_duplicate"
    assert code([{**peyk, "eta_days_min": 3}]) == "bad_eta"
    assert code([{**peyk, "name_fa": f"روش {i}"} for i in range(5)]) == "too_many_methods"
    r = client.put("/me/delivery", json={**body, "vendor_direct": {**vd, "methods": [peyk, post]}}, headers=u)
    assert r.status_code == 200, r.text
    ms = r.json()["vendor_direct"]["methods"]
    assert [x["name_fa"] for x in ms] == ["پیک", "پست پیشتاز"] and all(x["id"] for x in ms) and ms[1]["flat_toman"] is None
    put = [c for c in fake.calls if c[:2] == ("PUT", "/internal/vendors/9/delivery")][-1][2]
    assert [x["name_fa"] for x in put["delivery"]["vendor_direct"]["methods"]] == ["پیک", "پست پیشتاز"]
    assert "rate_toman" not in put["delivery"]["vendor_direct"] and put["delivery"]["vendor_direct"]["origin_city"]
    # ids are kept on re-save (sub-orders refer to them)
    r2 = client.put("/me/delivery", json={**body, "vendor_direct": {**vd, "methods": ms}}, headers=u).json()
    assert [x["id"] for x in r2["vendor_direct"]["methods"]] == [x["id"] for x in ms]
    r = client.put("/me/delivery", json=body, headers=u)
    put = [c for c in fake.calls if c[:2] == ("PUT", "/internal/vendors/9/delivery")][-1][2]
    assert put["fulfillment_modes"] == ["vendor_direct", "in_person_pickup"]
    assert put["delivery"]["vendor_direct"]["coverage_cities"] == ["تهران"]
    fake.pf = True
    r = client.put("/me/delivery", json={**body, "modes": ["vendor_direct", "platform_fulfilment"]}, headers=u)
    assert r.status_code == 200 and r.json()["modes"] == ["vendor_direct", "platform_fulfilment"]
    # returns inbox: projection from the orders outbox, decisions go back through orders
    ev = {"event_id": "ev-ret-0001", "type": "return.upsert", "data": RET}
    assert client.post("/internal/events", json=ev, headers=INTERNAL_HEADERS).json()["applied"] is True
    lst = client.get("/returns?status=open", headers=u).json()
    assert lst["awaiting"] == 1 and [a["action"] for a in lst["items"][0]["actions"]] == ["approve", "reject"]
    assert client.get("/returns/801", headers=tok(32)).status_code in (403, 404)
    r = client.post("/returns/801/decision", json={"action": "approve", "resolution": "refund", "at_fault": "vendor"}, headers=u)
    assert r.status_code == 200 and r.json()["status"] == "approved" and r.json()["actions"][0]["action"] == "received"
    sent = [c for c in fake.calls if c[1] == "/internal/returns/801/decision"][-1][2]
    assert sent["vendor_id"] == 9 and sent["at_fault"] == "vendor"
    old = {**RET, "version": 1, "status": "requested"}  # stale replay is ignored
    client.post("/internal/events", json={"event_id": "ev-ret-0002", "type": "return.upsert", "data": old}, headers=INTERNAL_HEADERS)
    assert client.get("/returns/801", headers=u).json()["status"] == "approved"
    inbox = client.get("/me/notifications", headers=u).json()
    items = inbox.get("items", inbox) if isinstance(inbox, dict) else inbox
    assert any(n["event"] == "vendor_return_update" for n in items)


def test_core_down_is_502_and_reconcile(monkeypatch):
    fake = FakeCore()
    monkeypatch.setattr(core, "request", fake)
    u, admin = tok(41), tok(1, "super_admin")
    _fill_wizard(u, {"shop_name_fa": "دوم", "slug": "second-shop"}, monkeypatch=monkeypatch)
    client.post("/me/onboarding/submit", headers=u)
    pid = next(v["id"] for v in client.get("/admin/vendors", headers=admin).json() if v["slug"] == "second-shop")
    monkeypatch.setattr(core, "request", lambda *a, **k: (503, {"detail": "core_unreachable"}))
    assert client.post(f"/admin/vendors/{pid}/approve", json={}, headers=admin).status_code == 502
    assert client.get("/me", headers=u).json()["status"] == "submitted"
    # a migrated demo vendor (draft, still linked to a catalog vendor) gets switched off by the sweep
    monkeypatch.setattr(core, "request", fake)
    from app.models import VendorProfile
    db = Session()
    db.add(VendorProfile(user_id=77, shop_name_fa="قدیمی", slug="old-demo", status="draft", catalog_vendor_id=19, catalog_status=""))
    db.commit()
    db.close()
    out = client.post("/admin/maintenance/license-sweep", headers=admin).json()
    assert out["synced"] >= 1 and ("PATCH", "/internal/vendors/19", {"status": "suspended"}) in fake.calls
    assert client.post("/admin/maintenance/license-sweep", headers=admin).json()["synced"] == 0


def test_kyc_privacy_encryption_and_file_access(monkeypatch):
    from sqlalchemy import text
    fake = FakeCore()
    monkeypatch.setattr(core, "request", fake)
    owner, other = tok(301), tok(302)
    st = _fill_wizard(owner, {"shop_name_fa": "فروشگاه خصوصی", "slug": "private-shop"}, monkeypatch=monkeypatch)
    doc = st["licenses"][0]["documents"][0]
    # sensitive values are never stored or returned in clear
    with engine.connect() as c:
        raw = " ".join(str(v) for row in c.execute(text("SELECT national_id_enc FROM vendor_profiles")) for v in row)
        raw += " ".join(str(v) for row in c.execute(text("SELECT iban_enc FROM vendor_payout_accounts")) for v in row)
    assert NID not in raw and IBAN[4:] not in raw
    assert NID not in str(st) and IBAN not in str(st)
    # documents: only the owner (and admins) can read them; no public URL
    r = client.get(f"/me/documents/{doc['id']}/file", headers=owner)
    assert r.status_code == 200 and r.headers["cache-control"].startswith("private") and r.content.startswith(b"%PDF")
    assert r.headers["x-content-type-options"] == "nosniff"
    client.post("/applications", json={"shop_name_fa": "دیگری", "slug": "other-shop"}, headers=other)
    assert client.get(f"/me/documents/{doc['id']}/file", headers=other).status_code == 404
    assert client.get(f"/me/documents/{doc['id']}/file").status_code in (401, 403)
    assert client.get(f"/admin/documents/{doc['id']}/file", headers=other).status_code == 403
    assert client.get(f"/admin/documents/{doc['id']}/file", headers=tok(1, "super_admin")).status_code == 200
    # logo endpoint cannot be used to walk the volume
    assert client.get("/logos/..%2F..%2Fetc%2Fpasswd").status_code == 404
    assert client.get("/logos/" + doc["file_url"].split("/")[-2]).status_code == 404
    # admin reveal is audit-logged
    adm = tok(1, "super_admin")
    pid = st["profile"]["id"]
    assert client.post(f"/admin/vendors/{pid}/reveal", json={"field": "national_id"}, headers=adm).json()["value"] == NID
    audit = client.get(f"/admin/vendors/{pid}/audit", headers=adm).json()
    assert {"revealed_national_id", "document_viewed"} <= {a["action"] for a in audit}
    # the editable rules: submitted is locked
    assert client.post("/me/onboarding/submit", headers=owner).status_code == 200
    assert client.put("/me/onboarding/finance", json={"holder_name": "x y"}, headers=owner).status_code == 409


def test_notification_email_prefs_and_inbox(monkeypatch):
    """Phone-first sellers: optional email (verified by code), per-type email prefs, in-app inbox.
    With VENDOR_EMAIL_ENABLED and non-OTP SMS off, email verification waits and notices stay in-app."""
    from app.config import settings
    fake = FakeCore()
    monkeypatch.setattr(core, "request", fake)
    monkeypatch.setattr(settings, "vendor_email_enabled", False)
    monkeypatch.setattr(settings, "notif_sms_non_otp_enabled", False)
    u = tok(61)
    assert client.post("/applications", json={"shop_name_fa": "فروشگاه اعلان", "slug": "notify-shop"}, headers=u).status_code == 200
    s = client.get("/me/notification-settings", headers=u).json()
    assert s["email"] == "" and s["email_sending_available"] is False and s["email_message_fa"]
    assert s["sms_non_otp_enabled"] is False and all(not g["sms"] for g in s["groups"])
    assert {g["key"] for g in s["groups"]} == {"new_order", "review", "licence", "returns", "fulfilment", "wallet_debt"}
    assert client.put("/me/notification-email", json={"email": "not-an-email"}, headers=u).status_code == 422
    r = client.put("/me/notification-email", json={"email": "Seller@Example.test"}, headers=u)
    assert r.status_code == 200 and r.json()["email"] == "seller@example.test" and r.json()["email_verified"] is False
    assert r.json()["code_sent"] is False
    assert client.post("/me/notification-email/resend", headers=u).json()["detail"]["code"] == "email_unavailable"
    assert client.post("/me/notification-email/verify", json={"code": "123456"}, headers=u).status_code == 503
    assert client.put("/me/notification-settings/prefs", json={"email": {"bogus": True}}, headers=u).status_code == 422
    r = client.put("/me/notification-settings/prefs", json={"email": {"review": True, "licence": True}}, headers=u)
    assert {g["key"]: g["email"] for g in r.json()["groups"]} == {"new_order": False, "review": True, "licence": True, "returns": False, "fulfilment": False, "wallet_debt": False}
    # With non-OTP SMS and email off, submit-type notifications remain in-app only.
    from app import notify
    from app.models import VendorProfile
    db = Session()
    p = db.query(VendorProfile).filter(VendorProfile.user_id == 61).one()
    p.phone = "+989120000061"
    db.commit()
    notify.dispatch(p, "vendor_onboarding_status", {"status_fa": "در انتظار بررسی", "reason": "",
                                                     "panel_url": settings.vendor_panel_url + "/onboarding"}, key="t:1")
    notify.dispatch(p, "vendor_onboarding_status", {"status_fa": "تکراری"}, key="t:1")  # deduped
    db.close()
    sent = [n for n in fake.notified if n["idempotency_key"] == "t:1"]
    assert sent == []
    inbox = client.get("/me/notifications", headers=u).json()
    assert inbox["unread"] == 1 and inbox["items"][0]["title_fa"].startswith("وضعیت فروشگاه")
    assert inbox["items"][0]["link"] == "/onboarding" and inbox["items"][0]["channels"] == ["in_app"]
    # turn email on: code is sent by email only, verify, then opted-in groups also go by email
    monkeypatch.setattr(settings, "vendor_email_enabled", True)
    monkeypatch.setattr(settings, "notif_sms_non_otp_enabled", True)
    assert client.get("/me/notification-settings", headers=u).json()["sms_non_otp_enabled"] is True
    monkeypatch.setattr(settings, "vendor_email_resend_sec", 0)
    fake.notify_status = "skipped"
    failed = client.post("/me/notification-email/resend", headers=u)
    assert failed.status_code == 503 and failed.json()["detail"]["code"] == "email_unavailable"
    from app.models import VendorProfile
    with Session() as db:
        profile = db.query(VendorProfile).filter_by(user_id=61).one()
        assert profile.notify_email_code_hash == "" and profile.notify_email_code_expires_at is None
    fake.notify_status = "queued"
    r = client.post("/me/notification-email/resend", headers=u)
    assert r.status_code == 200 and r.json()["code_sent"] is True
    mail = [n for n in fake.notified if n["event"] == "vendor_email_verify"][-1]
    assert mail["to"] == [{"channel": "email", "address": "seller@example.test"}] and mail["sensitive"] is True
    assert client.post("/me/notification-email/verify", json={"code": "000000" if mail["data"]["code"] != "000000" else "111111"},
                       headers=u).json()["detail"]["code"] == "bad_code"
    r = client.post("/me/notification-email/verify", json={"code": mail["data"]["code"]}, headers=u)
    assert r.status_code == 200 and r.json()["email_verified"] is True
    db = Session()
    p = db.query(VendorProfile).filter(VendorProfile.user_id == 61).one()
    notify.dispatch(p, "vendor_license_expiring", {"license_fa": "پروانه کسب", "days_left": "7", "expires_at": "2027-01-01"}, key="t:2")
    notify.dispatch(p, "vendor_new_suborder", {"suborder_id": 5, "item_count": 1, "subtotal": "1,000"}, key="t:3")
    db.close()
    by_key = {n["idempotency_key"]: {t["channel"] for t in n["to"]} for n in fake.notified}
    assert by_key["t:2"] == {"sms", "email"} and by_key["t:3"] == {"sms"}  # new_order not opted in
    r = client.post("/me/notifications/read", json={"all": True}, headers=u)
    assert r.json()["unread"] == 0 and r.json()["marked"] == 3
    assert client.delete("/me/notification-email", headers=u).json()["email"] == ""
    assert client.get("/me/notifications", headers=tok(62)).status_code == 404  # no application


def test_wholesale_inbox_handles_duplicate_and_out_of_order_events(monkeypatch):
    from app.models import VendorNotification, VendorProfile
    monkeypatch.setenv("FEATURE_WHOLESALE", "true")
    with Session() as db:
        profile = VendorProfile(user_id=3425, slug="wholesale-test", shop_name_fa="آزمون",
                                status="approved", catalog_vendor_id=900)
        db.add(profile)
        db.commit()
        profile_id = profile.id

    snapshot = {"id": 3430, "vendor_id": 900, "status": "requested", "business_name": "آزمون",
                "business_type": "retail", "city": "شیراز", "requested_at": "2026-01-01",
                "updated_at": "2026-01-01", "profile_updated": False, "new_request": True}
    event = {"event_id": "wholesale-3430-create", "sequence": 7, "type": "wholesale_access.upsert", "data": snapshot}
    assert client.post("/internal/events", json=event, headers=INTERNAL_HEADERS).json()["applied"]
    assert client.post("/internal/events", json=event, headers=INTERNAL_HEADERS).json()["duplicate"]
    approved = {**event, "sequence": 9, "event_id": "wholesale-3430-approve",
                "data": {**snapshot, "status": "approved", "new_request": False}}
    assert client.post("/internal/events", json=approved, headers=INTERNAL_HEADERS).json()["applied"]
    replay = {**event, "sequence": 8, "event_id": "wholesale-3430-out-of-order"}
    assert not client.post("/internal/events", json=replay, headers=INTERNAL_HEADERS).json()["applied"]
    inbox = client.get("/wholesale-requests", headers=tok(3425)).json()
    assert inbox[0]["status"] == "approved"
    assert client.get("/wholesale-requests", headers=tok(3425), params={"status": "requested"}).json() == []
    with Session() as db:
        assert db.query(VendorNotification).filter_by(profile_id=profile_id, event="wholesale_request_new").count() == 1


def test_wallet_debt_sweep_hides_products_and_reminds_at_tehran_hours(monkeypatch):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from app.config import settings
    from app.models import VendorNotification, VendorProfile
    from app.selling import sync_wallet_debt

    # Exercise outbound notification routing while keeping the global default
    # (non-OTP SMS disabled) unchanged for other tests and deployments.
    monkeypatch.setattr(settings, "notif_sms_non_otp_enabled", True)

    db = Session()
    profile = VendorProfile(user_id=3426, slug="wallet-debt-reminder-test", shop_name_fa="فروشگاه بدهکار",
                            phone="09120000000", status="approved", catalog_vendor_id=901)
    db.add(profile)
    db.commit()
    calls = []
    notified = []

    def request(method, base_url, path, *, json=None, params=None, files=None):
        calls.append((method, path, json))
        if method == "GET" and path.endswith("/debt-status"):
            return 200, {"debt_toman": 125000, "hide_products": True, "reminder_days": 2}
        return 200, {"id": 901, **(json or {})}

    monkeypatch.setattr(core, "request", request)
    monkeypatch.setattr(core, "notify", lambda payload: notified.append(payload))
    monkeypatch.setattr(settings, "feature_wallet", True)
    monkeypatch.setattr(settings, "feature_wallet_vendor", True)
    now = datetime(2026, 12, 11, 9, 0, tzinfo=ZoneInfo("Asia/Tehran"))
    first = sync_wallet_debt(db, profile, now=now)
    second = sync_wallet_debt(db, profile, now=now)

    assert first == {"hidden": 1, "reminders": 1, "failed": 0}
    assert second == {"hidden": 1, "reminders": 0, "failed": 0}
    assert [row[2] for row in calls if row[0] == "PATCH"] == [{"wallet_hidden": True}, {"wallet_hidden": True}]
    assert len(notified) == 1 and notified[0]["event"] == "vendor_wallet_debt_reminder"
    assert db.query(VendorNotification).filter_by(profile_id=profile.id, event="vendor_wallet_debt_reminder").count() == 1
    db.query(VendorProfile).filter_by(id=profile.id).delete()
    db.commit()
    db.close()


def test_wallet_debt_reminders_respect_quiet_hours_and_wallet_outage(monkeypatch):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from app.config import settings
    from app.models import VendorProfile
    from app.selling import sync_wallet_debt

    db = Session()
    profile = VendorProfile(user_id=3427, slug="wallet-debt-quiet-test", shop_name_fa="فروشگاه بدهکار",
                            phone="09120000000", status="approved", catalog_vendor_id=902)
    db.add(profile)
    db.commit()
    calls, notified = [], []
    monkeypatch.setattr(settings, "feature_wallet", True)
    monkeypatch.setattr(settings, "feature_wallet_vendor", True)
    monkeypatch.setattr(core, "notify", lambda payload: notified.append(payload))
    monkeypatch.setattr(core, "request", lambda method, base_url, path, **kwargs: (
        calls.append((method, path, kwargs.get("json"))) or
        ((200, {"debt_toman": 125000, "hide_products": True, "reminder_days": 2})
         if method == "GET" else (200, {"id": 902}))
    ))
    quiet = sync_wallet_debt(db, profile, now=datetime(2026, 12, 11, 7, 0, tzinfo=ZoneInfo("Asia/Tehran")))
    assert quiet["hidden"] == 1 and quiet["reminders"] == 0 and not notified

    calls.clear()
    monkeypatch.setattr(core, "request", lambda *args, **kwargs: (503, {"detail": "wallet_unavailable"}))
    unavailable = sync_wallet_debt(db, profile, now=datetime(2026, 12, 11, 10, 0, tzinfo=ZoneInfo("Asia/Tehran")))
    assert unavailable["failed"] == 1 and not [call for call in calls if call[0] == "PATCH"]
    db.query(VendorProfile).filter_by(id=profile.id).delete()
    db.commit()
    db.close()

