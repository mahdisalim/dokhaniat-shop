"""Phase 1: internal vendor / offer APIs used by the vendor service, offer-level inventory, vendor page."""
import os
import json
os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "test-secret")

import jwt
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from conftest import INTERNAL_HEADERS as H
from app.db import Base, get_db
from app.main import app
from app import models  # noqa
from app.models import Offer, Product
from app.marketplace import ensure_platform_offers

engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
S = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base.metadata.create_all(bind=engine)


def _db():
    db = S()
    try:
        yield db
    finally:
        db.close()


def tok(role, sub="1"):
    return {"Authorization": "Bearer " + jwt.encode({"sub": sub, "role": role, "type": "access"}, "test-secret", algorithm="HS256")}


def _c():
    app.dependency_overrides[get_db] = _db
    return TestClient(app)


def _product(c, sku="VE-1", price=100000, stock=5):
    db = S(); ensure_platform_offers(db); db.commit(); db.close()
    r = c.post("/admin/products", json={"sku": sku, "name_fa": "کالای " + sku, "price_toman": price, "stock": stock}, headers=tok("super_admin"))
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_internal_vendor_offer_flow_and_buy_box():
    c = _c()
    pid = _product(c)
    assert c.post("/internal/vendors", json={"slug": "shop-a", "name_fa": "الف"}).status_code == 403
    r = c.post("/internal/vendors", json={"slug": "shop-a", "name_fa": "فروشگاه الف", "owner_user_id": 7,
                                          "fulfillment_modes": ["vendor_direct", "in_person_pickup"]}, headers=H)
    assert r.status_code == 200, r.text
    vid = r.json()["id"]
    # upsert is idempotent by slug
    assert c.post("/internal/vendors", json={"slug": "shop-a", "name_fa": "فروشگاه الف ۲", "owner_user_id": 7,
                                             "fulfillment_modes": ["vendor_direct", "in_person_pickup"]}, headers=H).json()["id"] == vid
    bad = c.post(f"/internal/vendors/{vid}/offers", json={"product_id": pid, "price_toman": 90000, "stock": 3,
                                                          "fulfillment_modes": ["platform_shipping"]}, headers=H)
    assert bad.status_code == 422
    r = c.post(f"/internal/vendors/{vid}/offers", json={"product_id": pid, "price_toman": 90000, "stock": 3,
                                                        "fulfillment_modes": ["vendor_direct"], "sale_mode": "retail_only"}, headers=H)
    assert r.status_code == 200, r.text
    oid = r.json()["id"]
    assert r.json()["product"]["id"] == pid and r.json()["sale_mode"] == "retail"
    assert c.post(f"/internal/vendors/{vid}/offers", json={"product_id": pid, "price_toman": 1}, headers=H).status_code == 409
    offers = c.get(f"/products/{pid}/offers").json()
    assert [o["id"] for o in offers][0] == oid  # cheaper in-stock vendor wins the buy box
    assert c.get(f"/internal/products/{pid}", headers=H).json()["offer_id"] == oid
    lst = c.get(f"/internal/offers?ids={oid}", headers=H).json()
    assert lst[0]["price_toman"] == 90000 and lst[0]["available"] == 3 and lst[0]["vendor_status"] == "active"
    page = c.get("/vendors/shop-a/products").json()
    assert page["products"][0]["offer_id"] == oid and page["products"][0]["price_toman"] == 90000
    assert c.get(f"/admin/vendors/{vid}/offers", headers=tok("super_admin")).json()[0]["id"] == oid
    # suspend hides the offer from the buy box
    assert c.patch(f"/internal/vendors/{vid}", json={"status": "suspended"}, headers=H).json()["status"] == "suspended"
    assert oid not in [o["id"] for o in c.get(f"/products/{pid}/offers").json()]
    assert c.get("/vendors/shop-a/products").status_code == 404
    c.patch(f"/internal/vendors/{vid}", json={"status": "active"}, headers=H)
    r = c.patch(f"/internal/vendors/{vid}/offers/{oid}", json={"price_toman": 95000, "is_active": False}, headers=H)
    assert r.json()["price_toman"] == 95000 and r.json()["is_active"] is False


