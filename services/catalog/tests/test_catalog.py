import os
import json
os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "test-secret")

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
import jwt
from app.db import Base, get_db
from app.main import app
from app import models  # noqa

engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base.metadata.create_all(bind=engine)

def override_db():
    db = TestingSession()
    try:
        yield db
    finally:
        db.close()

app.dependency_overrides[get_db] = override_db
client = TestClient(app)

def admin_headers():
    token = jwt.encode({"sub": "1", "role": "admin", "type": "access"}, "test-secret", algorithm="HS256")
    return {"Authorization": f"Bearer {token}"}

def test_health():
    assert client.get("/health").json()["service"] == "catalog"


def test_approved_review_verifies_buyer_and_writes_replayable_mission_event(monkeypatch):
    import httpx
    from app.config import settings
    from app.models import MissionEventOutbox, Product, Review
    db = TestingSession()
    product = Product(sku=f"MISSION-{os.urandom(4).hex()}", name_fa="Review mission product")
    db.add(product); db.flush()
    review = Review(product_id=product.id, user_id=74001, status="pending", rating=5, body_fa="verified")
    db.add(review); db.commit()
    review_id = review.id
    product_id = product.id
    db.close()
    class Response:
        def raise_for_status(self):
            return None
        def json(self):
            return {"verified_buyer": True}
    captured = []
    monkeypatch.setattr(httpx, "get", lambda *a, **k: (captured.append((a, k)) or Response()))
    monkeypatch.setattr(settings, "orders_service_url", "http://orders:8000")
    previous_override = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = override_db
    try:
        response = client.patch(f"/admin/reviews/{review_id}?status=approved", headers=admin_headers())
        assert response.status_code == 200
        assert response.json()["verified_buyer"] is True
        assert captured and captured[0][1]["params"] == {"user_id": 74001, "product_id": product_id}
        db = TestingSession()
        outbox = db.query(MissionEventOutbox).one()
        assert outbox.event_key == f"verified_review:{review_id}"
        assert json.loads(outbox.payload_json) == {"user_id": 74001, "event_type": "verified_review",
            "ref_id": f"review:{review_id}", "product_id": product_id, "verified_buyer": True}
        db.close()
        headers = {"X-Internal-Token": os.environ["INTERNAL_API_TOKEN"]}
        assert client.get("/internal/club/mission-events").status_code == 403
        page = client.get("/internal/club/mission-events", headers=headers)
        assert page.status_code == 200 and page.json()["events"][0]["payload"]["verified_buyer"] is True
        assert client.get("/internal/club/mission-events", headers=headers,
            params={"after_id": page.json()["next"]}).json()["events"] == []
    finally:
        if previous_override is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous_override
        db.close()


def test_approved_unverified_review_does_not_create_mission_event(monkeypatch):
    import httpx
    from app.config import settings
    from app.models import MissionEventOutbox, Product, Review
    db = TestingSession()
    product = Product(sku=f"UNVERIFIED-{os.urandom(4).hex()}", name_fa="Unverified review product")
    db.add(product); db.flush()
    review = Review(product_id=product.id, user_id=74002, status="pending", rating=5)
    db.add(review); db.commit()
    review_id, product_id = review.id, product.id
    db.close()
    class Response:
        def raise_for_status(self): return None
        def json(self): return {"verified_buyer": False}
    monkeypatch.setattr(httpx, "get", lambda *a, **k: Response())
    monkeypatch.setattr(settings, "orders_service_url", "http://orders:8000")
    previous_override = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = override_db
    try:
        response = client.patch(f"/admin/reviews/{review_id}?status=approved", headers=admin_headers())
        assert response.status_code == 200 and response.json()["verified_buyer"] is False
        check_db = TestingSession()
        try:
            assert check_db.query(MissionEventOutbox).filter_by(event_key=f"verified_review:{review_id}").count() == 0
        finally:
            check_db.close()
    finally:
        if previous_override is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous_override
        db.close()

