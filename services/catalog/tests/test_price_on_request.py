from test_catalog import client, admin_headers, TestingSession
from app.models import Product


def _make_product(sku, **kw):
    h = admin_headers()
    # reuse/create a category
    r = client.post("/admin/categories", json={"slug": "call-cat", "name_fa": "دسته تماس"}, headers=h)
    if r.status_code == 200:
        cat_id = r.json()["id"]
    else:
        # already exists
        cats = client.get("/categories").json()
        cat_id = next(c["id"] for c in cats if c["slug"] == "call-cat")
    r = client.post("/admin/subcategories", json={"category_id": cat_id, "slug": "call-sub", "name_fa": "زیر تماس"}, headers=h)
    if r.status_code == 200:
        sub_id = r.json()["id"]
    else:
        cat = next(c for c in client.get("/categories").json() if c["id"] == cat_id)
        sub_id = next(s["id"] for s in cat["subcategories"] if s["slug"] == "call-sub")
    body = {"subcategory_id": sub_id, "sku": sku, "name_fa": kw.pop("name_fa", "کالای تماس"), "price_toman": 0, "stock": 8, "price_on_request": True}
    body.update(kw)
    r = client.post("/admin/products", json=body, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def test_public_product_exposes_price_on_request_flag():
    created = _make_product("CALL-FLAG-1")
    pid = created["id"]
    r = client.get(f"/products/{pid}")
    assert r.status_code == 200
    body = r.json()
    assert body["price_on_request"] is True
    assert body.get("stock_status") in {"in_stock", "low"}


def test_admin_can_save_without_price_when_flag_on():
    h = admin_headers()
    created = _make_product("CALL-NOPRICE", price_toman=0, price_on_request=True)
    pid = created["id"]
    r = client.patch(f"/admin/products/{pid}", json={"price_on_request": True, "price_toman": 0, "name_fa": "بدون قیمت"}, headers=h)
    if r.status_code == 404:
        r = client.patch(f"/admin/products/{pid}/price-stock", json={"price_on_request": True}, headers=h)
    assert r.status_code == 200, r.text
    pub = client.get(f"/products/{pid}")
    assert pub.status_code == 200, pub.text
    assert pub.json()["price_on_request"] is True
    assert pub.json()["name_fa"] in {"بدون قیمت", "کالای تماس"}


def test_csv_import_accepts_empty_price_when_flag_on(tmp_path):
    h = admin_headers()
    csv = (
        "sku,name_fa,price_toman,stock,price_on_request,category_slug,subcategory_slug\n"
        "CALL-CSV-1,کالای وارداتی,,5,بله,call-cat,call-sub\n"
    )
    files = {"file": ("p.csv", csv.encode("utf-8"), "text/csv")}
    r = client.post("/admin/import/preview", files=files, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["error_count"] == 0
    r = client.post("/admin/import/csv", files=files, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["created"] + r.json()["updated"] >= 1
    pub = [x for x in client.get("/products").json() if x["sku"] == "CALL-CSV-1"]
    assert pub and pub[0]["price_on_request"] is True
