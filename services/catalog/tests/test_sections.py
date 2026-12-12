"""Round 6: sections/subsections API, product & project links, builder source filter, seed."""
import json
import os
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "test-secret")

import pytest
import yaml
from fastapi.testclient import TestClient
import jwt
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import Base, get_db
from app.main import app
from app import models
from app.seed import _sync_catalog
from app.builder.seed import seed_builder_rules

ROOT = Path(__file__).resolve().parents[3]
SITE = yaml.safe_load((ROOT / "content" / "verticals" / "smart-building" / "site.yaml").read_text(encoding="utf-8"))

engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def _db():
    db = Session()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(scope="module", autouse=True)
def seeded():
    Base.metadata.create_all(bind=engine)
    prev = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = _db
    db = Session()
    # old dev structure that must be pruned
    old = models.Category(slug="category-2", name_fa="نور و روشنایی", description_fa="")
    db.add(old); db.flush()
    db.add(models.Subcategory(category_id=old.id, slug="sub-2a", name_fa="زیر"))
    # old standalone «آینه هوشمند» category with the real mirror product inside it
    mirror = models.Category(slug="smart-mirror", name_fa="آینه هوشمند", description_fa="")
    db.add(mirror); db.flush()
    mw = models.Subcategory(category_id=mirror.id, slug="mirror-wall", name_fa="آینه دیواری")
    db.add(mw); db.flush()
    db.add(models.Product(subcategory_id=mw.id, sku="MIRROR-WALL-01", name_fa="آینه هوشمند دیواری پرو",
                          description_fa="", specs_json="{}", price_toman=1, stock=1))
    db.commit()
    _sync_catalog(db, SITE, prune=True)
    db.commit()
    os.environ["BUILDER_RULES_PATH"] = str(ROOT / "content" / "builder-rules.yaml")
    seed_builder_rules(db)
    db.close()
    yield
    if prev is not None:
        app.dependency_overrides[get_db] = prev
    else:
        app.dependency_overrides.pop(get_db, None)


client = TestClient(app)


def H():
    tok = jwt.encode({"sub": "1", "role": "admin", "type": "access"}, "test-secret", algorithm="HS256")
    return {"Authorization": f"Bearer {tok}"}


def test_structure_matches_ceo_brief():
    secs = client.get("/sections").json()
    assert [s["slug"] for s in secs] == ["smart-building", "smart-lock", "industrial", "solar"]
    assert [s["name_fa"] for s in secs] == ["ساختمان هوشمند", "دستگیره هوشمند", "هوشمندسازی صنعتی", "نیروگاه خورشیدی"]
    by = {s["slug"]: s for s in secs}
    assert len(by["smart-building"]["subcategories"]) == 8
    assert by["smart-building"]["subcategories"][0]["name_fa"] == "سیستم مدیریت هوشمند ساختمان (BMS)"
    assert by["smart-building"]["subcategories"][1]["tagline_fa"] == "روشنایی، پرده برقی، تهویه، امنیت و کنترل از راه دور"
    assert [s["name_fa"] for s in by["solar"]["subcategories"]] == [
        "سیستم خورشیدی هیبریدی", "نیروگاه خورشیدی صنعتی و تجاری", "نیروگاه خورشیدی خانگی"]
    assert len(by["industrial"]["subcategories"]) == 5
    assert by["industrial"]["subcategories"][-1]["page_kind"] == "projects"
    assert by["smart-lock"]["has_subsections"] is False
    assert by["smart-building"]["has_subsections"] is True
    # pruned old dev categories
    assert "category-2" not in by


def test_mega_menu_hides_default_sub():
    mm = client.get("/mega-menu").json()
    lock = next(c for c in mm if c["slug"] == "smart-lock")
    assert lock["subcategories"] == []
    sb = next(c for c in mm if c["slug"] == "smart-building")
    assert len(sb["subcategories"]) == 8 and sb["tagline_fa"]


def test_section_and_subsection_pages():
    d = client.get("/sections/smart-building").json()
    assert d["product_count"] >= 8 - 0  # 8 demo products in smart-building subsections
    assert d["benefits"] and d["applications"]
    sub = client.get("/sections/smart-building/smart-home").json()
    assert sub["show_builder"] is True
    assert sub["consult_type_effective"] == "smart_home"
    assert sub["section"]["slug"] == "smart-building"
    skus = {p["sku"] for p in sub["products"]}
    # linked via extra_subcategory_slugs
    assert {"DEMO-LIGHT-01", "DEMO-HUB-01", "DEMO-CAM-01", "DEMO-CLIM-01"} <= skus
    bms = client.get("/sections/smart-building/bms").json()
    assert bms["products"] == [] and bms["consult_type_effective"] == "bms"
    assert client.get("/sections/smart-lock/smart-lock-all").status_code == 404
    assert client.get("/sections/nope").status_code == 404
    assert client.get("/sections/solar/bms").status_code == 404