def test_category_product_crud():
    h = admin_headers()
    r = client.post("/admin/categories", json={"slug": "c1", "name_fa": "دسته ۱"}, headers=h)
    assert r.status_code == 200
    cat_id = r.json()["id"]
    r = client.post("/admin/subcategories", json={"category_id": cat_id, "slug": "s1", "name_fa": "زیردسته"}, headers=h)
    assert r.status_code == 200
    sub_id = r.json()["id"]
    r = client.post("/admin/products", json={
        "subcategory_id": sub_id, "sku": "SKU1", "name_fa": "محصول نمونه",
        "price_toman": 1000, "stock": 5
    }, headers=h)
    assert r.status_code == 200
    assert client.get("/products").status_code == 200
    assert len(client.get("/categories").json()) >= 1


def test_inactive_catalog_requires_super_admin_when_active_only_is_false():
    from app.models import Category, Product, Subcategory
    from app.main import list_categories
    from app.security import decode_token, optional_auth
    from app.roles import is_super_admin
    from fastapi.security import HTTPAuthorizationCredentials

    suffix = os.urandom(4).hex()
    db = TestingSession()
    try:
        category = Category(slug=f"inactive-{suffix}", name_fa="دستهٔ غیرفعال", is_active=False)
        db.add(category)
        db.flush()
        subcategory = Subcategory(category_id=category.id, slug=f"inactive-{suffix}",
                                  name_fa="زیر دستهٔ غیرفعال", is_active=False)
        db.add(subcategory)
        db.flush()
        product = Product(subcategory_id=subcategory.id, sku=f"INACTIVE-{suffix}",
                          name_fa="کالای غیرفعال", price_toman=1000, stock=1, is_active=False)
        db.add(product)
        db.commit()
        assert db.query(Category).filter(Category.slug == f"inactive-{suffix}").one().is_active is False
        assert any(item.slug == f"inactive-{suffix}"
                   for item in list_categories(db=db, active_only=False, payload={"role": "super_admin"}))
    finally:
        db.close()

    guest_categories = client.get("/categories", params={"active_only": "false"}).json()
    assert all(item["slug"] != f"inactive-{suffix}" for item in guest_categories)
    super_admin_token = jwt.encode({"sub": "1", "role": "super_admin", "type": "access"},
                                   "test-secret", algorithm="HS256")
    assert is_super_admin(decode_token(super_admin_token)["role"])
    assert optional_auth(HTTPAuthorizationCredentials(scheme="Bearer", credentials=super_admin_token))["role"] == "super_admin"
    super_admin_headers = {"Authorization": f"Bearer {super_admin_token}"}
    admin_categories = client.get("/categories", params={"active_only": "false"},
                                  headers=super_admin_headers).json()
    assert any(item["slug"] == f"inactive-{suffix}" for item in admin_categories), admin_categories

    previous_auth_override = app.dependency_overrides.get(optional_auth)
    app.dependency_overrides[optional_auth] = lambda: {"role": "super_admin"}
    try:
        overridden_categories = client.get("/categories", params={"active_only": "false"}).json()
    finally:
        if previous_auth_override is None:
            app.dependency_overrides.pop(optional_auth, None)
        else:
            app.dependency_overrides[optional_auth] = previous_auth_override
    assert any(item["slug"] == f"inactive-{suffix}" for item in overridden_categories), overridden_categories

    guest_products = client.get("/products", params={"active_only": "false"}).json()
    assert all(item["sku"] != f"INACTIVE-{suffix}" for item in guest_products)
    admin_products = client.get("/products", params={"active_only": "false"}, headers=admin_headers()).json()
    assert any(item["sku"] == f"INACTIVE-{suffix}" for item in admin_products)