def test_wallet_hidden_vendor_is_removed_from_public_and_checkout_reads():
    c = _c()
    pid = _product(c, sku="VE-WALLET-HIDDEN", stock=4)
    with S() as db:
        platform_offer = db.query(Offer).filter_by(product_id=pid, mirrors_product=True).one()
        platform_offer.is_active = False
        db.commit()
    vendor = c.post("/internal/vendors", json={"slug": "wallet-hidden-shop", "name_fa": "فروشگاه بدهکار",
                                                "owner_user_id": 8401}, headers=H)
    assert vendor.status_code == 200, vendor.text
    vendor_id = vendor.json()["id"]
    offer = c.post(f"/internal/vendors/{vendor_id}/offers", json={"product_id": pid, "price_toman": 1000,
        "stock": 4, "fulfillment_modes": ["vendor_direct"]}, headers=H)
    assert offer.status_code == 200, offer.text
    offer_id = offer.json()["id"]
    assert [row["id"] for row in c.get(f"/products/{pid}/offers").json()] == [offer_id]

    hidden = c.patch(f"/internal/vendors/{vendor_id}", json={"wallet_hidden": True}, headers=H)
    assert hidden.status_code == 200 and hidden.json()["wallet_hidden"] is True
    assert c.get(f"/products/{pid}/offers").json() == []
    assert c.get("/vendors/wallet-hidden-shop/products").status_code == 404
    assert "wallet-hidden-shop" not in {row["slug"] for row in c.get("/vendors").json()}
    assert c.get("/products", params={"q": "VE-WALLET-HIDDEN"}).json() == []

    internal = c.get("/internal/offers", params={"ids": str(offer_id)}, headers=H).json()
    assert internal[0]["vendor_status"] == "suspended" and internal[0]["wallet_hidden"] is True
    assert c.get("/vendor/me", headers=tok("vendor", "8401")).json()["offers"][0]["id"] == offer_id
    assert c.get(f"/admin/vendors/{vendor_id}/offers", headers=tok("super_admin")).json()[0]["id"] == offer_id


def test_club_member_price_survives_program_disable():
    c = _c()
    pid = _product(c, sku="VE-CLUB-MEMBER")
    vid = c.post("/internal/vendors", json={"slug": "club-member-shop", "name_fa": "فروشگاه آزمایشی",
                                             "fulfillment_modes": ["vendor_direct"]}, headers=H).json()["id"]
    offer = c.post(f"/internal/vendors/{vid}/offers", json={"product_id": pid, "price_toman": 100000,
        "stock": 3, "fulfillment_modes": ["vendor_direct"]}, headers=H)
    assert offer.status_code == 200, offer.text
    offer_id = offer.json()["id"]
    db = S()
    db.get(Offer, offer_id).member_price_toman = 80000
    db.commit()
    db.close()

    def sync(enabled):
        response = c.post("/internal/club/vendor-member-prices", headers=H,
                          json={"vendors": [{"vendor_id": vid, "enabled": enabled}]})
        assert response.status_code == 200, response.text

    def public_member_price():
        rows = c.get(f"/products/{pid}/offers").json()
        return next(row["member_price_toman"] for row in rows if row["id"] == offer_id)

    sync(True)
    assert public_member_price() == 80000
    sync(False)
    assert public_member_price() is None
    db = S()
    assert db.get(Offer, offer_id).member_price_toman == 80000
    db.close()
    sync(True)
    assert public_member_price() == 80000


def test_offer_level_inventory_reserve_commit_restock():
    c = _c()
    pid = _product(c, sku="VE-2", stock=10)
    vid = c.post("/internal/vendors", json={"slug": "shop-b", "name_fa": "ب", "fulfillment_modes": ["vendor_direct"]}, headers=H).json()["id"]
    oid = c.post(f"/internal/vendors/{vid}/offers", json={"product_id": pid, "price_toman": 5000, "stock": 2}, headers=H).json()["id"]
    r = c.post("/internal/inventory/reserve", json={"order_id": 501, "items": [{"product_id": pid, "offer_id": oid, "qty": 3}]}, headers=H)
    assert r.status_code == 409
    r = c.post("/internal/inventory/reserve", json={"order_id": 502, "items": [{"product_id": pid, "offer_id": oid, "qty": 2}]}, headers=H)
    assert r.status_code == 200, r.text
    db = S()
    o, p = db.get(Offer, oid), db.get(Product, pid)
    assert (o.stock, o.reserved) == (2, 2) and (p.stock, p.reserved) == (10, 0)  # product stock untouched
    db.close()
    assert c.patch(f"/internal/vendors/{vid}/offers/{oid}", json={"stock": 1}, headers=H).status_code == 409
    assert c.post("/internal/inventory/commit", json={"order_id": 502, "items": []}, headers=H).status_code == 200
    db = S(); o = db.get(Offer, oid); assert (o.stock, o.reserved) == (0, 0); db.close()
    assert c.post("/internal/inventory/restock", json={"order_id": 502, "items": []}, headers=H).status_code == 200
    db = S(); o = db.get(Offer, oid); assert (o.stock, o.reserved) == (2, 0); db.close()
    # platform (mirroring) offer id still reserves on the product
    plat = next(x for x in c.get(f"/internal/products/{pid}/offers", headers=H).json() if x["mirrors_product"])
    assert c.post("/internal/inventory/reserve", json={"order_id": 503, "items": [{"product_id": pid, "offer_id": plat["id"], "qty": 4}]}, headers=H).status_code == 200
    db = S(); p = db.get(Product, pid); assert p.reserved == 4; db.close()
    assert c.post("/internal/inventory/release", json={"order_id": 503, "items": []}, headers=H).status_code == 200


