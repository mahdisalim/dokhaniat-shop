"""013: typed spec schema, facets/filters, compare, blog blocks + scheduling, plan seed."""
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "test-secret")

import jwt
import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.blog import clean_blocks, reading_minutes, toc
from app.db import Base, get_db
from app.main import app
from app.seed import _sync_catalog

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


REPORT = {}


@pytest.fixture(scope="module", autouse=True)
def seeded():
    Base.metadata.create_all(bind=engine)
    prev = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = _db
    os.environ["BUILDER_RULES_PATH"] = str(ROOT / "content" / "builder-rules.yaml")
    db = Session()
    _sync_catalog(db, SITE, prune=True)
    db.commit()
    from app import plan_seed
    REPORT.update(plan_seed.run(db))
    db.commit()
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


def _sub_id():
    db = Session()
    try:
        return db.query(models.Subcategory).order_by(models.Subcategory.id).first().id
    finally:
        db.close()


def _mk(sku, ptype, specs, stock=3):
    r = client.post("/admin/products", headers=H(), json={
            "subcategory_id": _sub_id(), "sku": sku, "name_fa": f"محصول {sku}", "description_fa": "",
            "price_toman": 0, "stock": stock, "product_type": ptype, "specs_json": json.dumps(specs, ensure_ascii=False)})
    assert r.status_code in (200, 201), r.text
    return r.json()


def test_seed_schema_and_public_types():
    types = client.get("/product-types").json()
    keys = {t["key"] for t in types}
    assert {"relay-key", "relay-module", "gateway", "thermostat", "grms-device", "indoor-monitor"} <= keys
    sch = client.get("/spec-schema", params={"product_type": "relay-key"}).json()
    fields = {f["key"]: f for f in sch}
    assert "gangs" in fields and fields["gangs"]["kind"] in ("enum", "number")
    assert "model" in fields  # common field included
    assert all(f.get("group_fa") for f in sch)


def test_admin_schema_crud_and_reorder():
    r = client.post("/admin/product-types", headers=H(), json={"key": "test-type", "label_fa": "نوع آزمایشی"})
    assert r.status_code == 200, r.text
    r = client.post("/admin/product-types/test-type/fields", headers=H(), json={
        "key": "finish_x", "label_fa": "پرداخت", "kind": "enum", "options": ["مات", "براق"],
        "group_fa": "ظاهر", "filterable": True, "comparable": True})
    assert r.status_code == 200, r.text
    fid = r.json()["id"]
    r = client.post("/admin/product-types/test-type/fields", headers=H(), json={
        "key": "depth_x", "label_fa": "عمق", "kind": "number", "unit": "mm", "group_fa": "ابعاد"})
    fid2 = r.json()["id"]
    assert client.put("/admin/product-types/test-type/fields-order", headers=H(), json={"ids": [fid2, fid]}).status_code == 200
    sch = client.get("/spec-schema", params={"product_type": "test-type"}).json()
    own = [f["key"] for f in sch if f["key"] in ("finish_x", "depth_x")]
    assert own == ["depth_x", "finish_x"]
    assert client.patch(f"/admin/type-fields/{fid}", headers=H(), json={"key": "finish_x", "label_fa": "رنگ‌بندی", "kind": "enum", "options": ["مات", "براق"], "group_fa": "ظاهر", "filterable": True}).status_code == 200
    _mk("TT-1", "test-type", {"finish_x": "مات", "depth_x": "40"})
    # type in use → cannot delete
    assert client.delete("/admin/product-types/test-type", headers=H()).status_code in (400, 409)


def test_fit_interface_enum_options_follow_builder_values():
    from app.hookah_builder.models import FitInterface, FitInterfaceValue

    created_type = client.post("/admin/product-types", headers=H(), json={
        "key": "fit-vocab-test-type", "label_fa": "نوع آزمایش رابط",
    })
    assert created_type.status_code == 200, created_type.text
    db = Session()
    try:
        interface = FitInterface(key="fit_vocabulary_test", label_fa="رابط آزمون", kind="enum", is_active=True)
        db.add(interface)
        db.flush()
        db.add_all([
            FitInterfaceValue(interface_id=interface.id, code="fit-a", label_fa="فیت A", is_active=True, sort_order=10),
            FitInterfaceValue(interface_id=interface.id, code="fit-b", label_fa="فیت B", is_active=True, sort_order=20),
        ])
        db.commit()
    finally:
        db.close()

    created_field = client.post("/admin/product-types/fit-vocab-test-type/fields", headers=H(), json={
        "key": "fit_vocabulary_test", "label_fa": "اندازهٔ رابط", "kind": "enum",
        "options": ["stale-option"], "group_fa": "اتصال",
    })
    assert created_field.status_code == 200, created_field.text
    expected = [{"value": "fit-a", "label": "فیت A"}, {"value": "fit-b", "label": "فیت B"}]
    assert created_field.json()["options"] == expected
    schema = client.get("/spec-schema", params={"product_type": "fit-vocab-test-type"})
    assert next(row for row in schema.json() if row["key"] == "fit_vocabulary_test")["options"] == expected


