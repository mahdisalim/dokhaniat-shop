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
    def __init__(self, *a, **k): pass
    def __enter__(self): return self
    def __exit__(self, *a): pass
    def get(self, url, headers=None):
        return FakeResp({"id": 1, "user_id": 7, "status": "pending_payment", "total_toman": 5000})
    posts: list = []
    def post(self, url, json=None, headers=None, **kw):
        FakeClient.posts.append((url, dict(headers or {})))
        return FakeResp({"id": 1, "status": "paid"})

main_mod.httpx.Client = FakeClient

def auth():
    token = jwt.encode({"sub": "7", "role": "customer", "type": "access"}, "test-secret", algorithm="HS256")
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


def test_docs_disabled():
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404