def test_listing_reflects_vendor_offers():
    """A product the platform doesn't stock is still listed in stock at the best seller's price."""
    c = _c()
    pid = _product(c, sku="VE-LIST", price=500000, stock=0)
    card = next(p for p in c.get("/products").json() if p["id"] == pid)
    assert card["stock_status"] == "out" and card["price_toman"] == 500000
    assert pid not in [p["id"] for p in c.get("/products", params={"in_stock": True}).json()]
    vid = c.post("/internal/vendors", json={"slug": "shop-list", "name_fa": "فروشگاه فهرست", "owner_user_id": 8,
                                            "fulfillment_modes": ["vendor_direct"]}, headers=H).json()["id"]
    c.post(f"/internal/vendors/{vid}/offers", json={"product_id": pid, "price_toman": 450000, "stock": 2,
                                                    "fulfillment_modes": ["vendor_direct"]}, headers=H)
    card = next(p for p in c.get("/products").json() if p["id"] == pid)
    assert card["price_toman"] == 450000 and card["stock_status"] == "low" and card["seller_count"] == 2
    assert pid in [p["id"] for p in c.get("/products", params={"in_stock": True}).json()]
    assert c.get(f"/products/{pid}").json()["stock_status"] == "low"
    c.patch(f"/internal/vendors/{vid}", json={"status": "suspended"}, headers=H)
    card = next(p for p in c.get("/products").json() if p["id"] == pid)
    assert card["stock_status"] == "out" and card["price_toman"] == 500000
    c.patch(f"/internal/vendors/{vid}", json={"status": "active"}, headers=H)


def test_vendor_logo_is_public_and_survives_profile_sync(tmp_path, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "media_root", str(tmp_path))
    c = _c()
    vid = c.post("/internal/vendors", json={"slug": "logo-shop", "name_fa": "لوگو", "contact": {"city": "تهران"}}, headers=H).json()["id"]
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    assert c.put(f"/internal/vendors/{vid}/logo", files={"file": ("logo.png", png, "image/png")}).status_code == 403
    r = c.put(f"/internal/vendors/{vid}/logo", files={"file": ("logo.png", png, "image/png")}, headers=H)
    assert r.status_code == 200 and r.json()["logo_url"].startswith("/media/vendor-")
    pub = c.get("/vendors/logo-shop").json()
    assert pub["logo_url"] == r.json()["logo_url"] and pub["city"] == "تهران"
    # profile sync (approve / edit) keeps the logo; the platform vendor cannot get one
    c.post("/internal/vendors", json={"slug": "logo-shop", "name_fa": "لوگو ۲", "contact": {"city": "قم", "logo_url": "/evil"}}, headers=H)
    pub = c.get("/vendors/logo-shop").json()
    assert pub["logo_url"] == r.json()["logo_url"] and pub["city"] == "قم"
    assert c.put("/internal/vendors/1/logo", files={"file": ("logo.png", png, "image/png")}, headers=H).status_code == 404
    assert c.delete(f"/internal/vendors/{vid}/logo", headers=H).json()["logo_url"] is None
    assert c.get("/vendors/logo-shop").json()["logo_url"] is None