def test_admin_products_bulk_and_view():
    h = admin_headers()
    # use product from previous test or create
    r = client.post("/admin/categories", json={"slug": "c-adm", "name_fa": "ادمین"}, headers=h)
    assert r.status_code == 200
    cat_id = r.json()["id"]
    r = client.post("/admin/subcategories", json={"category_id": cat_id, "slug": "s-adm", "name_fa": "زیر"}, headers=h)
    sub_id = r.json()["id"]
    r = client.post("/admin/products", json={
        "subcategory_id": sub_id, "sku": "SKU-ADM2", "name_fa": "محصول ادمین",
        "price_toman": 2000, "stock": 1
    }, headers=h)
    assert r.status_code == 200
    pid = r.json()["id"]
    r = client.get("/admin/products?q=ادمین", headers=h)
    assert r.status_code == 200
    assert r.json()["total"] >= 1
    r = client.post("/admin/products/bulk", json={"ids": [pid], "action": "deactivate"}, headers=h)
    assert r.status_code == 200
    r = client.post(f"/products/{pid}/view")
    assert r.status_code == 200
    r = client.get(f"/products/batch?ids={pid}")
    assert r.status_code == 200
    r = client.get("/admin/audit", headers=h)
    assert r.status_code == 200
    assert r.json()["total"] >= 1
    r = client.get("/admin/alerts/low-stock", headers=h)
    assert r.status_code == 200


PNG_1X1 = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000a49444154789c63000100000500010d0a2db40000000049454e44ae426082"
)


def _make_cat_sub(sku_prefix="F"):
    h = admin_headers()
    slug = sku_prefix.lower()
    cat = client.post("/admin/categories", json={"slug": f"c-{slug}", "name_fa": f"بخش {sku_prefix}"}, headers=h)
    assert cat.status_code == 200, cat.text
    cat_id = cat.json()["id"]
    sub = client.post("/admin/subcategories", json={"category_id": cat_id, "slug": f"s-{slug}", "name_fa": "زیربخش"}, headers=h)
    assert sub.status_code == 200, sub.text
    return h, cat_id, sub.json()["id"]


def test_admin_product_form_images_and_preview(tmp_path, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "media_root", str(tmp_path))
    h, _cat_id, sub_id = _make_cat_sub("IMG")
    r = client.post("/admin/products", json={
        "subcategory_id": sub_id, "sku": "SKU-IMG-1", "name_fa": "محصول تصویری",
        "price_toman": 1500, "stock": 3, "slug": "mahsool-tasviri",
        "meta_title_fa": "عنوان متا", "builder_enabled": True,
        "builder_tier": "pro", "specs_json": '{"ولتاژ": "12V"}',
    }, headers=h)
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    assert r.json()["slug"] == "mahsool-tasviri"
    assert r.json()["sku"] == "SKU-IMG-1"

    dup = client.post("/admin/products", json={
        "subcategory_id": sub_id, "sku": "SKU-IMG-1", "name_fa": "تکراری",
    }, headers=h)
    assert dup.status_code == 400
    assert "کد کالا" in dup.json()["detail"]

    bad = client.post(f"/admin/products/{pid}/images", files={"file": ("note.txt", b"hello", "text/plain")}, headers=h)
    assert bad.status_code == 422

    a = client.post(f"/admin/products/{pid}/images", files={"file": ("a.png", PNG_1X1, "image/png")}, headers=h)
    b = client.post(f"/admin/products/{pid}/images", files={"file": ("b.png", PNG_1X1, "image/png")}, headers=h)
    assert a.status_code == 200, a.text
    assert b.status_code == 200, b.text
    id_a, id_b = a.json()["id"], b.json()["id"]
    assert a.json()["path"].startswith("/media/")
    prev = client.get(f"/admin/products/{pid}/preview", headers=h).json()
    assert prev["product"]["sku"] == "SKU-IMG-1"
    assert prev["product"]["slug"] == "mahsool-tasviri"
    assert prev["product"]["meta_title_fa"] == "عنوان متا"
    assert prev["product"]["builder_enabled"] is True
    assert prev["product"]["builder_tier"] == "pro"
    assert len(prev["images"]) == 2
    first_path = prev["product"]["image_path"]
    assert first_path == prev["images"][0]["path"]

    # reorder: make second image first / primary
    r = client.post(f"/admin/products/{pid}/images/reorder", json={"image_ids": [id_b, id_a]}, headers=h)
    assert r.status_code == 200, r.text
    prev = client.get(f"/admin/products/{pid}/preview", headers=h).json()
    assert prev["images"][0]["id"] == id_b
    assert prev["product"]["image_path"] == prev["images"][0]["path"]

    r = client.post(f"/admin/products/{pid}/images/{id_a}/primary", headers=h)
    assert r.status_code == 200
    prev = client.get(f"/admin/products/{pid}/preview", headers=h).json()
    assert prev["images"][0]["id"] == id_a
    assert prev["product"]["image_path"] == prev["images"][0]["path"]

    # delete primary -> next becomes primary
    primary_path = prev["product"]["image_path"]
    r = client.delete(f"/admin/products/{pid}/images/{id_a}", headers=h)
    assert r.status_code == 200
    prev = client.get(f"/admin/products/{pid}/preview", headers=h).json()
    assert prev["images"][0]["id"] == id_b
    assert prev["product"]["image_path"] == prev["images"][0]["path"]
    assert prev["product"]["image_path"] != primary_path

    # unpublish hides from storefront
    client.patch(f"/admin/products/{pid}/full", json={"is_active": False}, headers=h)
    assert client.get(f"/products/{pid}").status_code == 404
    client.patch(f"/admin/products/{pid}/full", json={"is_active": True}, headers=h)
    assert client.get(f"/products/{pid}").status_code == 200

    r = client.delete(f"/admin/products/{pid}", headers=h)
    assert r.status_code == 200
    assert client.get(f"/admin/products/{pid}/preview", headers=h).status_code == 404
    assert client.get(f"/products/{pid}").status_code == 404


