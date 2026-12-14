from conftest import INTERNAL_HEADERS
import os
os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "test-secret")
os.environ.setdefault("FAKE_GATEWAY_AUTO_APPROVE", "true")

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
import jwt
from app.db import Base, get_db
from app.main import app
from app.models import Gateway
from app import models  # noqa
import app.main as main_mod

engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base.metadata.create_all(bind=engine)

def override_db():
    db = TestingSession()
    try:
        if not db.query(Gateway).filter(Gateway.code == "fake").first():
            db.add(Gateway(code="fake", name_fa="آزمایشی", is_enabled=True))
            db.commit()
        yield db
    finally:
        db.close()

app.dependency_overrides[get_db] = override_db
client = TestClient(app)

class FakeResp:
    def __init__(self, data, code=200):
        self._data = data
        self.status_code = code
        self.text = str(data)
    def json(self):
        return self._data

class FakeClient:
    """Orders service stand-in. ORDERS[id] = payable view; MARK = HTTP code of mark-paid."""
    ORDERS = {1: {"id": 1, "user_id": 7, "status": "pending", "total_toman": 5000, "payable": True, "reason": ""}}
    MARK = 200
    WALLET_DEPOSIT_STATUS = 200
    WALLET_TOPUP_POLICY_STATUS = 200
    WALLET_TOPUP_STATUS = 200
    WALLET_ORDER_HOLD_STATUS = 200
    WALLET_ORDER_CAPTURE_STATUS = 200
    WALLET_ORDER_RECOVER_STATUS = 200
    WALLET_ORDER_RELEASE_STATUS = 200
    WALLET_ORDER_RECOVERY_DEBT = 0
    NOTIFICATION_STATUS = 200
    RECON: list = []
    def __init__(self, *a, **k): pass
    def __enter__(self): return self
    def __exit__(self, *a): pass
    def get(self, url, headers=None, params=None):
        u = str(url)
        if "/internal/payments-recon" in u:
            return FakeResp({"orders": list(FakeClient.RECON)})
        oid = int(u.rstrip("/").split("/")[-2]) if u.endswith("/payable") else 1
        o = FakeClient.ORDERS.get(oid)
        return FakeResp(dict(o)) if o else FakeResp({"detail": "nf"}, 404)
    posts: list = []
    post_bodies: list = []
    def post(self, url, json=None, headers=None, **kw):
        FakeClient.posts.append((url, dict(headers or {})))
        FakeClient.post_bodies.append((str(url), dict(json or {})))
        if "/internal/holders/vendor/" in str(url) and str(url).endswith("/deposits"):
            return FakeResp({"ok": True}, FakeClient.WALLET_DEPOSIT_STATUS)
        if "/internal/holders/customer/" in str(url) and str(url).endswith("/topup-policy"):
            return FakeResp({"allowed": True, "max_toman": None, "max_balance_toman": None},
                            FakeClient.WALLET_TOPUP_POLICY_STATUS)
        if "/internal/holders/customer/" in str(url) and str(url).endswith("/topups"):
            return FakeResp({"ok": True, "max_balance_exceeded": False}, FakeClient.WALLET_TOPUP_STATUS)
        if "/order-holds/" in str(url) and str(url).endswith("/recover-capture"):
            return FakeResp({"status": "captured", "recovery_debt_toman": FakeClient.WALLET_ORDER_RECOVERY_DEBT},
                            FakeClient.WALLET_ORDER_RECOVER_STATUS)
        if "/order-holds/" in str(url) and str(url).endswith("/capture"):
            return FakeResp({"status": "captured", "recovery_debt_toman": 0}, FakeClient.WALLET_ORDER_CAPTURE_STATUS)
        if "/order-holds/" in str(url) and str(url).endswith("/release"):
            return FakeResp({"status": "released"}, FakeClient.WALLET_ORDER_RELEASE_STATUS)
        if "/order-holds" in str(url):
            return FakeResp({"status": "active", "hold_id": 1}, FakeClient.WALLET_ORDER_HOLD_STATUS)
        if str(url).endswith("/internal/send"):
            return FakeResp({"ok": True}, FakeClient.NOTIFICATION_STATUS)
        if "/internal/mark-paid/" in str(url):
            oid = int(str(url).rstrip("/").split("/")[-1])
            if FakeClient.MARK == 200 and oid in FakeClient.ORDERS:
                FakeClient.ORDERS[oid].update(payable=False, reason="paid")
            return FakeResp({"id": oid, "status": "paid"} if FakeClient.MARK == 200 else {"detail": {"code": "order_not_payable"}}, FakeClient.MARK)
        return FakeResp({"ok": True})

main_mod.httpx.Client = FakeClient

def auth(realm="customer"):
    role = "vendor" if realm == "seller" else "super_admin" if realm == "admin" else "content_creator" if realm == "creator" else "customer"
    token = jwt.encode({"sub": "7", "role": role, "type": "access"}, "test-secret", algorithm="HS256")
    return {"Authorization": f"Bearer {token}"}

def test_health():
    assert client.get("/health").json()["service"] == "payments"

def test_fake_pay_flow():
    h = auth()
    r = client.post("/pay", json={"order_id": 1, "gateway_code": "fake"}, headers=h)
    assert r.status_code == 200
    data = r.json()
    assert data["authority"].startswith("FAKE-")
    # Follow callback (TestClient does not follow external redirects to same host path cleanly with RedirectResponse)
    cb = client.get(f"/callback?Authority={data['authority']}&Status=OK&order_id=1", follow_redirects=False)
    assert cb.status_code in (302, 307)
    mark = [h for (u, h) in FakeClient.posts if "/internal/mark-paid/" in u]
    assert mark and mark[-1].get("X-Internal-Token") == INTERNAL_HEADERS["X-Internal-Token"]


def test_internal_routes_need_token():
    assert client.get("/internal/anything").status_code == 403
    assert client.get("/internal/anything", headers={"X-Internal-Token": "wrong"}).status_code == 403


def test_authorize_wallet_topup_accepts_unlimited_policy_with_null_caps():
    main_mod._authorize_wallet_topup(7, 50_000_000_000)


def test_docs_disabled():
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404


def test_payment_purpose_requires_its_owner_realm(monkeypatch):
    monkeypatch.setattr(main_mod.settings, "feature_wallet", True)
    monkeypatch.setattr(main_mod.settings, "feature_wallet_vendor", True)
    customer_to_seller = client.post("/pay", json={
        "purpose": "vendor_deposit", "subject_id": 77, "amount_toman": 1000, "gateway_code": "fake",
    }, headers=auth("customer"))
    seller_to_customer = client.post("/pay", json={
        "order_id": 1, "purpose": "order", "gateway_code": "fake",
    }, headers=auth("seller"))
    admin_to_customer = client.post("/pay", json={
        "order_id": 1, "purpose": "order", "gateway_code": "fake",
    }, headers=auth("admin"))
    creator_to_customer = client.post("/pay", json={
        "order_id": 1, "purpose": "order", "gateway_code": "fake",
    }, headers=auth("creator"))
    creator_to_seller = client.post("/pay", json={
        "purpose": "vendor_deposit", "subject_id": 77, "amount_toman": 1000, "gateway_code": "fake",
    }, headers=auth("creator"))
    assert [customer_to_seller.status_code, seller_to_customer.status_code,
            admin_to_customer.status_code, creator_to_customer.status_code,
            creator_to_seller.status_code] == [403, 403, 403, 403, 403]