def test_products_filter_includes_links_and_sort():
    sub = client.get("/sections/smart-building/smart-home").json()
    r = client.get(f"/products?subcategory_id={sub['id']}").json()
    assert {"DEMO-LIGHT-01", "DEMO-HUB-01"} <= {p["sku"] for p in r}
    r2 = client.get("/products?subcategory_slug=smart-home").json()
    assert {p["id"] for p in r2} == {p["id"] for p in r}
    r3 = client.get("/products?category_slug=smart-building&sort=price_asc").json()
    prices = [p["price_toman"] for p in r3]
    assert prices == sorted(prices) and len(r3) == 8
    assert client.get("/products?category_slug=solar").json() == []
    assert client.get("/products?category_slug=unknown").json() == []
    rows = client.get("/products?in_stock=true").json()
    assert all(p.get("stock_status") in ("in_stock", "low") for p in rows)
    assert all("stock" not in p and "on_hand" not in p and "reserved" not in p for p in rows)


def test_search_suggest_sections_and_products():
    d = client.get("/search/suggest", params={"q": "هتل"}).json()
    assert any(s["href"] == "/category/smart-building/hotel-grms" for s in d["sections"])
    d = client.get("/search/suggest", params={"q": "آینه"}).json()
    assert any(p["sku"].startswith("MIRROR") for p in d["products"])
    assert client.get("/search/suggest").json() == {"products": [], "sections": []}
    # legacy endpoint unchanged
    assert isinstance(client.get("/search", params={"q": "آینه"}).json(), list)


def test_admin_section_cms():
    assert client.get("/admin/sections").status_code in (401, 403)
    tree = client.get("/admin/sections", headers=H()).json()
    sb = next(s for s in tree["sections"] if s["slug"] == "smart-building")
    r = client.patch(f"/admin/sections/categories/{sb['id']}", headers=H(),
                     json={"tagline_fa": "متن تازه", "benefits": ["الف", " ", "ب"], "applications": ["خانه"]})
    assert r.status_code == 200
    d = client.get("/sections/smart-building").json()
    assert d["tagline_fa"] == "متن تازه" and d["benefits"] == ["الف", "ب"]
    assert client.patch(f"/admin/sections/categories/{sb['id']}", headers=H(), json={"consult_type": "bad"}).status_code == 422
    assert client.patch(f"/admin/sections/categories/{sb['id']}", headers=H(), json={"slug": "Bad Slug"}).status_code == 422
    assert client.patch(f"/admin/sections/categories/{sb['id']}", headers=H(), json={"image_path": "http://evil/x.png"}).status_code == 422
    # hide subsection then show again
    hotel = next(s for s in sb["subcategories"] if s["slug"] == "hotel-grms")
    assert client.patch(f"/admin/sections/subcategories/{hotel['id']}", headers=H(), json={"is_active": False}).status_code == 200
    assert client.get("/sections/smart-building/hotel-grms").status_code == 404
    client.patch(f"/admin/sections/subcategories/{hotel['id']}", headers=H(), json={"is_active": True})
    # reorder
    ids = [s["id"] for s in sb["subcategories"]]
    rev = list(reversed(ids))
    assert client.post("/admin/sections/reorder", headers=H(), json={"kind": "subcategory", "ids": rev}).status_code == 200
    assert client.get("/sections/smart-building").json()["subcategories"][0]["id"] == rev[0]
    client.post("/admin/sections/reorder", headers=H(), json={"kind": "subcategory", "ids": ids})
    mixed = [ids[0], tree["sections"][2]["subcategories"][0]["id"]]
    assert client.post("/admin/sections/reorder", headers=H(), json={"kind": "subcategory", "ids": mixed}).status_code == 422
    # create subsection
    r = client.post(f"/admin/sections/categories/{sb['id']}/subcategories", headers=H(),
                    json={"slug": "test-sub", "name_fa": "زیربخش تست"})
    assert r.status_code == 200
    assert client.post(f"/admin/sections/categories/{sb['id']}/subcategories", headers=H(),
                       json={"slug": "test-sub", "name_fa": "دوباره"}).status_code == 400
    # image upload: type check
    up = client.post(f"/admin/sections/subcategories/{r.json()['id']}/image", headers=H(),
                     files={"file": ("x.exe", b"MZ", "application/octet-stream")})
    assert up.status_code == 422


