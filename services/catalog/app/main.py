from app.branding import BRAND_FA, BRAND_TAGLINE_FA
import os as _os
from app.cors import cors_kwargs
from app.internal_auth import install as install_internal_guard
from app.api_docs import docs_kwargs
import json
from pathlib import Path
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session, joinedload
from app.db import get_db
from app.inventory import get_backend
from app.inventory.local import REASON_IMPORT, REASON_MANUAL
from app.models import (Category, Subcategory, Product, SiteContent, Review, CategorySpecAttr, MissionEventOutbox)
from app.site_content import normalize_site_payload
from app.schemas import (
    CategoryOut, CategoryIn, SubcategoryOut, SubcategoryIn,
    ProductOut, ProductIn, ProductPatch, SitePayloadIn,
    ReviewIn, ReviewOut, StockNotifyIn, SpecAttrIn, SpecAttrOut, MegaCatOut,
)
from app.public_stock import (
    get_public_low_stock_threshold,
    set_public_low_stock_threshold,
    to_public_products,
)
from app.security import require_admin, optional_auth, get_auth_payload
from app.roles import is_super_admin
from app.config import settings
from app.product_query import live_product, not_deleted
from app.product_write import clean_product_payload, assert_product_unique, apply_typed_specs
from app.builder.api import router as builder_router
from app.hookah_builder.api import router as hookah_builder_router
from app.hookah_builder.sets_api import router as hookah_sets_router
from app.hookah_builder.engine_api import router as hookah_engine_router
from app.taste.api import router as taste_router
from app.taste.engine_api import admin_router as taste_engine_admin_router, public_router as taste_engine_public_router
from app.taste.events_api import admin_router as taste_events_admin_router, public_router as taste_events_public_router
from app.admin.api import router as admin_ext_router
from app.sections import router as sections_router, product_ids_in_subs, sub_ids_of_category
import logging

app = FastAPI(title=f"{_os.environ.get('BRAND_NAME', 'Marketplace')} Catalog Service", version="0.1.0", **docs_kwargs())
from app.creator_content import router as creator_content_router
app.include_router(creator_content_router)
install_internal_guard(app)
app.add_middleware(CORSMiddleware, **cors_kwargs())
from app.plan import router as plan_router, enrich_public_product, apply_spec_filters, spec_filters_from_query
app.include_router(plan_router)
app.include_router(builder_router)
app.include_router(hookah_builder_router)
app.include_router(hookah_sets_router)
app.include_router(hookah_engine_router)
app.include_router(taste_router)
app.include_router(taste_engine_admin_router)
app.include_router(taste_engine_public_router)
app.include_router(taste_events_admin_router)
app.include_router(taste_events_public_router)
app.include_router(admin_ext_router)
app.include_router(sections_router)
from app.stock_alerts import router as stock_alerts_router, install as install_stock_alerts
app.include_router(stock_alerts_router)
from app.marketplace import router as marketplace_router, default_offer
from app.wholesale import Channel, enabled as wholesale_enabled, public_price, visible_product
from app.authors import router as authors_router  # noqa: E402
app.include_router(marketplace_router)
from app.commission import router as commission_router  # noqa: E402  Phase 3a
app.include_router(commission_router)
app.include_router(authors_router)
install_stock_alerts()

@app.get("/health")
def health():
    return {"status": "ok", "service": "catalog"}

@app.get("/categories", response_model=list[CategoryOut])
def list_categories(db: Session = Depends(get_db), active_only: bool = True,
                    payload: dict | None = Depends(optional_auth)):
    # Inactive catalog content is an administrative view; guests and other roles
    # retain the public active-only behavior even if they pass active_only=false.
    active_only = active_only or not bool(payload and is_super_admin(payload.get("role")))
    q = db.query(Category).options(joinedload(Category.subcategories)).order_by(Category.sort_order)
    cats = q.all()
    if active_only:
        result = []
        for c in cats:
            if not c.is_active:
                continue
            c.subcategories = [s for s in c.subcategories if s.is_active]
            result.append(c)
        return result
    return cats