def test_phase2b_delivery_modes_terms_and_quote(monkeypatch):
    from app import pickup_content
    monkeypatch.setattr(pickup_content, "pickup_available", lambda: False)
    c = _c()
    pid = _product(c, sku="DLV-1")
    # legacy names are mapped; platform_warehouse is the platform's own; fulfilment needs the platform's OK
    r = c.post("/internal/vendors", json={"slug": "dlv-a", "name_fa": "فروشگاه حضوری الف", "fulfillment_modes": ["vendor_shipping", "in_person_pickup"]}, headers=H)
    assert r.status_code == 200 and r.json()["fulfillment_modes"] == ["vendor_direct", "in_person_pickup"]
    vid = r.json()["id"]
    put = lambda body: c.put(f"/internal/vendors/{vid}/delivery", json=body, headers=H)
    assert put({"fulfillment_modes": ["platform_warehouse"]}).json()["detail"]["code"] == "platform_warehouse_only"
    assert put({"fulfillment_modes": ["platform_fulfilment"]}).json()["detail"]["code"] == "platform_fulfilment_not_allowed"
    assert c.patch(f"/admin/vendors/{vid}", json={"platform_fulfilment_allowed": True}, headers=tok("super_admin")).json()["platform_fulfilment_allowed"] is True
    assert put({"delivery": {"in_person_pickup": {"map_url": "http://x"}}}).json()["detail"]["code"] == "bad_map_url"
    assert put({"delivery": {"vendor_direct": {"eta_days_min": 3, "eta_days_max": 1}}}).json()["detail"]["code"] == "bad_eta"
    r = put({"fulfillment_modes": ["vendor_direct", "in_person_pickup", "platform_fulfilment"],
             "delivery": {"vendor_direct": {"description_fa": "پیک شهری", "terms_fa": "تحویل حضوری نداریم", "rate_toman": 40000,
                                            "free_over_toman": 1000000, "eta_days_min": 1, "eta_days_max": 2, "coverage_cities": ["تهران", "كرج"]},
                          "in_person_pickup": {"address": "تهران، خیابان آزمایشی", "hours_fa": "شنبه تا پنجشنبه ۱۰–۱۸"}}})
    assert r.status_code == 200, r.text
    pub = c.get("/vendors/dlv-a").json()  # vendor is active by default on upsert
    assert pub["name_fa"] == "فروشگاه حضوری الف" and pub["slug"] == "dlv-a"
    assert pub["delivery"]["vendor_direct"]["terms_fa"] == "تحویل حضوری نداریم" and "coverage_cities" not in pub["delivery"]["vendor_direct"]
    assert pub["delivery"]["platform_fulfilment"]["label_fa"]
    assert "in_person_pickup" not in pub["fulfillment_modes"] and "in_person_pickup" not in pub["delivery"]
    assert "in_person_pickup" not in c.get("/vendors/dlv-a/products").json()["vendor"]["fulfillment_modes"]
    monkeypatch.setattr(pickup_content, "pickup_available", lambda: True)
    restored = c.get("/vendors/dlv-a").json()
    assert "in_person_pickup" in restored["fulfillment_modes"] and restored["delivery"]["in_person_pickup"]["hours_fa"]
    q = c.post("/internal/shipping/quote", json={"city": "کرج", "groups": [{"vendor_id": vid, "subtotal_toman": 500000}]}, headers=H).json()
    opts = {o["mode"]: o for o in q["groups"][0]["options"]}
    assert opts["vendor_direct"]["available"] and opts["vendor_direct"]["fee_toman"] == 40000
    assert opts["in_person_pickup"]["pickup"]["hours_fa"] and opts["in_person_pickup"]["fee_toman"] == 0
    assert opts["platform_fulfilment"]["platform"] is True and opts["platform_fulfilment"]["fee_toman"] is None
    q = c.post("/internal/shipping/quote", json={"city": "شیراز", "groups": [{"vendor_id": vid, "subtotal_toman": 2000000, "modes": ["vendor_direct"]}]}, headers=H).json()
    assert q["groups"][0]["options"][0]["available"] is False
    q = c.post("/internal/shipping/quote", json={"city": "تهران", "groups": [{"vendor_id": vid, "subtotal_toman": 2000000, "modes": ["vendor_direct"]}]}, headers=H).json()
    assert q["groups"][0]["options"][0]["fee_toman"] == 0  # free over threshold
    # offer may use fulfilment; withdrawing the permission strips it from vendor + offers
    o = c.post(f"/internal/vendors/{vid}/offers", json={"product_id": pid, "price_toman": 1000, "stock": 2, "fulfillment_modes": ["platform_fulfilment"]}, headers=H)
    assert o.status_code == 200 and o.json()["fulfillment_modes"] == ["platform_fulfilment"]
    c.patch(f"/admin/vendors/{vid}", json={"platform_fulfilment_allowed": False}, headers=tok("super_admin"))
    v = c.get(f"/internal/vendors/{vid}", headers=H).json()
    assert "platform_fulfilment" not in v["fulfillment_modes"]
    offers = c.get(f"/internal/vendors/{vid}/offers", headers=H).json()
    assert offers[0]["fulfillment_modes_own"] == [] and "platform_fulfilment" not in offers[0]["fulfillment_modes"]


