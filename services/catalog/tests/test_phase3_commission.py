"""Phase 3a: commission on the category tree (item price only, retail channel) + restricted-sale caps."""
import os
os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "test-secret")

import jwt
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from conftest import INTERNAL_HEADERS as IH
from app.db import Base, get_db
from app.main import app
from app.models import Category, Subcategory, Product

engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
S = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base.metadata.create_all(bind=engine)


def _db():
    db = S()
    try:
        yield db
    finally:
        db.close()


ADMIN = {"Authorization": "Bearer " + jwt.encode({"sub": "1", "role": "super_admin", "type": "access", "name": "مدیر"}, "test-secret", algorithm="HS256")}
CUST = {"Authorization": "Bearer " + jwt.encode({"sub": "5", "role": "customer", "type": "access"}, "test-secret", algorithm="HS256")}


def _seed():
    db = S()
    c1 = Category(slug="cig", name_fa="سیگار"); c2 = Category(slug="hk", name_fa="قلیان")
    db.add_all([c1, c2]); db.flush()
    s1 = Subcategory(category_id=c1.id, slug="slim", name_fa="باریک"); s2 = Subcategory(category_id=c1.id, slug="king", name_fa="کینگ")
    s3 = Subcategory(category_id=c2.id, slug="tob", name_fa="تنباکو")
    db.add_all([s1, s2, s3]); db.flush()
    p1 = Product(sku="C3-1", name_fa="الف", subcategory_id=s1.id, price_toman=100)
    p2 = Product(sku="C3-2", name_fa="ب", subcategory_id=s2.id, price_toman=100)
    p3 = Product(sku="C3-3", name_fa="ج", subcategory_id=s3.id, price_toman=100)
    p4 = Product(sku="C3-4", name_fa="د", price_toman=100)
    db.add_all([p1, p2, p3, p4]); db.commit()
    ids = dict(c1=c1.id, c2=c2.id, s1=s1.id, s2=s2.id, s3=s3.id, p1=p1.id, p2=p2.id, p3=p3.id, p4=p4.id)
    db.close()
    return ids


def _rates(c, ids):
    body = {"lines": [{"product_id": ids[k], "vendor_id": 11, "qty": 1} for k in ("p1", "p2", "p3", "p4")]}
    return {ln["product_id"]: (ln["rate_bp"], ln["scope"]) for ln in c.post("/internal/checkout-rules", json=body, headers=IH).json()["lines"]}


def test_phase3_commission_tree_inheritance_and_caps(monkeypatch):
    app.dependency_overrides[get_db] = _db
    c = TestClient(app)
    ids = _seed()
    assert c.get("/admin/commission-tree", headers=CUST).status_code == 403
    r = _rates(c, ids)
    assert r[ids["p1"]] == (0, "none")                                    # no rule at all → 0
    put = lambda **b: c.put("/admin/commission-rates", json=b, headers=ADMIN)
    assert put(rate_bp=500).status_code == 200                              # global default 5%
    assert put(category_id=ids["c1"], rate_bp=800).status_code == 200       # سیگار 8%
    t = put(subcategory_id=ids["s1"], rate_bp=900)                          # باریک 9%
    assert t.status_code == 200
    r = _rates(c, ids)
    assert r[ids["p1"]] == (900, "subcategory") and r[ids["p2"]] == (800, "category")
    assert r[ids["p3"]] == (500, "default") and r[ids["p4"]] == (500, "default")
    tree = {x["id"]: x for x in t.json()["categories"]}
    cig = tree[ids["c1"]]
    subs = {s["id"]: s for s in cig["subcategories"]}
    assert cig["rate_bp"] == 800 and subs[ids["s1"]]["rate_bp"] == 900 and subs[ids["s2"]]["rate_bp"] is None
    assert subs[ids["s2"]]["effective_bp"] == 800 and subs[ids["s2"]]["source"] == "category"     # shown as inherited
    assert tree[ids["c2"]]["rate_bp"] is None and tree[ids["c2"]]["source"] == "default"
    # updating a node keeps one row; null removes it → inherit again
    assert put(subcategory_id=ids["s1"], rate_bp=950).status_code == 200
    assert _rates(c, ids)[ids["p1"]] == (950, "subcategory")
    assert put(subcategory_id=ids["s1"], rate_bp=None).status_code == 200
    assert _rates(c, ids)[ids["p1"]] == (800, "category")
    assert put(rate_bp=10001).status_code == 422
    assert put(rate_bp=100, channel="b2b").status_code == 422
    # wholesale rows do not affect retail
    assert put(category_id=ids["c1"], rate_bp=300, channel="wholesale").status_code == 422
    monkeypatch.setenv("FEATURE_WHOLESALE", "true")
    assert put(category_id=ids["c1"], rate_bp=300, channel="wholesale").status_code == 200
    assert _rates(c, ids)[ids["p2"]] == (800, "category")
    pub = c.get("/internal/commission-tree", headers=IH).json()
    assert pub["default_bp"] == 500 and "کالا" in pub["note_fa"] and "is_active" not in pub["categories"][0]
    # restricted category with a per-order cap (counts every product of the category)
    assert c.patch(f"/admin/categories/{ids['c1']}/sale-rules", json={"restricted": True, "max_qty_per_order": 3}, headers=ADMIN).status_code == 200
    r = c.post("/internal/checkout-rules", json={"lines": [{"product_id": ids["p1"], "vendor_id": 11, "qty": 2},
                                                           {"product_id": ids["p2"], "vendor_id": 12, "qty": 2}]}, headers=IH).json()
    assert r["restricted"] is True and r["violations"][0]["max_qty"] == 3 and "۳" in r["violations"][0]["message_fa"]
    r = c.post("/internal/checkout-rules", json={"lines": [{"product_id": ids["p1"], "vendor_id": 11, "qty": 3}]}, headers=IH).json()
    assert r["violations"] == []
    cats = {x["id"]: x for x in c.get("/categories").json()}
    assert cats[ids["c1"]]["restricted"] is True and cats[ids["c1"]]["max_qty_per_order"] == 3
    assert c.post("/internal/checkout-rules", json={"lines": []}).status_code in (401, 403)