@app.post("/admin/categories", response_model=CategoryOut)
def create_category(body: CategoryIn, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    if db.query(Category).filter(Category.slug == body.slug).first():
        raise HTTPException(400, "Slug exists")
    cat = Category(**body.model_dump())
    db.add(cat)
    db.commit()
    db.refresh(cat)
    return cat

@app.patch("/admin/categories/{cat_id}", response_model=CategoryOut)
def update_category(cat_id: int, body: CategoryIn, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    cat = db.query(Category).filter(Category.id == cat_id).first()
    if not cat:
        raise HTTPException(404)
    for k, v in body.model_dump().items():
        setattr(cat, k, v)
    db.commit()
    db.refresh(cat)
    return cat

@app.post("/admin/subcategories", response_model=SubcategoryOut)
def create_subcategory(body: SubcategoryIn, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    sub = Subcategory(**body.model_dump())
    db.add(sub)
    db.commit()
    db.refresh(sub)
    return sub

@app.patch("/admin/subcategories/{sub_id}", response_model=SubcategoryOut)
def update_subcategory(sub_id: int, body: SubcategoryIn, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    sub = db.query(Subcategory).filter(Subcategory.id == sub_id).first()
    if not sub:
        raise HTTPException(404)
    for k, v in body.model_dump().items():
        setattr(sub, k, v)
    db.commit()
    db.refresh(sub)
    return sub

@app.get("/products")
def list_products(
    request: Request,
    db: Session = Depends(get_db),
    category_id: int | None = None,
    subcategory_id: int | None = None,
    category_slug: str | None = None,
    subcategory_slug: str | None = None,
    q: str | None = None,
    active_only: bool = True,
    in_stock: bool = False,
    sort: str = "newest",
    product_type: str | None = None,
    product_ids: str | None = None,
    gangs: str | None = None,
    mode: Channel = "retail",
    min_price: int | None = None,
    max_price: int | None = None,
    payload: dict | None = Depends(optional_auth),
):
    """Products listing. Section filters include secondary subsection links (round 6)."""
    active_only = active_only or not bool(payload and is_super_admin(payload.get("role")))
    if mode == "wholesale" and not wholesale_enabled():
        return []
    query = db.query(Product).filter(not_deleted(), visible_product(mode))
    if active_only:
        query = query.filter(Product.is_active.is_(True))
    if subcategory_slug and not subcategory_id:
        sub = db.query(Subcategory).filter(Subcategory.slug == subcategory_slug).first()
        subcategory_id = sub.id if sub else -1
    if category_slug and not category_id:
        cat = db.query(Category).filter(Category.slug == category_slug).first()
        category_id = cat.id if cat else -1
    if subcategory_id:
        query = query.filter(product_ids_in_subs([subcategory_id]))
    if category_id:
        sub_ids = sub_ids_of_category(db, category_id) or [-1]
        query = query.filter(product_ids_in_subs(sub_ids))
    if q:
        like = f"%{q.strip()}%"
        query = query.filter((Product.name_fa.ilike(like)) | (Product.sku.ilike(like)) | (Product.description_fa.ilike(like)))
    if product_ids is not None:
        # A supplied recommendation filter must fail closed if malformed or empty.
        raw_ids = [part.strip() for part in product_ids.split(",") if part.strip()]
        try:
            wanted_ids = [int(value) for value in raw_ids[:200]]
        except ValueError:
            wanted_ids = []
        if not wanted_ids or any(value <= 0 for value in wanted_ids):
            wanted_ids = []
        query = query.filter(Product.id.in_(wanted_ids or [-1]))
    if in_stock:
        from app.marketplace import sellable_in_stock_clause
        query = query.filter(sellable_in_stock_clause(mode))
    price = public_price(mode) if wholesale_enabled() else Product.price_toman
    if min_price is not None:
        query = query.filter(price >= min_price)
    if max_price is not None:
        query = query.filter(price <= max_price)
    order = {
        "newest": [Product.id.desc()],
        "price_asc": [price.asc().nulls_last(), Product.id.desc()],
        "price_desc": [price.desc().nulls_last(), Product.id.desc()],
        "rating": [Product.avg_rating.desc(), Product.review_count.desc(), Product.id.desc()],
        "popular": [Product.view_count.desc(), Product.id.desc()],
    }.get(sort, [Product.id.desc()])
    rows = query.order_by(*order).limit(200).all()
    # typed spec filters: ?product_type=a,b&spec.<field>=v1,v2 (legacy ?gangs=)
    rows = apply_spec_filters(rows, product_type, spec_filters_from_query(request.query_params))
    return to_public_products(rows, db, mode)

@app.get("/products/by-slug/{slug}")
def get_product_by_slug(slug: str, db: Session = Depends(get_db)):
    """Public product by its slug, for /product/<slug> URLs (#20)."""
    p = db.query(Product).filter(Product.slug == slug.strip(), live_product()).first()
    if not p:
        raise HTTPException(404, "Product not found")
    return enrich_public_product(db, p, to_public_products([p], db)[0])


@app.get("/products/{product_id}")
def get_product(product_id: int, db: Session = Depends(get_db)):
    p = db.query(Product).filter(Product.id == product_id, live_product()).first()
    if not p:
        raise HTTPException(404, "Product not found")
    return enrich_public_product(db, p, to_public_products([p], db)[0])

@app.post("/admin/products", response_model=ProductOut)
def create_product(body: ProductIn, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    data = apply_typed_specs(db, clean_product_payload(body.model_dump()))
    assert_product_unique(db, data)
    p = Product(**data)
    db.add(p)
    db.flush()
    get_backend().record_initial(db, p.id, int(p.stock or 0), note="ایجاد محصول")
    db.commit()
    db.refresh(p)
    return p

@app.patch("/admin/products/{product_id}", response_model=ProductOut)
def patch_product(product_id: int, body: ProductPatch, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    p = db.query(Product).filter(Product.id == product_id).first()
    if not p:
        raise HTTPException(404)
    data = apply_typed_specs(db, clean_product_payload(body.model_dump(exclude_unset=True)), p)
    assert_product_unique(db, data, exclude_id=product_id)
    stock_target = data.pop("stock", None)
    for k, v in data.items():
        setattr(p, k, v)
    if stock_target is not None:
        extra = body.model_dump(exclude_unset=True) if hasattr(body, "model_dump") else {}
        note = str(extra.get("stock_note") or extra.get("reason") or "").strip()
        get_backend().set_on_hand(db, p.id, int(stock_target), reason=REASON_MANUAL, note=note or "اصلاح موجودی")
        db.refresh(p)
    else:
        db.commit()
        db.refresh(p)
    return p

# #36: the legacy single-image upload (/admin/products/{id}/image) was removed; the admin uses /images.
@app.post("/internal/reserve-stock")
def reserve_stock(payload: dict, db: Session = Depends(get_db)):
    """Compatibility wrapper. Prefer /internal/inventory/reserve with order_id."""
    order_id = payload.get("order_id")
    if not order_id:
        raise HTTPException(400, "order_id is required to reserve stock")
    return get_backend().reserve(db, int(order_id), payload.get("items") or [])


@app.post("/internal/inventory/reserve")
def inventory_reserve(payload: dict, db: Session = Depends(get_db)):
    return get_backend().reserve(db, int(payload["order_id"]), payload.get("items") or [])


@app.post("/internal/inventory/commit")
def inventory_commit(payload: dict, db: Session = Depends(get_db)):
    return get_backend().commit(db, int(payload["order_id"]))


@app.post("/internal/inventory/release")
def inventory_release(payload: dict, db: Session = Depends(get_db)):
    return get_backend().release(db, int(payload["order_id"]))


@app.post("/internal/inventory/restock")
def inventory_restock(payload: dict, db: Session = Depends(get_db)):
    return get_backend().restock(db, int(payload["order_id"]))


@app.post("/internal/inventory/adopt-legacy-reserves")
def inventory_adopt(payload: dict, db: Session = Depends(get_db)):
    """See migration 009: restore on-hand and hold reserved for old paid-pending orders."""
    return get_backend().adopt_legacy_reserve(db, int(payload["order_id"]), payload.get("items") or [])


def _internal_product_dict(p: Product, db: Session | None = None) -> dict:
    data = ProductOut.model_validate(p).model_dump()
    data["is_active"] = bool(p.is_active)
    data["deleted_at"] = p.deleted_at.isoformat() if getattr(p, "deleted_at", None) else None
    # Checkout needs the category to evaluate vendor-funded category campaigns.
    data["category_id"] = (db.query(Subcategory.category_id).filter(Subcategory.id == p.subcategory_id).scalar()
                            if db is not None and p.subcategory_id else None)
    # Marketplace (Phase 0): which vendor/offer sells this line by default (buy box).
    offer = default_offer(db, p.id) if db is not None else None
    data["vendor_id"] = offer.vendor_id if offer else settings.platform_vendor_id
    data["offer_id"] = offer.id if offer else None
    data["member_price_toman"] = offer.member_price_toman if offer else None
    # Phase 1: a cart line without an explicit offer is sold by the platform vendor at the product price.
    if db is not None:
        from app.models import Offer as _Offer
        plat = db.query(_Offer).filter(_Offer.product_id == p.id, _Offer.vendor_id == settings.platform_vendor_id).first()
        data["platform_offer_id"] = plat.id if plat and plat.is_active and plat.sale_mode != "wholesale" else None
        data["no_platform_retail_offer"] = bool(plat and (not plat.is_active or plat.sale_mode == "wholesale"))
        data["platform_vendor_name_fa"] = settings.platform_vendor_name_fa
    return data


@app.get("/internal/reference-products/search")
def internal_search_reference_products(q: str, db: Session = Depends(get_db)):
    like = f"%{q.strip()}%"
    rows = db.query(Product).filter(
        live_product(), Product.name_fa.ilike(like) | Product.sku.ilike(like),
    ).order_by(Product.id.desc()).limit(30)
    return [{"id": p.id, "sku": p.sku, "name_fa": p.name_fa, "slug": p.slug,
             "image_path": p.image_path, "price_toman": p.price_toman, "subcategory_id": p.subcategory_id}
            for p in rows]


@app.get("/internal/products/{product_id}")
def internal_get_product(product_id: int, db: Session = Depends(get_db)):
    p = db.query(Product).filter(Product.id == product_id).first()
    if not p:
        raise HTTPException(404, "Product not found")
    return _internal_product_dict(p, db)


@app.get("/internal/products")
def internal_list_products(ids: str = "", db: Session = Depends(get_db)):
    try:
        id_list = [int(x) for x in ids.split(",") if x.strip().isdigit()]
    except Exception:
        id_list = []
    if not id_list:
        return []
    rows = db.query(Product).filter(Product.id.in_(id_list)).all()
    by_id = {r.id: r for r in rows}
    return [_internal_product_dict(by_id[i], db) for i in id_list if i in by_id]


@app.post("/internal/inventory/quote-hold")
def inventory_quote_hold(payload: dict, db: Session = Depends(get_db)):
    return get_backend().quote_hold(db, int(payload["quote_id"]), payload.get("items") or [])


@app.post("/internal/inventory/quote-adjust")
def inventory_quote_adjust(payload: dict, db: Session = Depends(get_db)):
    return get_backend().quote_adjust(db, int(payload["quote_id"]), payload.get("items") or [])


@app.post("/internal/inventory/quote-release")
def inventory_quote_release(payload: dict, db: Session = Depends(get_db)):
    return get_backend().quote_release(db, int(payload["quote_id"]))


@app.post("/internal/inventory/quote-transfer")
def inventory_quote_transfer(payload: dict, db: Session = Depends(get_db)):
    return get_backend().quote_transfer_to_order(db, int(payload["quote_id"]), int(payload["order_id"]))


@app.get("/internal/inventory/quote-state/{quote_id}")
def inventory_quote_state(quote_id: int, db: Session = Depends(get_db)):
    return get_backend().quote_state(db, int(quote_id))


@app.get("/admin/display-settings")
def get_display_settings(db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    return {"public_low_stock_threshold": get_public_low_stock_threshold(db)}


@app.put("/admin/display-settings")
def put_display_settings(payload: dict, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    n = set_public_low_stock_threshold(db, payload.get("public_low_stock_threshold"))
    return {"public_low_stock_threshold": n}


DEFAULT_SITE = {
  "site": {
    "name": BRAND_FA,
    "tagline": BRAND_TAGLINE_FA,
    "logo": "/images/logo.png",
    "nav": [
      {"label": "خانه", "href": "/"},
      {"label": "فروشگاه", "href": "/shop"},
      {"label": "پشتیبانی", "href": "/support"},
      {"label": "حساب کاربری", "href": "/account"},
    ],
  },
  "home": {
    "hero": {
      "title": "خرید مطمئن تجهیزات هوشمند",
      "body": "دسته‌بندی‌ها و محصولات از پنل مدیریت به‌روز می‌شوند.",
      "cta_label": "ورود به فروشگاه",
      "cta_href": "/shop",
      "image": "/images/banners/hero.png",
    },
    "sections": [
      {"id": "categories", "title": "دسته‌بندی‌ها", "body": ""},
      {"id": "offers", "title": "پیشنهادها", "body": ""},
      {"id": "enamad", "title": "نماد اعتماد", "body": "جایگاه نماد اعتماد الکترونیکی (اینماد)."},
    ],
  },
  "support": {"pages": []},
}

def _site_for_editing(db: Session):
    row = db.query(SiteContent).order_by(SiteContent.id).first()
    if not row or not row.payload_json or row.payload_json == "{}":
        return DEFAULT_SITE
    try:
        data = json.loads(row.payload_json)
    except json.JSONDecodeError:
        return DEFAULT_SITE
    # shallow merge defaults
    out = json.loads(json.dumps(DEFAULT_SITE))
    for k, v in data.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = {**out[k], **v}
        else:
            out[k] = v
    out, _ = normalize_site_payload(out)
    return out


@app.get("/site")
def get_site(db: Session = Depends(get_db)):
    from app.pickup_content import pickup_available, public_copy
    return public_copy(_site_for_editing(db), pickup_available())


@app.get("/admin/site")
def get_site_for_editing(db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    return _site_for_editing(db)


@app.put("/admin/site")
def put_site(body: SitePayloadIn, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    row = db.query(SiteContent).order_by(SiteContent.id).first()
    normalized, _ = normalize_site_payload(body.payload if isinstance(body.payload, dict) else {})
    payload = json.dumps(normalized, ensure_ascii=False)
    if not row:
        row = SiteContent(payload_json=payload)
        db.add(row)
    else:
        row.payload_json = payload
    db.commit()
    return {"ok": True}



# ---- Round3: search / mega / reviews / notify / import / demo clear ----
from fastapi import Query
import csv, io, zipfile, re as _re

@app.get("/search")
def search_products(q: str = Query("", min_length=0), limit: int = 12, db: Session = Depends(get_db), mode: Channel = "retail"):
    q = (q or "").strip()
    if not q or (mode == "wholesale" and not wholesale_enabled()):
        return []
    rows = (
        db.query(Product)
        .filter(live_product(), visible_product(mode))
        .filter((Product.name_fa.ilike(f"%{q}%")) | (Product.sku.ilike(f"%{q}%")))
        .order_by(Product.id.desc())
        .limit(min(limit, 40))
        .all()
    )
    return to_public_products(rows, db, mode)

@app.get("/search/wholesale-only-count")
def wholesale_only_count(q: str = Query("", max_length=160), db: Session = Depends(get_db)):
    q = q.strip()
    if not q or not wholesale_enabled():
        return {"count": 0}
    from app.wholesale import has_offer
    term = f"%{q}%"
    count = db.query(Product.id).filter(
        live_product(), has_offer("wholesale"), ~has_offer("retail"),
        (Product.name_fa.ilike(term)) | (Product.sku.ilike(term)) | (Product.description_fa.ilike(term)),
    ).count()
    return {"count": count}


@app.get("/mega-menu", response_model=list[MegaCatOut])
def mega_menu(db: Session = Depends(get_db)):
    cats = (
        db.query(Category)
        .options(joinedload(Category.subcategories))
        .filter(Category.is_active.is_(True))
        .order_by(Category.sort_order)
        .all()
    )
    out = []
    for c in cats:
        active_subs = sorted([s for s in c.subcategories if s.is_active], key=lambda s: (s.sort_order, s.id))
        visible = [s for s in active_subs if not s.is_default]
        # Best 2: higher rating first, then stock, then newest (primary or linked subsection)
        sub_ids = [s.id for s in active_subs] or [-1]
        prods = (
            db.query(Product)
            .filter(live_product(), product_ids_in_subs(sub_ids), visible_product())
            .order_by(Product.avg_rating.desc(), (Product.stock - Product.reserved).desc(), Product.id.desc())
            .limit(2)
            .all()
        )
        out.append(MegaCatOut(
            id=c.id, slug=c.slug, name_fa=c.name_fa, image_path=c.image_path,
            tagline_fa=c.tagline_fa or "", icon=c.icon or "", consult_type=c.consult_type or "general",
            subcategories=visible, featured=to_public_products(prods, db),
        ))
    return out

@app.get("/products/{product_id}/related")
def related_products(product_id: int, db: Session = Depends(get_db)):
    p = db.query(Product).filter(Product.id == product_id).first()
    if not p:
        raise HTTPException(404)
    q = db.query(Product).filter(live_product(), Product.id != product_id, visible_product())
    if p.subcategory_id:
        q = q.filter(product_ids_in_subs([p.subcategory_id]))
    return to_public_products(q.limit(8).all(), db)

@app.get("/products/{product_id}/reviews", response_model=list[ReviewOut])
def list_reviews(product_id: int, db: Session = Depends(get_db)):
    return (
        db.query(Review)
        .filter(Review.product_id == product_id, Review.status == "approved")
        .order_by(Review.id.desc())
        .limit(50)
        .all()
    )

@app.get("/reviews/mine")
def my_reviews(db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload)):
    uid = int(payload["sub"])
    rows = (
        db.query(Review)
        .options(joinedload(Review.product))
        .filter(Review.user_id == uid)
        .order_by(Review.id.desc())
        .limit(200)
        .all()
    )
    out = []
    for r in rows:
        item = ReviewOut.model_validate(r).model_dump()
        item["product_name_fa"] = r.product.name_fa if r.product else ""
        out.append(item)
    return out

@app.post("/products/{product_id}/reviews", response_model=ReviewOut)
def create_review(product_id: int, body: ReviewIn, db: Session = Depends(get_db), payload: dict = Depends(optional_auth)):
    if not payload:
        raise HTTPException(401, "Login required")
    p = db.query(Product).filter(Product.id == product_id).first()
    if not p:
        raise HTTPException(404)
    r = Review(
        product_id=product_id,
        user_id=int(payload["sub"]),
        user_name=body.user_name or payload.get("full_name") or "کاربر",
        rating=body.rating,
        body_fa=body.body_fa,
        status="pending",
    )
    db.add(r)
    db.commit()
    db.refresh(r)
    return r

@app.post("/stock-notify")
def stock_notify(body: StockNotifyIn, request: Request, db: Session = Depends(get_db), payload: dict | None = Depends(optional_auth)):
    """Legacy email-only route, kept for old clients. Uses the real «خبرم کن» flow (stock_alerts)."""
    from app.stock_alerts import subscribe
    out = subscribe(db, int(body.product_id), body.email, None, payload, request)
    if out.get("duplicate"):
        out["already"] = True
    return out

@app.get("/admin/reviews", response_model=list[ReviewOut])
def admin_reviews(status: str | None = None, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    q = db.query(Review).order_by(Review.id.desc())
    if status:
        q = q.filter(Review.status == status)
    return q.limit(200).all()

@app.patch("/admin/reviews/{review_id}", response_model=ReviewOut)
def moderate_review(review_id: int, status: str = Query(...), db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    if status not in ("approved", "rejected", "pending"):
        raise HTTPException(400, "bad status")
    r = db.query(Review).filter(Review.id == review_id).first()
    if not r:
        raise HTTPException(404)
    r.status = status
    verified_buyer = False
    if status == "approved" and r.user_id and settings.orders_service_url:
        import httpx
        from app.internal_auth import internal_headers
        try:
            check = httpx.get(f"{settings.orders_service_url.rstrip('/')}/internal/club/verified-buyer",
                headers=internal_headers(), params={"user_id": int(r.user_id), "product_id": int(r.product_id)}, timeout=1.5)
            check.raise_for_status()
            verified_buyer = check.json().get("verified_buyer") is True
        except httpx.HTTPError:
            # Moderation is fail-open; no verified review reward is emitted until purchase verification succeeds.
            logging.getLogger("catalog.reviews").warning("buyer verification failed for review_id=%s", r.id)
    r.verified_buyer = verified_buyer
    if status == "approved" and verified_buyer:
        event_key = f"verified_review:{r.id}"
        if not db.query(MissionEventOutbox.id).filter_by(event_key=event_key).first():
            db.add(MissionEventOutbox(event_key=event_key, payload_json=json.dumps({
                "user_id": int(r.user_id), "event_type": "verified_review", "ref_id": f"review:{r.id}",
                "product_id": int(r.product_id), "verified_buyer": True,
            }, separators=(",", ":"), ensure_ascii=False)))
    db.commit()
    # recompute avg
    p = db.query(Product).filter(Product.id == r.product_id).first()
    if p:
        approved = db.query(Review).filter(Review.product_id == p.id, Review.status == "approved").all()
        p.review_count = len(approved)
        p.avg_rating = (sum(x.rating for x in approved) / len(approved)) if approved else 0.0
        db.commit()
    db.refresh(r)
    return r


@app.get("/internal/club/mission-events")
def club_mission_events(after_id: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=500),
                        db: Session = Depends(get_db)):
    rows = (db.query(MissionEventOutbox).filter(MissionEventOutbox.id > after_id)
        .order_by(MissionEventOutbox.id).limit(limit + 1).all())
    page, more = rows[:limit], len(rows) > limit
    events = [{"id": int(row.id), "event_key": row.event_key, "payload": json.loads(row.payload_json or "{}")} for row in page]
    return {"events": events, "next": int(page[-1].id) if page else after_id, "more": more}

@app.get("/categories/{cat_id}/spec-attrs", response_model=list[SpecAttrOut])
def list_spec_attrs(cat_id: int, db: Session = Depends(get_db)):
    return db.query(CategorySpecAttr).filter(CategorySpecAttr.category_id == cat_id).order_by(CategorySpecAttr.sort_order).all()

@app.post("/admin/categories/{cat_id}/spec-attrs", response_model=SpecAttrOut)
def add_spec_attr(cat_id: int, body: SpecAttrIn, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    if not db.query(Category).filter(Category.id == cat_id).first():
        raise HTTPException(404)
    row = CategorySpecAttr(category_id=cat_id, **body.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return row

@app.post("/admin/clear-demo")
def clear_demo(db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    n_p = db.query(Product).filter(Product.is_demo.is_(True)).delete(synchronize_session=False)
    n_s = db.query(Subcategory).filter(Subcategory.is_demo.is_(True)).delete(synchronize_session=False)
    n_c = db.query(Category).filter(Category.is_demo.is_(True)).delete(synchronize_session=False)
    db.commit()
    return {"ok": True, "products": n_p, "subcategories": n_s, "categories": n_c}


def _truthy(v: str | None) -> bool:
    return str(v or "").strip().lower() in ("1", "true", "yes", "y", "بله")

def _pipe_json(raw: str | None) -> str:
    raw = (raw or "").strip()
    if not raw:
        return "[]"
    if raw.startswith("["):
        return raw
    parts = [x.strip() for x in raw.replace(",", "|").split("|") if x.strip()]
    return json.dumps(parts, ensure_ascii=False)

def _apply_builder_seo(p: Product, row: dict):
    if "slug" in row and (row.get("slug") or "").strip():
        p.slug = (row.get("slug") or "").strip()
    if "meta_title_fa" in row:
        p.meta_title_fa = (row.get("meta_title_fa") or "")[:255]
    if "meta_description_fa" in row:
        p.meta_description_fa = (row.get("meta_description_fa") or "")[:512]
    if "builder_enabled" in row and row.get("builder_enabled") not in (None, ""):
        p.builder_enabled = _truthy(row.get("builder_enabled"))
    if "builder_needs" in row or "builder_needs_json" in row:
        p.builder_needs_json = _pipe_json(row.get("builder_needs") or row.get("builder_needs_json"))
    if "builder_rooms" in row or "builder_rooms_json" in row:
        p.builder_rooms_json = _pipe_json(row.get("builder_rooms") or row.get("builder_rooms_json"))
    if "builder_qty_rule" in row and row.get("builder_qty_rule"):
        p.builder_qty_rule = (row.get("builder_qty_rule") or "per_room").strip()
    if "builder_prereq_skus" in row or "builder_prereq_skus_json" in row:
        p.builder_prereq_skus_json = _pipe_json(row.get("builder_prereq_skus") or row.get("builder_prereq_skus_json"))
    if "builder_supports_wired" in row and row.get("builder_supports_wired") not in (None, ""):
        p.builder_supports_wired = _truthy(row.get("builder_supports_wired"))
    if "builder_supports_wireless" in row and row.get("builder_supports_wireless") not in (None, ""):
        p.builder_supports_wireless = _truthy(row.get("builder_supports_wireless"))
    if "builder_tier" in row and row.get("builder_tier"):
        p.builder_tier = (row.get("builder_tier") or "standard").strip()
    if "builder_alt_skus" in row or "builder_alt_skus_json" in row:
        p.builder_alt_skus_json = _pipe_json(row.get("builder_alt_skus") or row.get("builder_alt_skus_json"))
    if "builder_why_template_fa" in row:
        p.builder_why_template_fa = (row.get("builder_why_template_fa") or "")[:255]
    if "builder_priority_tags" in row or "builder_priority_tags_json" in row:
        p.builder_priority_tags_json = _pipe_json(row.get("builder_priority_tags") or row.get("builder_priority_tags_json"))
    if "low_stock_threshold" in row and str(row.get("low_stock_threshold") or "").strip() != "":
        try:
            p.low_stock_threshold = int(float(row.get("low_stock_threshold")))
        except Exception:
            pass


def _parse_flag(raw) -> bool:
    s = str(raw or "").strip().lower()
    return s in {"1", "true", "yes", "y", "on", "بله", "آری", "ari", "balé", "bale"}

def _parse_specs(raw: str) -> dict:
    """specs column: key=value|key2=value2 OR JSON object string"""
    raw = (raw or "").strip()
    if not raw:
        return {}
    if raw.startswith("{"):
        try:
            return json.loads(raw)
        except Exception:
            pass
    out = {}
    for part in _re.split(r"[|;]", raw):
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip()] = v.strip()
    return out

@app.post("/admin/import/preview")
async def import_preview(file: UploadFile = File(...), _: dict = Depends(require_admin)):
    raw = (await file.read()).decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(raw))
    rows = []
    errors = []
    for i, row in enumerate(reader, start=2):
        issues = []
        sku = (row.get("sku") or "").strip()
        name = (row.get("name_fa") or "").strip()
        if not sku:
            issues.append("sku خالی")
        if not name:
            issues.append("name_fa خالی")
        flag = _parse_flag(row.get("price_on_request") or row.get("تماس_بگیرید") or "")
        price_raw = (row.get("price_toman") or "").strip() if isinstance(row.get("price_toman"), str) else row.get("price_toman")
        try:
            if flag and (price_raw in (None, "")):
                price = 0
            else:
                price = int(float(price_raw or 0))
        except Exception:
            price = 0
            if not flag:
                issues.append("price_toman نامعتبر")
        try:
            stock = int(float(row.get("stock") or 0))
        except Exception:
            stock = 0
            issues.append("stock نامعتبر")
        item = {
            "row": i,
            "sku": sku,
            "name_fa": name,
            "category_slug": (row.get("category_slug") or "").strip(),
            "subcategory_slug": (row.get("subcategory_slug") or "").strip(),
            "category_name_fa": (row.get("category_name_fa") or "").strip(),
            "subcategory_name_fa": (row.get("subcategory_name_fa") or "").strip(),
            "extra_subcategory_slugs": (row.get("extra_subcategory_slugs") or "").strip(),
            "price_toman": price,
            "price_on_request": flag,
            "stock": stock,
            "image": (row.get("image") or row.get("image_path") or "").strip(),
            "description_fa": (row.get("description_fa") or "").strip(),
            "specs": _parse_specs(row.get("specs") or ""),
            "ok": not issues,
            "errors": issues,
        }
        rows.append(item)
        if issues:
            errors.append({"row": i, "errors": issues})
    return {"rows": rows, "error_count": len(errors), "errors": errors}

@app.post("/admin/import/csv")
async def import_csv(file: UploadFile = File(...), dry_run: bool = Query(False), db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    raw = (await file.read()).decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(raw))
    created = updated = 0
    errors = []
    planned = []
    for i, row in enumerate(reader, start=2):
        sku = (row.get("sku") or "").strip()
        name = (row.get("name_fa") or "").strip()
        if not sku or not name:
            errors.append({"row": i, "errors": ["sku/name required"]})
            continue
        cat_slug = (row.get("category_slug") or "").strip() or "uncategorized"
        sub_slug = (row.get("subcategory_slug") or "").strip() or f"{cat_slug}-default"
        cat = db.query(Category).filter(Category.slug == cat_slug).first()
        if not cat:
            cat = Category(
                slug=cat_slug,
                name_fa=(row.get("category_name_fa") or cat_slug),
                description_fa="",
                is_demo=False,
            )
            if not dry_run:
                db.add(cat)
                db.flush()
            planned.append({"action": "create_category", "slug": cat_slug})
        sub = None
        if cat and getattr(cat, "id", None):
            if not (row.get("subcategory_slug") or "").strip():
                # section without subsections: reuse its hidden default container (e.g. smart-lock-all)
                sub = db.query(Subcategory).filter(Subcategory.category_id == cat.id, Subcategory.is_default.is_(True)).order_by(Subcategory.id).first()
            if sub is None:
                sub = db.query(Subcategory).filter(Subcategory.slug == sub_slug).first()
            if sub is not None and sub.category_id != cat.id:
                errors.append({"row": i, "errors": [f"subcategory_slug «{sub_slug}» belongs to another section"]})
                continue
        if cat and not dry_run and not sub:
            sub = Subcategory(
                category_id=cat.id,
                slug=sub_slug,
                name_fa=(row.get("subcategory_name_fa") or sub_slug),
                is_demo=False,
                is_default=not (row.get("subcategory_slug") or "").strip(),
            )
            db.add(sub)
            db.flush()
            planned.append({"action": "create_subcategory", "slug": sub_slug})
        flag = _parse_flag(row.get("price_on_request") or row.get("تماس_بگیرید") or "")
        try:
            price_raw = row.get("price_toman")
            if flag and (price_raw is None or str(price_raw).strip() == ""):
                price = 0
            else:
                price = int(float(price_raw or 0))
            stock = int(float(row.get("stock") or 0))
        except Exception:
            errors.append({"row": i, "errors": ["bad price/stock"]})
            continue
        specs = _parse_specs(row.get("specs") or "")
        img = (row.get("image") or row.get("image_path") or "").strip() or None
        if img and not img.startswith("/"):
            img = f"/media/{img.lstrip('/')}"
        if dry_run:
            planned.append({"action": "upsert_product", "sku": sku})
            continue
        p = db.query(Product).filter(Product.sku == sku).first()
        if not p:
            p = Product(
                sku=sku,
                name_fa=name,
                description_fa=(row.get("description_fa") or ""),
                specs_json=json.dumps(specs, ensure_ascii=False),
                price_toman=price,
                price_on_request=flag,
                stock=0,
                image_path=img,
                subcategory_id=sub.id if sub else None,
                is_demo=False,
                is_active=True,
            )
            _apply_builder_seo(p, row)
            db.add(p)
            db.flush()
            get_backend().record_initial(db, p.id, 0, note="ایجاد از واردسازی")
            get_backend().set_on_hand(db, p.id, int(stock), reason=REASON_IMPORT, note="واردسازی CSV")
            created += 1
        else:
            p.name_fa = name
            p.description_fa = (row.get("description_fa") or p.description_fa)
            p.specs_json = json.dumps(specs, ensure_ascii=False)
            p.price_toman = price
            p.price_on_request = flag
            get_backend().set_on_hand(db, p.id, int(stock), reason=REASON_IMPORT, note="واردسازی CSV")
            if img:
                p.image_path = img
            if sub:
                p.subcategory_id = sub.id
            p.is_demo = False
            _apply_builder_seo(p, row)
            updated += 1
        extra = (row.get("extra_subcategory_slugs") or "").strip()
        if extra:
            db.flush()
            _set_extra_links(db, p, extra)
    if not dry_run:
        db.commit()
    return {"ok": True, "dry_run": dry_run, "created": created, "updated": updated, "errors": errors, "planned": planned[:50]}

def _set_extra_links(db: Session, p: Product, raw: str) -> None:
    from app.models import ProductSubcategoryLink
    slugs = [x.strip() for x in raw.replace(",", "|").split("|") if x.strip()]
    ids = [r.id for r in db.query(Subcategory).filter(Subcategory.slug.in_(slugs)).all() if r.id != p.subcategory_id]
    db.query(ProductSubcategoryLink).filter(ProductSubcategoryLink.product_id == p.id).delete()
    for sid in sorted(set(ids)):
        db.add(ProductSubcategoryLink(product_id=p.id, subcategory_id=sid))


@app.post("/admin/import/images-zip")
async def import_images_zip(file: UploadFile = File(...), db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    """Bulk image import (#11): images only, magic-byte checked, size/count capped,
    stored under fresh names so existing media is never overwritten."""
    import re as _re
    import secrets as _secrets
    from app.media import (IMG_EXT, MAX_IMG_BYTES, MAX_ZIP_BYTES, MAX_ZIP_FILES, MAX_ZIP_TOTAL,
                           sniff_image, ext_matches)
    data = await file.read(MAX_ZIP_BYTES + 1)
    if len(data) > MAX_ZIP_BYTES:
        raise HTTPException(413, "حجم فایل ZIP بیش از ۶۰ مگابایت است")
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise HTTPException(422, "فایل ZIP معتبر نیست")
    root = Path(settings.media_root)
    root.mkdir(parents=True, exist_ok=True)
    matched: list[dict] = []
    skipped: list[dict] = []
    with zf:
        infos = [i for i in zf.infolist() if not i.is_dir()]
        if len(infos) > MAX_ZIP_FILES:
            raise HTTPException(422, f"تعداد فایل‌های ZIP بیش از {MAX_ZIP_FILES} است")
        if sum(i.file_size for i in infos) > MAX_ZIP_TOTAL:
            raise HTTPException(422, "حجم بازشدهٔ ZIP بیش از حد مجاز است")
        for info in infos:
            name = info.filename
            base = Path(name).name
            if not base or name.startswith("__") or base.startswith("."):
                continue
            ext = Path(base).suffix.lower()
            if ext not in IMG_EXT:
                skipped.append({"file": base, "reason": "فرمت مجاز نیست"})
                continue
            if info.file_size > MAX_IMG_BYTES:
                skipped.append({"file": base, "reason": "حجم تصویر بیش از ۸ مگابایت است"})
                continue
            with zf.open(info) as fh:
                blob = fh.read(MAX_IMG_BYTES + 1)
            if len(blob) > MAX_IMG_BYTES or not blob:
                skipped.append({"file": base, "reason": "حجم تصویر نامعتبر است"})
                continue
            sniffed = sniff_image(blob)
            if not sniffed or not ext_matches(ext, sniffed):
                skipped.append({"file": base, "reason": "محتوای فایل تصویر معتبر نیست"})
                continue
            stem = Path(base).stem
            p = db.query(Product).filter((Product.sku == stem) | (Product.image_path.endswith(base))).first()
            label = _re.sub(r"[^A-Za-z0-9_-]+", "-", (p.sku if p else stem))[:40].strip("-") or "img"
            dest = root / f"{label}-{_secrets.token_hex(4)}{sniffed}"
            dest.write_bytes(blob)
            path = f"/media/{dest.name}"
            if p:
                p.image_path = path
                matched.append({"sku": p.sku, "image": path})
            else:
                matched.append({"sku": None, "file": base, "saved": path})
    db.commit()
    return {"ok": True, "files": len(matched), "matched": matched, "skipped": skipped}

@app.get("/admin/stats")
def admin_stats(db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    products = db.query(Product).filter(not_deleted()).count()
    active = db.query(Product).filter(live_product()).count()
    cats = db.query(Category).count()
    pending_reviews = db.query(Review).filter(Review.status == "pending").count()
    low_stock = db.query(Product).filter((Product.stock - Product.reserved) <= Product.low_stock_threshold, live_product()).count()
    return {
        "products": products,
        "active_products": active,
        "categories": cats,
        "pending_reviews": pending_reviews,
        "low_stock": low_stock,
    }

from app.creator_videos import router as creator_video_router
app.include_router(creator_video_router)
from app.rating_membership import router as rating_membership_router
app.include_router(rating_membership_router)