def test_phase2b1_shipping_methods_flat_weight_coverage():
    c = _c()
    p1, p2 = _product(c, sku="SM-1"), _product(c, sku="SM-2")
    # product weight via admin; p2 has none
    assert c.patch(f"/admin/products/{p1}", json={"weight_grams": 400}, headers=tok("super_admin")).json()["weight_grams"] == 400
    vid = c.post("/internal/vendors", json={"slug": "sm-a", "name_fa": "روش‌ها", "fulfillment_modes": ["vendor_direct"],
                                            "contact": {"city": "تهران"}}, headers=H).json()["id"]
    methods = [
        {"id": "peyk", "name_fa": "پیک", "pricing": "flat", "flat_toman": 60000, "eta_days_min": 0, "eta_days_max": 1, "coverage": "vendor_city"},
        {"id": "post", "name_fa": "پست پیشتاز", "pricing": "weight", "free_over_toman": 3000000, "eta_days_min": 2, "eta_days_max": 5,
         "coverage": "nationwide", "bands": [{"max_grams": 1000, "fee_toman": 45000}, {"max_grams": 3000, "fee_toman": 70000}, {"max_grams": None, "fee_toman": 120000}]},
        {"id": "bad", "name_fa": "ناقص", "pricing": "weight", "bands": [{"max_grams": 1000, "fee_toman": 1}]},  # not open-ended -> dropped
    ]
    r = c.put(f"/internal/vendors/{vid}/delivery", json={"delivery": {"vendor_direct": {"methods": methods, "origin_city": "تهران"}}}, headers=H)
    assert r.status_code == 200, r.text
    pub = c.get("/vendors/sm-a").json()["delivery"]["vendor_direct"]
    assert [m["id"] for m in pub["methods"]] == ["peyk", "post"]
    o1 = c.post(f"/internal/vendors/{vid}/offers", json={"product_id": p1, "price_toman": 500000, "stock": 9}, headers=H).json()
    o2 = c.post(f"/internal/vendors/{vid}/offers", json={"product_id": p2, "price_toman": 200000, "stock": 9}, headers=H).json()
    assert o1["product_weight_grams"] == 400 and o2["weight_grams"] is None

    def quote(city, items, subtotal=1000000):
        q = c.post("/internal/shipping/quote", json={"city": city, "groups": [{"vendor_id": vid, "subtotal_toman": subtotal,
                                                                                 "modes": ["vendor_direct"], "items": items}]}, headers=H).json()
        return q["groups"][0], {o["method_id"]: o for o in q["groups"][0]["options"]}

    g, o = quote("تهران", [{"product_id": p1, "offer_id": o1["id"], "qty": 2}])  # 800 g
    assert g["weight_grams"] == 800 and o["peyk"]["fee_toman"] == 60000 and o["post"]["fee_toman"] == 45000
    assert o["post"]["key"] == "vendor_direct:post" and o["peyk"]["label_fa"] == "پیک"
    g, o = quote("شیراز", [{"product_id": p1, "offer_id": o1["id"], "qty": 5}])  # 2000 g, outside the vendor city
    assert o["peyk"]["available"] is False and "تهران" in o["peyk"]["reason_fa"] and o["post"]["fee_toman"] == 70000
    g, o = quote("شیراز", [{"product_id": p1, "offer_id": o1["id"], "qty": 10}])  # 4000 g -> open band
    assert o["post"]["fee_toman"] == 120000
    g, o = quote("شیراز", [{"product_id": p1, "offer_id": o1["id"], "qty": 10}], subtotal=3000000)
    assert o["post"]["fee_toman"] == 0  # free over
    # a basket item without weight hides weight methods; flat ones still work
    g, o = quote("تهران", [{"product_id": p1, "offer_id": o1["id"], "qty": 1}, {"product_id": p2, "offer_id": o2["id"], "qty": 1}])
    assert g["weight_grams"] is None and o["post"]["available"] is False and "وزن" in o["post"]["reason_fa"] and o["peyk"]["available"]
    # the seller's own package weight fills the gap
    assert c.patch(f"/internal/vendors/{vid}/offers/{o2['id']}", json={"weight_grams": 1500}, headers=H).json()["weight_grams"] == 1500
    g, o = quote("تهران", [{"product_id": p1, "offer_id": o1["id"], "qty": 1}, {"product_id": p2, "offer_id": o2["id"], "qty": 1}])
    assert g["weight_grams"] == 1900 and o["post"]["fee_toman"] == 70000