def test_typed_coercion_and_spec_rows_hide_empty():
    p = _mk("TT-2", "test-type", {"finish_x": "براق", "depth_x": "۴۵", "رنگ‌بندی": ""})
    specs = json.loads(p["specs_json"])
    assert specs.get("depth_x") in (45, 45.0, "45")
    pub = client.get(f"/products/{p['id']}").json()
    rows = {r["label"]: r for r in pub["spec_rows"]}
    assert rows["عمق"]["unit"] == "mm" and rows["رنگ‌بندی"]["value"] == "براق"
    assert all(r["value"] for r in pub["spec_rows"])
    chk = client.get(f"/admin/products/{p['id']}/spec-check", headers=H()).json()
    assert "model" in chk["empty"]


def test_facets_filters_and_compare():
    f = client.get("/products/facets", params={"product_type": "test-type"}).json()
    fac = {x["key"]: x for x in f["facets"]}
    assert "finish_x" in fac and {v["value"] for v in fac["finish_x"]["options"]} >= {"مات", "براق"}
    items = client.get("/products", params={"spec.finish_x": "مات", "product_type": "test-type"}).json()
    items = items["items"] if isinstance(items, dict) else items
    assert [p["sku"] for p in items] == ["TT-1"]
    allp = client.get("/products", params={"product_type": "test-type"}).json()
    allp = allp["items"] if isinstance(allp, dict) else allp
    ids = [p["id"] for p in allp]
    cmp_ = client.get("/compare", params={"ids": ",".join(str(i) for i in ids)}).json()
    labels = [r["label"] for r in cmp_["rows"]]
    assert "نوع محصول" in labels and "رنگ‌بندی" in labels


def test_product_ids_filter_is_exact_and_fails_closed():
    first = _mk("TT-RECOMMENDED-1", "relay-key", {})
    second = _mk("TT-RECOMMENDED-2", "relay-key", {})
    rows = client.get("/products", params={"product_ids": f"{first['id']},{second['id']}", "product_type": "relay-key"}).json()
    rows = rows["items"] if isinstance(rows, dict) else rows
    assert {row["id"] for row in rows} == {first["id"], second["id"]}

    absent = client.get("/products", params={"product_ids": "not-an-id"}).json()
    absent = absent["items"] if isinstance(absent, dict) else absent
    assert absent == []

    missing = client.get("/products", params={"product_ids": "999999999"}).json()
    missing = missing["items"] if isinstance(missing, dict) else missing
    assert missing == []


def test_blog_sanitizer_reading_time_toc():
    blocks = clean_blocks([
        {"type": "heading", "level": 2, "text": "<b>سلام</b>"},
        {"type": "paragraph", "html": 'متن <script>alert(1)</script><b>پررنگ</b> <a href="javascript:x">بد</a> <a href="/builder">خوب</a>'},
        {"type": "evil", "html": "x"},
        {"type": "list", "items": ["یک", "<i>دو</i>"]},
    ])
    assert [b["type"] for b in blocks] == ["heading", "paragraph", "list"]
    html = blocks[1]["html"]
    assert "script" not in html and "alert" not in html and "javascript" not in html
    assert "<b>پررنگ</b>" in html and 'href="/builder"' in html
    assert blocks[0]["text"] == "سلام"
    assert reading_minutes(blocks) >= 1
    assert toc(blocks)[0]["text"] == "سلام"


def test_seeded_articles_are_drafts_with_blocks():
    lst = client.get("/admin/articles", headers=H(), params={"status": "draft"}).json()
    slugs = {a["slug"] for a in lst}
    assert slugs == {"what-is-bms"}  # one educational draft; no seeded products
    assert client.get("/articles").json() == []  # nothing public
    a = client.get(f"/admin/articles/{lst[0]['id']}", headers=H()).json()
    assert a["blocks"] and any(b["type"] == "cta" for b in a["blocks"])
    assert a["reading_minutes"] >= 1 and a["author_fa"]


def test_article_status_scheduling_and_related():
    base = {"title_fa": "مقاله آزمایشی", "excerpt_fa": "خلاصه", "category_fa": "آزمایش", "tags": ["الف"],
            "blocks": [{"type": "heading", "level": 2, "text": "بخش"}, {"type": "paragraph", "html": "متن"}]}
    r = client.post("/admin/articles", headers=H(), json={**base, "slug": "t-pub", "status": "published"})
    assert r.status_code == 200, r.text
    future = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    past = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
    assert client.post("/admin/articles", headers=H(), json={**base, "slug": "t-sched", "status": "scheduled"}).status_code == 422
    client.post("/admin/articles", headers=H(), json={**base, "slug": "t-sched", "status": "scheduled", "publish_at": future})
    client.post("/admin/articles", headers=H(), json={**base, "slug": "t-due", "status": "scheduled", "publish_at": past})
    pub = {a["slug"] for a in client.get("/articles").json()}
    assert pub == {"t-pub", "t-due"}
    assert client.get("/articles/t-sched").status_code == 404
    d = client.get("/articles/t-pub").json()
    assert d["toc"][0]["text"] == "بخش" and [x["slug"] for x in d["related"]] == ["t-due"]
    cats = client.get("/article-categories").json()
    assert cats == [{"name_fa": "آزمایش", "count": 2}]
    assert [a["slug"] for a in client.get("/articles", params={"category": "آزمایش"}).json()]
    pv = client.post("/admin/articles/preview", headers=H(), json={**base, "slug": "", "status": "draft"})
    assert pv.status_code == 200 and pv.json()["blocks"][0]["text"] == "بخش"