def test_admin_product_links():
    p = client.get("/products", params={"q": "MIRROR-ACC"}).json()[0]
    tree = client.get("/admin/sections", headers=H()).json()["sections"]
    sm = next(s for s in tree[0]["subcategories"] if s["slug"] == "smart-home")
    r = client.put(f"/admin/products/{p['id']}/subcategories", headers=H(), json={"subcategory_ids": [sm["id"], p["subcategory_id"]]})
    assert r.status_code == 200 and r.json()["subcategory_ids"] == [sm["id"]]  # primary dropped
    assert p["id"] in {x["id"] for x in client.get(f"/products?subcategory_id={sm['id']}").json()}
    assert client.get(f"/admin/products/{p['id']}/preview", headers=H()).json()["subcategory_ids"] == [sm["id"]]
    assert client.put(f"/admin/products/{p['id']}/subcategories", headers=H(), json={"subcategory_ids": [999999]}).status_code == 404
    client.put(f"/admin/products/{p['id']}/subcategories", headers=H(), json={"subcategory_ids": []})


def test_project_links_and_filters():
    tree = client.get("/admin/sections", headers=H()).json()["sections"]
    ind = next(s for s in tree if s["slug"] == "industrial")
    rtls = next(s for s in ind["subcategories"] if s["slug"] == "rtls")
    r = client.post("/admin/projects", headers=H(), json={
        "slug": "t-proj", "title_fa": "پروژهٔ آزمایشی", "is_published": True,
        "category_ids": [ind["id"]], "subcategory_ids": [rtls["id"]]})
    assert r.status_code == 200, r.text
    assert r.json()["sections"]
    assert [x["slug"] for x in client.get("/projects", params={"category_slug": "industrial"}).json()] == ["t-proj"]
    assert [x["slug"] for x in client.get("/projects", params={"subcategory_slug": "rtls"}).json()] == ["t-proj"]
    assert client.get("/projects", params={"category_slug": "solar"}).json() == []
    assert client.get("/sections/industrial/industrial-projects").json()["projects"][0]["slug"] == "t-proj"
    assert client.get("/sections/industrial/rtls").json()["projects"][0]["slug"] == "t-proj"
    assert client.get("/sections/industrial").json()["projects"][0]["slug"] == "t-proj"
    pid = r.json()["id"]
    client.patch(f"/admin/projects/{pid}", headers=H(), json={"slug": "t-proj", "title_fa": "پروژهٔ آزمایشی", "category_ids": [], "subcategory_ids": []})
    assert client.get("/projects", params={"category_slug": "industrial"}).json() == []
    client.delete(f"/admin/projects/{pid}", headers=H())


def test_builder_uses_only_source_subsections():
    meta = client.get("/builder/meta").json()
    assert "smart-home" in meta["source_subcategory_slugs"]
    rec = client.post("/builder/recommend", json={"budget_toman": 400_000_000, "rooms": {"living": 1, "bathroom": 1, "entrance": 1},
                                                   "building_state": "ready", "priorities": ["comfort", "security"]}).json()
    assert rec["packages"], rec
    # untyped demo rows never match a need by themselves: every slot is a product from the source
    # subsections or a consult line (no demo SKU hints any more)
    skus = {it["sku"] for pkg in rec["packages"] for it in pkg["items"] if not it["consult"]}
    assert skus <= {"MIRROR-WALL-01", "MIRROR-VANITY-01", "MIRROR-ACC-01", "DEMO-LIGHT-01", "DEMO-CLIM-01", "DEMO-CAM-01", "DEMO-HUB-01"}
    assert all(it["consult"] or it["product_id"] for pkg in rec["packages"] for it in pkg["items"])


def test_seed_idempotent():
    db = Session()
    _sync_catalog(db, SITE, prune=True)
    db.commit()
    assert db.query(models.Category).count() == 4
    assert db.query(models.Product).filter(models.Product.sku == "DEMO-HUB-01").count() == 1
    db.close()