def test_phase2b1_legacy_rate_reads_as_one_default_method():
    c = _c()
    vid = c.post("/internal/vendors", json={"slug": "sm-legacy", "name_fa": "قدیمی", "fulfillment_modes": ["vendor_direct"]}, headers=H).json()["id"]
    r = c.put(f"/internal/vendors/{vid}/delivery", json={"delivery": {"vendor_direct": {"rate_toman": 35000, "free_over_toman": 900000,
                                                                                        "eta_days_min": 1, "eta_days_max": 3}}}, headers=H)
    assert r.status_code == 200
    m = c.get("/vendors/sm-legacy").json()["delivery"]["vendor_direct"]["methods"]
    assert len(m) == 1 and m[0]["id"] == "default" and m[0]["flat_toman"] == 35000 and m[0]["free_over_toman"] == 900000
    q = c.post("/internal/shipping/quote", json={"city": "", "groups": [{"vendor_id": vid, "subtotal_toman": 100}]}, headers=H).json()
    assert q["groups"][0]["options"][0]["fee_toman"] == 35000 and q["groups"][0]["options"][0]["key"] == "vendor_direct:default"


def test_wholesale_channel_visibility_tiers_and_suspension(monkeypatch):
    monkeypatch.setenv("FEATURE_WHOLESALE", "true")
    c = _c()
    pid = _product(c, "VE-WHOLESALE-PACK")
    with S() as db:
        db.query(Offer).filter_by(product_id=pid, mirrors_product=True).one().is_active = False
        db.commit()
    vid = c.post("/internal/vendors", json={"slug": "wholesale-qa", "name_fa": "عمده"}, headers=H).json()["id"]
    path = f"/internal/vendors/{vid}/offers"
    body = {"product_id": pid, "sale_mode": "wholesale", "stock": 240, "pack_unit": "carton",
            "units_per_pack": 10, "min_order_qty": 5, "tiers": [{"min_qty": 5, "price_toman": 1200},
                                                               {"min_qty": 10, "price_toman": 1100}]}
    invalid = c.post(path, json={**body, "min_order_qty": 4}, headers=H)
    assert invalid.status_code == 422 and invalid.json()["detail"]["code"] == "bad_tiers"
    created = c.post(path, json=body, headers=H)
    assert created.status_code == 200, created.text
    offer = created.json()
    assert offer["price_toman"] == 120 and offer["tiers"] == body["tiers"]
    assert c.get("/search", params={"q": "VE-WHOLESALE-PACK"}).json() == []
    assert c.get("/products", params={"q": "VE-WHOLESALE-PACK"}).json() == []
    detail = c.get(f"/products/{pid}")
    assert detail.status_code == 200 and detail.json()["price_toman"] is None
    assert detail.json()["has_wholesale"]
    assert c.get(f"/products/{pid}/offers").json() == []
    assert c.get("/vendors/wholesale-qa/products").json()["products"] == []
    assert c.get(f"/products/{pid}/offers?channel=wholesale").json()[0]["price_toman"] is None
    assert c.get("/products?mode=wholesale&q=VE-WHOLESALE-PACK").json()[0]["price_toman"] is None
    assert c.get("/products?mode=wholesale&q=VE-WHOLESALE-PACK&min_price=1").json() == []
    settings = f"/internal/vendors/{vid}/wholesale"
    assert c.put(settings, json={"sales_mode": "wholesale_only", "wholesale_price_visibility": "everyone",
                                "actor_user_id": 1}, headers=H).status_code == 200
    assert c.get("/products?mode=wholesale&q=VE-WHOLESALE-PACK&min_price=1").json()[0]["price_toman"] == 1200
    assert c.get("/vendors/wholesale-qa/products?channel=wholesale").json()["products"][0]["price_toman"] == 1200
    suspension = c.patch(f"/admin/vendors/{vid}/wholesale-suspension",
                         json={"suspended": True, "reason": "آزمون"}, headers=tok("super_admin"))
    assert suspension.status_code == 200 and suspension.json()["wholesale_suspended"]
    with S() as db:
        product = db.get(Product, pid)
        assert not product.has_retail_offer and not product.has_wholesale_offer
    assert c.get(f"/products/{pid}/offers?channel=wholesale").json() == []


