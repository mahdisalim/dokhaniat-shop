"""Phase 0.5: vertical content pack (tobacco) — category-bound attribute schema, facets without products,
range filters, articles from ARTICLES_PATH."""
import os
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "test-secret")

import yaml
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import Base, get_db
from app.main import app
from app import models  # noqa
from app.models import Article, Category, Product, ProductType, Subcategory

ROOT = Path(__file__).resolve().parents[3]
SCHEMA = ROOT / "services/catalog/content/verticals/tobacco/product-schema.yaml"
SITE = ROOT / "content/verticals/tobacco/site.yaml"
ARTICLES = ROOT / "services/catalog/content/verticals/tobacco/articles.yaml"

engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base.metadata.create_all(bind=engine)


def _db():
    db = Session()
    try:
        yield db
    finally:
        db.close()


def _seed(monkeypatch):
    from app.seed import _sync_catalog
    from app import plan_seed
    db = Session()
    data = yaml.safe_load(SITE.read_text(encoding="utf-8"))
    _sync_catalog(db, data)
    db.commit()
    monkeypatch.setenv("PRODUCT_SCHEMA_PATH", str(SCHEMA))
    plan_seed.seed_schema(db)
    db.commit()
    return db


def test_pack_files_are_consistent():
    site = yaml.safe_load(SITE.read_text(encoding="utf-8"))
    schema = yaml.safe_load(SCHEMA.read_text(encoding="utf-8"))
    cats = {c["slug"] for c in site["categories"]}
    assert len(cats) >= 5 and all(len(c["subcategories"]) >= 5 for c in site["categories"])
    subs = [s["slug"] for c in site["categories"] for s in c["subcategories"]]
    assert len(subs) == len(set(subs))
    assert {t["category"] for t in schema["types"]} <= cats
    assert schema["fields"][0]["key"] == "brand"  # brand is the first (first-class) filter


def test_category_facets_without_products_and_range_filter(monkeypatch):
    app.dependency_overrides[get_db] = _db
    client = TestClient(app)
    db = _seed(monkeypatch)
    vape = db.query(Category).filter_by(slug="vape").one()
    assert {t.key for t in db.query(ProductType).filter_by(category_id=vape.id)} >= {"disposable-pod", "e-liquid"}

    r = client.get("/products/facets", params={"category_slug": "vape"}).json()
    keys = [f["key"] for f in r["facets"]]
    assert keys[0] == "brand" and "puff_count" in keys and "battery_mah" in keys and "rechargeable" in keys
    assert r["schema_scoped"] is True
    assert {t["key"] for t in r["types"]} >= {"disposable-pod", "pod-system"}
    rech = next(f for f in r["facets"] if f["key"] == "rechargeable")
    assert [o["value"] for o in rech["options"]] == ["1", "0"]
    # subcategory scope resolves to its category's schema
    r2 = client.get("/products/facets", params={"subcategory_slug": "hookah-tobacco"}).json()
    assert "net_weight_g" in [f["key"] for f in r2["facets"]]

    sub = db.query(Subcategory).filter_by(slug="disposable-pod").one()
    for i, puffs in enumerate([3000, 9000]):
        db.add(Product(subcategory_id=sub.id, sku=f"POD-{i}", name_fa=f"پاد {i}", price_toman=100000, stock=5,
                       is_active=True, product_type="disposable-pod",
                       specs_json='{"brand": "نمونه", "puff_count": %d}' % puffs))
    db.commit()
    rows = client.get("/products", params={"category_slug": "vape", "spec.puff_count": "5000.."}).json()
    items = rows["items"] if isinstance(rows, dict) else rows
    assert [p["sku"] for p in items] == ["POD-1"]


def test_articles_from_vertical_pack(monkeypatch):
    from app import plan_seed
    monkeypatch.setenv("ARTICLES_PATH", str(ARTICLES))
    arts = plan_seed.load_articles()
    assert len(arts) >= 3 and all(a["status"] == "published" and a["cover"] for a in arts)
    assert all(not a["slug"].startswith("what-is-bms") for a in arts)