def test_admin_project_uploads_and_draft(tmp_path, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "media_root", str(tmp_path))
    h = admin_headers()
    r = client.post("/admin/projects", json={
        "slug": "draft-proj-1", "title_fa": "پروژه پیش‌نویس", "city_fa": "تهران", "summary_fa": "خلاصه",
    }, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["is_published"] is False
    pid = r.json()["id"]
    assert client.get("/projects/draft-proj-1").status_code == 404

    cov = client.post(f"/admin/projects/{pid}/cover", files={"file": ("c.png", PNG_1X1, "image/png")}, headers=h)
    assert cov.status_code == 200, cov.text
    assert cov.json()["cover_path"].startswith("/media/")

    bad = client.post(
        f"/admin/projects/{pid}/images/upload",
        files={"before": ("a.txt", b"x", "text/plain"), "after": ("b.png", PNG_1X1, "image/png")},
        headers=h,
    )
    assert bad.status_code == 422

    pair = client.post(
        f"/admin/projects/{pid}/images/upload",
        data={"caption_fa": "قبل و بعد"},
        files={"before": ("b1.png", PNG_1X1, "image/png"), "after": ("a1.png", PNG_1X1, "image/png")},
        headers=h,
    )
    assert pair.status_code == 200, pair.text
    img_id = pair.json()["id"]

    pub = client.patch(f"/admin/projects/{pid}", json={
        "slug": "draft-proj-1", "title_fa": "پروژه پیش‌نویس", "is_published": True,
    }, headers=h)
    assert pub.status_code == 200
    live = client.get("/projects/draft-proj-1")
    assert live.status_code == 200
    body = live.json()
    assert body["cover_path"].startswith("/media/")
    assert len(body["images"]) == 1
    assert body["images"][0]["caption_fa"] == "قبل و بعد"

    assert client.delete(f"/admin/projects/{pid}/images/{img_id}", headers=h).status_code == 200
    assert client.delete(f"/admin/projects/{pid}", headers=h).status_code == 200
    assert client.get("/projects/draft-proj-1").status_code == 404


def test_reviews_mine():
    h = admin_headers()
    cat = client.post("/admin/categories", json={"slug": "c-rev-mine", "name_fa": "بخش نظر"}, headers=h)
    assert cat.status_code == 200, cat.text
    sub = client.post("/admin/subcategories", json={"category_id": cat.json()["id"], "slug": "s-rev-mine", "name_fa": "زیربخش"}, headers=h)
    prod = client.post("/admin/products", json={
        "sku": "REV-MINE-1", "name_fa": "محصول نظر من", "price_toman": 1000,
        "stock": 5, "subcategory_id": sub.json()["id"],
    }, headers=h)
    assert prod.status_code == 200, prod.text
    pid = prod.json()["id"]
    user = {"Authorization": f"Bearer {jwt.encode({'sub': '9', 'role': 'customer', 'type': 'access'}, 'test-secret', algorithm='HS256')}"}
    other = {"Authorization": f"Bearer {jwt.encode({'sub': '10', 'role': 'customer', 'type': 'access'}, 'test-secret', algorithm='HS256')}"}
    r = client.post(f"/products/{pid}/reviews", json={"rating": 5, "body_fa": "عالی بود", "user_name": "علی"}, headers=user)
    assert r.status_code == 200, r.text
    mine = client.get("/reviews/mine", headers=user)
    assert mine.status_code == 200, mine.text
    rows = mine.json()
    assert len(rows) == 1
    assert rows[0]["product_id"] == pid
    assert rows[0]["product_name_fa"] == "محصول نظر من"
    assert rows[0]["body_fa"] == "عالی بود"
    assert client.get("/reviews/mine", headers=other).json() == []
    assert client.get("/reviews/mine").status_code == 401


def test_duplicate_and_soft_delete():
    h, _cat_id, sub_id = _make_cat_sub("DUP")
    r = client.post("/admin/products", json={
        "subcategory_id": sub_id, "sku": "SKU-DUP-1", "name_fa": "محصول اصلی",
        "price_toman": 9000, "stock": 4, "slug": "asli-dup", "is_active": True,
    }, headers=h)
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    dup = client.post(f"/admin/products/{pid}/duplicate", headers=h)
    assert dup.status_code == 200, dup.text
    body = dup.json()
    assert body["id"] != pid
    assert body["sku"] != "SKU-DUP-1" and body["sku"].startswith("SKU-DUP-1")
    assert body["is_active"] is False
    assert body["name_fa"].endswith("(کپی)")
    assert client.get(f"/products/{body['id']}").status_code == 404  # draft

    gone = client.post("/admin/products/bulk", json={"ids": [pid], "action": "delete"}, headers=h)
    assert gone.status_code == 200, gone.text
    listed = client.get("/admin/products?q=SKU-DUP-1", headers=h).json()
    assert all(x["sku"] != "SKU-DUP-1" for x in listed["items"])
    assert client.get(f"/products/{pid}").status_code == 404
    trash = client.get("/admin/products?trash=true&q=SKU-DUP-1", headers=h).json()
    assert any(x["id"] == pid for x in trash["items"])
    rest = client.post("/admin/products/bulk", json={"ids": [pid], "action": "restore"}, headers=h)
    assert rest.status_code == 200
    assert client.get(f"/products/{pid}").status_code == 200


def test_images_zip_import_is_validated_p2(tmp_path, monkeypatch):
    import io as _io, zipfile as _zf
    from app.config import settings
    monkeypatch.setattr(settings, "media_root", str(tmp_path))
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
    (tmp_path / "keep.png").write_bytes(b"original")
    buf = _io.BytesIO()
    with _zf.ZipFile(buf, "w") as z:
        z.writestr("keep.png", png)                 # same name as existing media
        z.writestr("evil.html", b"<script>alert(1)</script>")
        z.writestr("fake.png", b"<svg onload=alert(1)>")
        z.writestr("pic.svg", b"<svg/>")
        z.writestr("__MACOSX/x.png", png)
    r = client.post("/admin/import/images-zip", headers=admin_headers(),
                    files={"file": ("imgs.zip", buf.getvalue(), "application/zip")})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["files"] == 1
    reasons = {s["file"] for s in body["skipped"]}
    assert {"evil.html", "fake.png", "pic.svg"} <= reasons
    assert (tmp_path / "keep.png").read_bytes() == b"original"   # never overwritten
    saved = [p.name for p in tmp_path.iterdir()]
    assert not any(n.endswith((".html", ".svg")) for n in saved)
    # not a zip
    bad = client.post("/admin/import/images-zip", headers=admin_headers(),
                      files={"file": ("x.zip", b"nope", "application/zip")})
    assert bad.status_code == 422


def test_cors_same_origin_only_p3():
    ok = client.options("/products", headers={"Origin": "http://shop.local", "Access-Control-Request-Method": "GET"})
    assert ok.headers.get("access-control-allow-origin") == "http://shop.local"
    assert "access-control-allow-credentials" not in ok.headers
    bad = client.get("/products", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in bad.headers