def test_channel_lists_keep_both_offers_and_sellers_separate(monkeypatch):
    monkeypatch.setenv("FEATURE_WHOLESALE", "true")
    c = _c()
    retail, both, wholesale = (_product(c, sku) for sku in ("CHANNEL-RETAIL", "CHANNEL-BOTH", "CHANNEL-WHOLESALE"))
    with S() as db:
        for product_id in (retail, both, wholesale):
            db.query(Offer).filter_by(product_id=product_id, mirrors_product=True).one().is_active = False
        db.commit()
    vendors = [c.post("/internal/vendors", json={"slug": slug, "name_fa": "فروشنده آزمون"}, headers=H).json()["id"]
               for slug in ("channel-vendor-a", "channel-vendor-b")]
    for vendor_id in vendors:
        response = c.put(f"/internal/vendors/{vendor_id}/wholesale", json={"sales_mode": "both", "wholesale_price_visibility": "everyone", "actor_user_id": 1}, headers=H)
        assert response.status_code == 200
    def create(vendor_id, product_id, mode, price):
        data = {"product_id": product_id, "sale_mode": mode, "price_toman": price, "stock": 20}
        if mode in ("both", "wholesale"):
            data.update(units_per_pack=1, min_order_qty=2, tiers=[{"min_qty": 2, "price_toman": price}])
        response = c.post(f"/internal/vendors/{vendor_id}/offers", json=data, headers=H)
        assert response.status_code == 200, response.text
    create(vendors[0], retail, "retail", 100)
    create(vendors[0], both, "both", 200)
    create(vendors[1], both, "both", 250)
    create(vendors[1], wholesale, "wholesale", 300)
    def listing(mode):
        return c.get("/products", params={"q": "CHANNEL-", "mode": mode}).json()
    assert {p["id"] for p in listing("retail")} == {retail, both}
    assert {p["id"] for p in listing("wholesale")} == {both, wholesale}
    assert len(c.get(f"/products/{both}/offers", params={"channel": "retail"}).json()) == 2
    assert len(c.get(f"/products/{both}/offers", params={"channel": "wholesale"}).json()) == 2
    monkeypatch.setenv("FEATURE_WHOLESALE", "false")
    assert {p["id"] for p in listing("retail")} == {retail, both}
    assert c.get(f"/products/{both}/offers", params={"channel": "wholesale"}).json() == []


def test_wholesale_tier_edits_and_retail_mode_conversion(monkeypatch):
    monkeypatch.setenv("FEATURE_WHOLESALE", "true")
    c = _c()
    p1 = _product(c, "VE-CONVERT-1")
    p2 = _product(c, "VE-CONVERT-2")
    vid = c.post("/internal/vendors", json={"slug": "convert-qa", "name_fa": "تغییر نوع فروش"}, headers=H).json()["id"]
    path = f"/internal/vendors/{vid}/offers"
    local = c.post(path, json={"product_id": p1, "price_toman": 100, "stock": 10}, headers=H).json()
    body = {"product_id": p2, "sale_mode": "both", "price_toman": 100, "stock": 240,
            "units_per_pack": 10, "min_order_qty": 5, "tiers": [{"min_qty": 5, "price_toman": 1200}]}
    created = c.post(path, json=body, headers=H)
    assert created.status_code == 200 and created.json().get("warning_fa")
    both = created.json()
    edit = f"{path}/{both['id']}"
    for tiers in (
        [{"min_qty": n, "price_toman": 100} for n in range(5, 11)],
        [{"min_qty": 5, "price_toman": 1200}, {"min_qty": 5, "price_toman": 1100}],
        [{"min_qty": 5, "price_toman": 1200}, {"min_qty": 6, "price_toman": 1300}],
    ):
        r = c.patch(edit, json={"tiers": tiers}, headers=H)
        assert r.status_code == 422 and r.json()["detail"]["code"] == "bad_tiers"
    r = c.patch(edit, json={"tiers": [{"min_qty": 5, "price_toman": 900}, {"min_qty": 10, "price_toman": 800}]}, headers=H)
    assert r.status_code == 200 and "warning_fa" not in r.json()
    with S() as db:
        from app.wholesale import tier_price
        o = db.get(Offer, both["id"])
        assert [tier_price(o, qty) for qty in (4, 5, 9, 10)] == [None, 900, 900, 800]
    settings = f"/internal/vendors/{vid}/wholesale"
    assert c.get(settings, headers=H).json()["affected_retail_count"] == 2
    mode = {"sales_mode": "wholesale_only", "actor_user_id": 7}
    assert c.put(settings, json=mode, headers=H).status_code == 409
    assert c.put(settings, json={**mode, "confirm_mode_change": True}, headers=H).status_code == 200
    with S() as db:
        assert db.get(Offer, local["id"]).is_active is False
        assert db.get(Offer, both["id"]).sale_mode == "wholesale"
        assert db.get(Offer, both["id"]).price_toman == 90
        assert db.query(models.AuditLog).filter_by(action="wholesale_mode_changed", actor_user_id=7).count() == 2
    assert c.put(settings, json={**mode, "sales_mode": "both"}, headers=H).status_code == 200
    with S() as db:
        assert db.get(Offer, both["id"]).sale_mode == "wholesale"

    assert c.patch(edit, json={"sale_mode": "both"}, headers=H).json()["detail"]["code"] == "retail_price_required"
    converted = c.patch(edit, json={"sale_mode": "both", "price_toman": 120}, headers=H)
    assert converted.status_code == 200 and converted.json()["price_toman"] == 120