def test_blog_tags_endpoints_and_related():
    base = {"title_fa": "مقاله برچسب", "blocks": [{"type": "paragraph", "html": "درباره مدیریت هوشمند ساختمان و KNX"}],
            "category_fa": "آموزش"}
    a = client.post("/admin/articles", headers=H(), json={**base, "slug": "tg-a", "status": "published",
                                                         "tags": ["KNX", " knx ", "خانه\u200cهوشمند"]}).json()
    assert a["tags"] == ["KNX", "خانه\u200cهوشمند"]
    client.post("/admin/articles", headers=H(), json={**base, "slug": "tg-b", "status": "published", "tags": ["knx"]})
    client.post("/admin/articles", headers=H(), json={**base, "slug": "tg-c", "status": "draft", "tags": ["پیش‌نویس"]})
    tags = {t["slug"]: t for t in client.get("/article-tags").json()}
    assert tags["knx"]["count"] == 2 and "پیش-نویس" not in tags
    lst = client.get("/articles", params={"tag": "خانه-هوشمند"}).json()
    assert [x["slug"] for x in lst] == ["tg-a"]
    assert lst[0]["tag_links"][1] == {"name": "خانه\u200cهوشمند", "slug": "خانه-هوشمند"}
    rel = client.get("/articles/tg-b").json()["related"]
    assert rel and rel[0]["slug"] == "tg-a"
    sug = client.post("/admin/articles/suggest-tags", headers=H(), json={**base, "tags": []}).json()
    assert "knx" in [s["slug"] for s in sug]
    sug2 = client.post("/admin/articles/suggest-tags", headers=H(), json={**base, "tags": ["KNX"]}).json()
    assert "knx" not in [s["slug"] for s in sug2]
    assert any(t["slug"] == "پیش-نویس" for t in client.get("/admin/article-tags", headers=H()).json())


def test_authors_avatar_and_article_byline():
    base = {"title_fa": "راهنمای نویسنده", "excerpt_fa": "خلاصه", "status": "published",
            "blocks": [{"type": "paragraph", "html": "متن"}]}
    # free-text author -> default brand avatar (never a raster from another theme)
    a = client.post("/admin/articles", headers=H(), json={**base, "slug": "au-free", "author_fa": "تیم محتوا"}).json()
    assert a["author"]["name_fa"] == "تیم محتوا" and a["author"]["avatar_url"] == "/images/avatars/default.svg"
    lst = client.get("/admin/authors", headers=H()).json()
    assert "hookah" in lst["presets"] and "default" in lst["presets"]
    au = {"slug": "sara", "display_name_fa": "سارا", "avatar_preset": "hookah"}
    assert client.post("/admin/authors", headers=H(), json={**au, "avatar_preset": "blue"}).status_code == 422
    assert client.post("/admin/authors", headers=H(), json={**au, "avatar_path": "https://evil/x.png"}).status_code == 422
    r = client.post("/admin/authors", headers=H(), json=au)
    assert r.status_code == 200, r.text
    aid = r.json()["id"]
    assert r.json()["avatar_url"] == "/images/avatars/hookah.svg"
    assert client.post("/admin/authors", headers=H(), json=au).status_code == 409
    a = client.post("/admin/articles", headers=H(), json={**base, "slug": "au-linked", "author_id": aid}).json()
    assert a["author_id"] == aid and a["author_fa"] == "سارا" and a["author"]["avatar_url"] == "/images/avatars/hookah.svg"
    # upload wins over preset
    r = client.patch(f"/admin/authors/{aid}", headers=H(), json={**au, "avatar_path": "/media/blog-abc-480.webp"})
    assert r.json()["avatar_url"] == "/media/blog-abc-480.webp"
    pub = client.get("/articles/au-linked").json()
    assert pub["author"]["name_fa"] == "سارا" and pub["author"]["avatar_url"] == "/media/blog-abc-480.webp"
    assert "user_id" not in pub["author"]
    # deactivated profile falls back to the snapshot name + default avatar
    client.patch(f"/admin/authors/{aid}", headers=H(), json={**au, "is_active": False})
    assert client.get("/articles/au-linked").json()["author"]["avatar_url"] == "/images/avatars/default.svg"
    assert client.post("/admin/articles", headers=H(), json={**base, "slug": "au-bad", "author_id": 9999}).status_code == 422