def test_smart_mirror_is_not_a_standalone_category():
    c = TestClient(app)
    cats = c.get("/categories").json()
    names = [x["name_fa"] for x in cats] + [s["name_fa"] for x in cats for s in x["subcategories"]]
    slugs = [x["slug"] for x in cats] + [s["slug"] for x in cats for s in x["subcategories"]]
    assert not any("mirror" in s for s in slugs), slugs
    assert not any(n.strip() == "آینه هوشمند" for n in names), names
    assert c.get("/sections/smart-mirror").status_code == 404
    assert c.get("/products", params={"category_slug": "smart-mirror"}).json() == []
    db = Session()
    try:
        mirrors = db.query(models.Product).filter(models.Product.sku.like("MIRROR-%")).all()
        assert {p.sku for p in mirrors} == {"MIRROR-WALL-01", "MIRROR-VANITY-01", "MIRROR-ACC-01"}
        for p in mirrors:
            sub = db.get(models.Subcategory, p.subcategory_id)
            assert sub.slug == "special-solutions" and sub.category.slug == "smart-building", (p.sku, sub.slug)
        # the pre-existing product row was re-homed, not duplicated
        assert db.query(models.Product).filter(models.Product.sku == "MIRROR-WALL-01").count() == 1
    finally:
        db.close()
    page = c.get("/sections/smart-building/special-solutions").json()
    assert {p["sku"] for p in page["products"]} >= {"MIRROR-WALL-01", "MIRROR-VANITY-01", "MIRROR-ACC-01"}


def test_csv_import_uses_section_slugs_and_extra_links():
    csv_text = (
        "sku,name_fa,price_toman,stock,category_slug,subcategory_slug,extra_subcategory_slugs\n"
        "LOCK-T1,دستگیره تست,1000,2,smart-lock,,\n"
        "MOD-T1,ماژول تست,2000,3,smart-building,control-modules,smart-home\n"
        "BAD-T1,نامعتبر,1,1,solar,bms,\n"
    )
    r = client.post("/admin/import/csv", headers=H(), files={"file": ("c.csv", csv_text.encode("utf-8"), "text/csv")})
    assert r.status_code == 200, r.text
    body = r.json()
    assert any(e["row"] == 4 for e in body.get("errors", [])), body
    db = Session()
    try:
        lock = db.query(models.Product).filter(models.Product.sku == "LOCK-T1").one()
        sub = db.get(models.Subcategory, lock.subcategory_id)
        assert sub.category.slug == "smart-lock" and sub.is_default
        assert db.query(models.Subcategory).filter(models.Subcategory.category_id == sub.category_id).count() == 1
        assert db.query(models.Product).filter(models.Product.sku == "BAD-T1").count() == 0
    finally:
        db.close()
    skus = {p["sku"] for p in client.get("/products", params={"subcategory_slug": "smart-home"}).json()}
    assert "MOD-T1" in skus
    assert "LOCK-T1" in {p["sku"] for p in client.get("/sections/smart-lock").json()["products"]}


def test_admin_create_top_level_section():
    r = client.post("/admin/sections/categories", headers=H(), json={"slug": "qa-new-sec", "name_fa": "بخش آزمایشی", "tagline_fa": "شعار"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["slug"] == "qa-new-sec" and body["name_fa"] == "بخش آزمایشی"
    assert body["has_subsections"] is False
    assert any(s.get("is_default") for s in body["subcategories"])
    # unique slug
    assert client.post("/admin/sections/categories", headers=H(), json={"slug": "qa-new-sec", "name_fa": "دوباره"}).status_code == 400
    assert client.post("/admin/sections/categories", headers=H(), json={"slug": "Bad Slug", "name_fa": "بد"}).status_code == 422
    # public section page exists
    live = client.get("/sections/qa-new-sec")
    assert live.status_code == 200 and live.json()["name_fa"] == "بخش آزمایشی"


def test_delete_section_reassign_guard():
    # new section
    r = client.post("/admin/sections/categories", headers=H(), json={"slug": "qa-del-sec", "name_fa": "حذف‌شونده"})
    assert r.status_code == 200, r.text
    src = r.json()
    default = next(s for s in src["subcategories"] if s["is_default"])
    prod = client.post("/admin/products", headers=H(), json={
        "subcategory_id": default["id"], "sku": "SKU-DEL-SEC", "name_fa": "محصول بخش حذف",
        "price_toman": 1000, "stock": 1, "is_active": True,
    })
    assert prod.status_code == 200, prod.text
    pid = prod.json()["id"]
    blocked = client.delete(f"/admin/sections/categories/{src['id']}", headers=H())
    assert blocked.status_code == 409
    # destination in another existing section (smart-lock default)
    tree = client.get("/admin/sections", headers=H()).json()
    dest = None
    for c in tree["sections"]:
        if c["id"] != src["id"]:
            dest = (c["subcategories"] or [None])[0]
            if dest:
                break
    assert dest
    ok = client.delete(f"/admin/sections/categories/{src['id']}?reassign_to={dest['id']}", headers=H())
    assert ok.status_code == 200, ok.text
    live = client.get(f"/admin/products?q=SKU-DEL-SEC", headers=H()).json()
    hit = next(x for x in live["items"] if x["sku"] == "SKU-DEL-SEC")
    assert hit["subcategory_id"] == dest["id"]
    assert client.get("/sections/qa-del-sec").status_code == 404