def test_hidden_wholesale_prices_do_not_affect_public_offer_order(monkeypatch):
    monkeypatch.setenv("FEATURE_WHOLESALE", "true")
    c = _c()
    product_id = _product(c, "VE-PRIVATE-TIER-ORDER")
    offer_ids = []
    for slug, price in (("private-first", 2000), ("private-second", 1000)):
        vendor = c.post("/internal/vendors", json={"slug": slug, "name_fa": slug}, headers=H).json()
        created = c.post(f"/internal/vendors/{vendor['id']}/offers", headers=H, json={
            "product_id": product_id, "sale_mode": "wholesale", "stock": 10,
            "tiers": [{"min_qty": 1, "price_toman": price}],
        })
        assert created.status_code == 200
        offer_ids.append(created.json()["id"])

    public_offers = c.get(f"/products/{product_id}/offers?channel=wholesale").json()
    assert [offer["id"] for offer in public_offers] == offer_ids
    assert all(offer["price_toman"] is None for offer in public_offers)


def test_wholesale_shipping_weights_and_all_four_modes(monkeypatch):
    from app.marketplace import QuoteItem, package_weight
    from app.delivery import quote_options
    from app.models import Vendor
    monkeypatch.setenv("FEATURE_WHOLESALE","true")
    c=_c()
    pid=_product(c,"PACK-DELIVERY")
    with S() as db:
        offer=db.query(Offer).filter_by(product_id=pid,mirrors_product=True).one()
        vendor=db.get(Vendor,offer.vendor_id)
        vendor.delivery_json=json.dumps({"vendor_direct":{"origin_city":"تهران","methods":[
            {"id":"courier","name_fa":"پیک","pricing":"flat","flat_toman":10000,"coverage":"vendor_city","eta_days_min":0,"eta_days_max":1},
            {"id":"post","name_fa":"پست","pricing":"weight","bands":[{"max_grams":2000,"fee_toman":30000},{"max_grams":None,"fee_toman":45000}],"coverage":"nationwide","eta_days_min":2,"eta_days_max":5}]},
            "in_person_pickup":{"address":"انبار","handling_days":1}})
        product=db.get(Product,pid)
        product.weight_grams=80
        offer.units_per_pack=10
        items=[QuoteItem(product_id=pid,offer_id=offer.id,qty=2,channel="wholesale")]
        for pack,unit,weight,fee in [(1100,80,2200,45000),(None,80,1600,30000),(None,None,None,None)]:
            offer.pack_weight_grams=pack;product.weight_grams=unit; db.flush()
            assert package_weight(db,items)==weight
            opts=quote_options(vendor,"vendor_direct",100000,"شیراز",weight)
            courier,post=opts
            assert not courier["available"]
            assert post["available"] is (weight is not None)
            if weight is None:
                assert "وزن" in post["reason_fa"]
            else:
                assert post["fee_toman"]==fee and (post["eta_days_min"],post["eta_days_max"])==(2,5)
            assert quote_options(vendor,"vendor_direct",100000,"تهران",weight)[0]["available"]
            for mode in ("platform_fulfilment","platform_warehouse","in_person_pickup"):
                option=quote_options(vendor,mode,100000,"تهران",weight)[0]
                assert option["mode"]==mode and option["available"]


def test_membership_evidence_is_private_and_date_bounded():
    from datetime import datetime, timezone, timedelta
    from app.rating_membership import active_members
    c=_c()
    vid=c.post("/internal/vendors",json={"slug":"member-qa","name_fa":"فروشنده"},headers=H).json()["id"]
    now=datetime.now(timezone.utc)
    evidence={"user_id":912,"valid_from":(now-timedelta(days=1)).isoformat(),
              "valid_until":(now+timedelta(days=1)).isoformat(),"evidence":"سند آزمایشی"}
    path=f"/admin/vendors/{vid}/rating-memberships"
    assert c.post(path,json=evidence,headers=tok("customer")).status_code==403
    assert c.post(path,json=evidence,headers=tok("super_admin")).status_code==200
    assert c.get(f"/internal/vendors/{vid}",headers=H).json()["rating_memberships"][0]["user_id"]==912
    assert "rating_memberships" not in c.get("/vendors/member-qa").json()
    with S() as db:
        assert active_members(db,[vid],now)=={vid:[912]}
        assert active_members(db,[vid],now-timedelta(days=2))=={}
