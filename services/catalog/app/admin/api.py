"""Admin product list/bulk/images/audit/alerts/reports/projects + public view beacon."""
from __future__ import annotations
import json
import math
from datetime import date, datetime, timezone
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import asc, desc, func, or_, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.media import save_upload, save_optimized_upload, unlink_media_pair, unlink_media
from app.gallery import sync_product_gallery
from app.product_write import clean_product_payload, assert_product_unique, apply_typed_specs
from app.product_query import live_product, not_deleted
from app.inventory import get_backend, product_stock_view
from app.inventory.local import REASON_MANUAL, REASON_IMPORT
from app.models import (
    AuditLog, Category, Product, ProductImage, ProductViewEvent, Project, ProjectImage, Subcategory,
    ProjectCategoryLink, ProjectSubcategoryLink, ProductSubcategoryLink,
)
from app.sections import project_links, set_project_links, linked_sub_ids, product_ids_in_subs
from app.schemas import ProductOut
from app.public_stock import to_public_products
from app.security import optional_auth, require_admin

router = APIRouter(tags=["admin-extended"])


def _now():
    return datetime.now(timezone.utc)


def _audit(db: Session, admin: dict, action: str, entity_type: str, entity_id, before=None, after=None, ip: str = ""):
    db.add(AuditLog(
        actor_user_id=int(admin.get("sub")) if admin.get("sub") else None,
        actor_email=str(admin.get("email") or admin.get("role") or ""),
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        before_json=json.dumps(before or {}, ensure_ascii=False, default=str),
        after_json=json.dumps(after or {}, ensure_ascii=False, default=str),
        ip=ip or "",
    ))


def _product_dict(p: Product) -> dict:
    return {
        "id": p.id, "sku": p.sku, "name_fa": p.name_fa, "price_toman": p.price_toman, "price_on_request": bool(getattr(p, "price_on_request", False)),
        "stock": product_stock_view(p)["stock"], "on_hand": product_stock_view(p)["on_hand"], "reserved": product_stock_view(p)["reserved"], "is_active": p.is_active, "is_demo": p.is_demo,
        "subcategory_id": p.subcategory_id, "view_count": p.view_count,
        "low_stock_threshold": p.low_stock_threshold, "builder_enabled": p.builder_enabled,
        "slug": p.slug, "image_path": p.image_path,
        "product_type": getattr(p, "product_type", "") or "", "needs_model_code": bool(getattr(p, "needs_model_code", False)),
        "builder_mode": getattr(p, "builder_mode", "auto") or "auto",
    }


SORT_MAP = {
    "id": Product.id,
    "name": Product.name_fa,
    "price": Product.price_toman,
    "stock": (Product.stock - Product.reserved),
    "views": Product.view_count,
    "created": Product.created_at,
}


@router.get("/admin/products")
def admin_list_products(
    q: str | None = None,
    category_id: int | None = None,
    subcategory_id: int | None = None,
    is_active: bool | None = None,
    builder_enabled: bool | None = None,
    stock_lte: int | None = None,
    trash: bool = False,
    sort: str = "id",
    order: str = "desc",
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    db: Session = Depends(get_db),
    _: dict = Depends(require_admin),
):
    query = db.query(Product)
    if trash:
        query = query.filter(Product.deleted_at.isnot(None))
    else:
        query = query.filter(not_deleted())
    if q:
        like = f"%{q.strip()}%"
        query = query.filter(or_(Product.name_fa.ilike(like), Product.sku.ilike(like), Product.slug.ilike(like)))
    if subcategory_id:
        query = query.filter(product_ids_in_subs([subcategory_id]))
    if category_id:
        sids = [r[0] for r in db.query(Subcategory.id).filter(Subcategory.category_id == category_id)] or [-1]
        query = query.filter(product_ids_in_subs(sids))
    if is_active is not None:
        query = query.filter(Product.is_active.is_(is_active))
    if builder_enabled is not None:
        query = query.filter(Product.builder_enabled.is_(builder_enabled))
    if stock_lte is not None:
        query = query.filter((Product.stock - Product.reserved) <= stock_lte)
    total = query.count()
    col = SORT_MAP.get(sort, Product.id)
    query = query.order_by(desc(col) if order.lower() == "desc" else asc(col))
    items = query.offset((page - 1) * page_size).limit(page_size).all()
    return {
        "items": [_product_dict(p) for p in items],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": max(1, math.ceil(total / page_size)),
    }


class BulkIn(BaseModel):
    ids: list[int]
    action: str  # activate|deactivate|delete|delete_demo|price_percent|set_category
    payload: dict = Field(default_factory=dict)


@router.post("/admin/products/bulk")
def admin_bulk(body: BulkIn, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    if not body.ids:
        raise HTTPException(400, "ids required")
    rows = db.query(Product).filter(Product.id.in_(body.ids)).all()
    before = [_product_dict(p) for p in rows]
    changed = 0
    if body.action == "activate":
        for p in rows:
            p.is_active = True; changed += 1
    elif body.action == "deactivate":
        for p in rows:
            p.is_active = False; changed += 1
    elif body.action == "delete":
        now = _now()
        for p in rows:
            if p.deleted_at is None:
                p.deleted_at = now
                changed += 1
    elif body.action == "restore":
        for p in rows:
            if p.deleted_at is not None:
                p.deleted_at = None
                changed += 1
    elif body.action == "delete_demo":
        for p in rows:
            if p.is_demo:
                db.delete(p); changed += 1
    elif body.action == "price_percent":
        pct = float(body.payload.get("percent") or 0)
        for p in rows:
            p.price_toman = max(0, int(round(p.price_toman * (1 + pct / 100.0)))); changed += 1
    elif body.action == "set_category":
        # payload.subcategory_id
        sub_id = body.payload.get("subcategory_id")
        for p in rows:
            p.subcategory_id = int(sub_id) if sub_id is not None else None; changed += 1
    else:
        raise HTTPException(400, f"unknown action {body.action}")
    after = [_product_dict(p) for p in rows] if body.action not in ("delete_demo",) else []
    _audit(db, admin, f"bulk_{body.action}", "product", ",".join(map(str, body.ids)), before, after,
           ip=request.client.host if request.client else "")
    db.commit()
    return {"ok": True, "changed": changed}


class PriceStockIn(BaseModel):
    price_toman: int | None = None
    price_on_request: bool | None = None
    stock: int | None = None  # target on-hand
    on_hand: int | None = None
    reason: str | None = None
    note: str = ""


@router.patch("/admin/products/{product_id}/price-stock")
def admin_price_stock(product_id: int, body: PriceStockIn, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    p = db.query(Product).filter(Product.id == product_id).first()
    if not p:
        raise HTTPException(404)
    before = _product_dict(p)
    if body.price_toman is not None:
        p.price_toman = body.price_toman
    if body.price_on_request is not None:
        p.price_on_request = bool(body.price_on_request)
        if p.price_on_request and body.price_toman is None and not p.price_toman:
            p.price_toman = 0
    target = body.on_hand if body.on_hand is not None else body.stock
    if target is not None:
        actor = int(admin["sub"]) if admin.get("sub") else None
        get_backend().set_on_hand(
            db, p.id, int(target), reason=REASON_MANUAL,
            actor_user_id=actor, note=(body.reason or body.note or "").strip(),
        )
        db.refresh(p)
    _audit(db, admin, "price_stock", "product", product_id, before, _product_dict(p),
           ip=request.client.host if request.client else "")
    db.commit()
    return _product_dict(p)


class ProductFullPatch(BaseModel):
    subcategory_id: int | None = None
    sku: str | None = None
    name_fa: str | None = None
    description_fa: str | None = None
    guide_fa: str | None = None
    specs_json: str | None = None
    price_toman: int | None = None
    price_on_request: bool | None = None
    stock: int | None = None
    is_active: bool | None = None
    image_path: str | None = None
    gallery_json: str | None = None
    slug: str | None = None
    meta_title_fa: str | None = None
    meta_description_fa: str | None = None
    builder_enabled: bool | None = None
    builder_needs_json: str | None = None
    builder_rooms_json: str | None = None
    builder_qty_rule: str | None = None
    builder_prereq_skus_json: str | None = None
    builder_supports_wired: bool | None = None
    builder_supports_wireless: bool | None = None
    builder_tier: str | None = None
    builder_alt_skus_json: str | None = None
    builder_why_template_fa: str | None = None
    builder_priority_tags_json: str | None = None
    low_stock_threshold: int | None = None
    product_type: str | None = None
    content_json: str | None = None
    needs_model_code: bool | None = None
    builder_mode: str | None = None


@router.patch("/admin/products/{product_id}/full")
def admin_patch_full(product_id: int, body: ProductFullPatch, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    p = db.query(Product).filter(Product.id == product_id).first()
    if not p:
        raise HTTPException(404)
    before = _product_dict(p)
    data = apply_typed_specs(db, clean_product_payload(body.model_dump(exclude_unset=True)), p)
    assert_product_unique(db, data, exclude_id=product_id)
    stock_target = data.pop("stock", None)
    for k, v in data.items():
        setattr(p, k, v)
    if stock_target is not None:
        actor = int(admin["sub"]) if admin.get("sub") else None
        extra = body.model_dump(exclude_unset=True)
        get_backend().set_on_hand(
            db, p.id, int(stock_target), reason=REASON_MANUAL,
            actor_user_id=actor, note=str(extra.get("stock_note") or extra.get("reason") or "اصلاح موجودی از ویرایش محصول").strip(),
        )
        db.refresh(p)
    _audit(db, admin, "patch_full", "product", product_id, before, _product_dict(p),
           ip=request.client.host if request.client else "")
    db.commit()
    db.refresh(p)
    return p


@router.get("/admin/products/{product_id}/preview")
def admin_preview(product_id: int, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    p = db.query(Product).filter(Product.id == product_id).first()
    if not p:
        raise HTTPException(404)
    imgs = db.query(ProductImage).filter(ProductImage.product_id == product_id).order_by(ProductImage.sort_order, ProductImage.id).all()
    return {
        "product": ProductOut.model_validate(p).model_dump(),
        "images": [{"id": i.id, "path": i.path, "sort_order": i.sort_order, "alt_fa": i.alt_fa} for i in imgs],
        "seo": {"slug": p.slug, "meta_title_fa": p.meta_title_fa, "meta_description_fa": p.meta_description_fa},
        "subcategory_ids": linked_sub_ids(db, product_id),
        "builder": {
            "enabled": p.builder_enabled, "needs": p.builder_needs_json, "rooms": p.builder_rooms_json,
            "tier": p.builder_tier, "qty_rule": p.builder_qty_rule,
        },
    }


@router.get("/admin/products/{product_id}/images")
def list_images(product_id: int, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    rows = db.query(ProductImage).filter(ProductImage.product_id == product_id).order_by(ProductImage.sort_order, ProductImage.id).all()
    return [{"id": r.id, "path": r.path, "original_path": r.original_path, "sort_order": r.sort_order, "alt_fa": r.alt_fa} for r in rows]


@router.post("/admin/products/{product_id}/images")
async def upload_image(product_id: int, file: UploadFile = File(...), request: Request = None,
                       db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    p = db.query(Product).filter(Product.id == product_id).first()
    if not p:
        raise HTTPException(404)
    path, original_path = await save_optimized_upload(file, f"product-{product_id}-{uuid4().hex[:10]}")
    n = db.query(ProductImage).filter(ProductImage.product_id == product_id).count()
    row = ProductImage(product_id=product_id, path=path, original_path=original_path, sort_order=n, alt_fa=p.name_fa)
    db.add(row)
    db.flush()
    sync_product_gallery(db, p)
    _audit(db, admin, "image_upload", "product", product_id, {}, {"path": path},
           ip=request.client.host if request and request.client else "")
    db.commit()
    db.refresh(row)
    return {"id": row.id, "path": row.path, "original_path": row.original_path, "sort_order": row.sort_order, "alt_fa": row.alt_fa, "image_path": p.image_path}


class ReorderIn(BaseModel):
    image_ids: list[int]


@router.post("/admin/products/{product_id}/images/reorder")
def reorder_images(product_id: int, body: ReorderIn, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    p = db.query(Product).filter(Product.id == product_id).first()
    if not p:
        raise HTTPException(404)
    rows = {r.id: r for r in db.query(ProductImage).filter(ProductImage.product_id == product_id).all()}
    if set(body.image_ids) != set(rows):
        raise HTTPException(422, "فهرست تصاویر کامل نیست")
    for i, iid in enumerate(body.image_ids):
        rows[iid].sort_order = i
    db.flush()
    sync_product_gallery(db, p)
    _audit(db, admin, "image_reorder", "product", product_id, {}, {"image_ids": body.image_ids},
           ip=request.client.host if request.client else "")
    db.commit()
    return {"ok": True, "image_path": p.image_path}


@router.delete("/admin/products/{product_id}/images/{image_id}")
def delete_image(product_id: int, image_id: int, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    row = db.query(ProductImage).filter(ProductImage.id == image_id, ProductImage.product_id == product_id).first()
    if not row:
        raise HTTPException(404)
    path = row.path
    original_path = getattr(row, "original_path", None)
    db.delete(row)
    db.flush()
    p = db.query(Product).filter(Product.id == product_id).first()
    if p:
        sync_product_gallery(db, p)
    unlink_media_pair(path, original_path)
    _audit(db, admin, "image_delete", "product", product_id, {"path": path}, {},
           ip=request.client.host if request.client else "")
    db.commit()
    return {"ok": True, "image_path": p.image_path if p else None}


@router.post("/admin/products/{product_id}/images/{image_id}/primary")
def set_primary_image(product_id: int, image_id: int, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    p = db.query(Product).filter(Product.id == product_id).first()
    if not p:
        raise HTTPException(404)
    rows = db.query(ProductImage).filter(ProductImage.product_id == product_id).order_by(ProductImage.sort_order, ProductImage.id).all()
    ids = [r.id for r in rows]
    if image_id not in ids:
        raise HTTPException(404)
    ids = [image_id] + [i for i in ids if i != image_id]
    by = {r.id: r for r in rows}
    for i, iid in enumerate(ids):
        by[iid].sort_order = i
    db.flush()
    sync_product_gallery(db, p)
    _audit(db, admin, "image_primary", "product", product_id, {}, {"image_id": image_id},
           ip=request.client.host if request.client else "")
    db.commit()
    return {"ok": True, "image_path": p.image_path}


def _unique_copy_value(db: Session, field, value: str | None, max_len: int) -> str | None:
    if not value:
        return None
    base = value.strip()
    n = 2
    while True:
        suffix = "-copy" if n == 2 else f"-copy{n-1}"
        cand = (base[: max(1, max_len - len(suffix))] + suffix) if len(base) + len(suffix) > max_len else base + suffix
        q = db.query(Product).filter(getattr(Product, field) == cand)
        if not q.first():
            return cand
        n += 1
        if n > 50:
            raise HTTPException(400, "نتوانستیم شناسهٔ یکتا برای کپی بسازیم")


@router.post("/admin/products/{product_id}/duplicate")
def admin_duplicate_product(product_id: int, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    src = db.query(Product).filter(Product.id == product_id).first()
    if not src or src.deleted_at is not None:
        raise HTTPException(404)
    data = {k: getattr(src, k) for k in (
        "subcategory_id", "description_fa", "guide_fa", "specs_json", "price_toman", "price_on_request", "stock",
        "image_path", "gallery_json", "meta_title_fa", "meta_description_fa", "low_stock_threshold",
        "builder_enabled", "builder_needs_json", "builder_rooms_json", "builder_qty_rule",
        "builder_prereq_skus_json", "builder_supports_wired", "builder_supports_wireless",
        "builder_tier", "builder_alt_skus_json", "builder_why_template_fa", "builder_priority_tags_json",
    )}
    data["sku"] = _unique_copy_value(db, "sku", src.sku, 64)
    data["slug"] = _unique_copy_value(db, "slug", src.slug, 128)
    data["name_fa"] = (src.name_fa or "محصول") + " (کپی)"
    data["is_active"] = False
    data["is_demo"] = False
    data["view_count"] = 0
    data["avg_rating"] = 0
    data["review_count"] = 0
    clone = Product(**data)
    db.add(clone)
    db.flush()
    for img in db.query(ProductImage).filter(ProductImage.product_id == src.id).order_by(ProductImage.sort_order, ProductImage.id):
        db.add(ProductImage(product_id=clone.id, path=img.path, original_path=getattr(img, 'original_path', None), sort_order=img.sort_order, alt_fa=img.alt_fa))
    for link in db.query(ProductSubcategoryLink).filter(ProductSubcategoryLink.product_id == src.id):
        db.add(ProductSubcategoryLink(product_id=clone.id, subcategory_id=link.subcategory_id))
    _audit(db, admin, "duplicate", "product", clone.id, {"source_id": src.id}, _product_dict(clone),
           ip=request.client.host if request.client else "")
    db.commit()
    db.refresh(clone)
    return _product_dict(clone)


@router.delete("/admin/products/{product_id}")
def admin_delete_product(product_id: int, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    p = db.query(Product).filter(Product.id == product_id).first()
    if not p:
        raise HTTPException(404)
    before = _product_dict(p)
    paths = [r.path for r in db.query(ProductImage).filter(ProductImage.product_id == product_id).all()]
    if p.image_path:
        paths.append(p.image_path)
    from app.creator_videos import product_removed
    product_removed(db,product_id)
    db.delete(p)
    _audit(db, admin, "delete", "product", product_id, before, {},
           ip=request.client.host if request.client else "")
    db.commit()
    for path in paths:
        unlink_media(path)
    return {"ok": True}


@router.get("/admin/alerts/low-stock")
def low_stock(db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    rows = db.query(Product).filter(not_deleted(), (Product.stock - Product.reserved) <= Product.low_stock_threshold).order_by((Product.stock - Product.reserved).asc()).limit(200).all()
    return {
        "threshold_default": 5,
        "items": [
            {"id": p.id, "sku": p.sku, "name_fa": p.name_fa, **product_stock_view(p),
             "low_stock_threshold": p.low_stock_threshold, "is_active": p.is_active}
            for p in rows
        ],
    }


@router.get("/admin/audit")
def list_audit(
    entity_type: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    _: dict = Depends(require_admin),
):
    q = db.query(AuditLog)
    if entity_type:
        q = q.filter(AuditLog.entity_type == entity_type)
    total = q.count()
    rows = q.order_by(AuditLog.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return {
        "total": total,
        "items": [
            {
                "id": r.id, "actor_user_id": r.actor_user_id, "actor_email": r.actor_email,
                "action": r.action, "entity_type": r.entity_type, "entity_id": r.entity_id,
                "before_json": r.before_json, "after_json": r.after_json, "ip": r.ip,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ],
    }


@router.get("/admin/reports/overview")
def reports_overview(db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    total = db.query(Product).filter(not_deleted()).count()
    active = db.query(Product).filter(live_product()).count()
    low = db.query(Product).filter(not_deleted(), (Product.stock - Product.reserved) <= Product.low_stock_threshold).count()
    top_views = (
        db.query(Product).filter(not_deleted(), Product.view_count > 0)
        .order_by(Product.view_count.desc()).limit(10).all()
    )
    return {
        "products_total": total,
        "products_active": active,
        "low_stock": low,
        "top_views": [{"id": p.id, "name_fa": p.name_fa, "view_count": p.view_count, "sku": p.sku} for p in top_views],
    }


@router.get("/admin/reports/high-view-low-conversion")
def high_view_low_conv(db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    # Without sold_30d denorm, approximate: high views + low stock movement proxy via stock still high relative to views
    rows = (
        db.query(Product)
        .filter(live_product(), Product.view_count >= 5)
        .order_by(Product.view_count.desc())
        .limit(50)
        .all()
    )
    return {
        "items": [
            {
                "id": p.id, "sku": p.sku, "name_fa": p.name_fa,
                "view_count": p.view_count, "stock": p.stock, "price_toman": p.price_toman,
                "note_fa": "بازدید بالا — تبدیل سفارش را در گزارش فروش سفارش‌ها ببینید",
            }
            for p in rows
        ],
    }


# ---- public view beacon + by-ids ----
@router.post("/products/{product_id}/view")
def track_view(product_id: int, db: Session = Depends(get_db), _: dict | None = Depends(optional_auth)):
    p = db.query(Product).filter(Product.id == product_id).first()
    if not p:
        raise HTTPException(404)
    p.view_count = int(p.view_count or 0) + 1
    today = date.today()
    ev = db.query(ProductViewEvent).filter(ProductViewEvent.product_id == product_id, ProductViewEvent.day == today).first()
    if not ev:
        ev = ProductViewEvent(product_id=product_id, day=today, views=0)
        db.add(ev)
    ev.views = int(ev.views or 0) + 1
    db.commit()
    return {"ok": True, "view_count": p.view_count}


@router.get("/products/batch")
def products_batch(ids: str = "", db: Session = Depends(get_db)):
    try:
        id_list = [int(x) for x in ids.split(",") if x.strip().isdigit()]
    except Exception:
        id_list = []
    if not id_list:
        return []
    rows = db.query(Product).filter(Product.id.in_(id_list), live_product()).all()
    by_id = {r.id: r for r in rows}
    return to_public_products([by_id[i] for i in id_list if i in by_id], db)


# ---- projects ----
class ProjectIn(BaseModel):
    slug: str
    title_fa: str
    summary_fa: str = ""
    body_fa: str = ""
    city_fa: str = ""
    is_published: bool = False
    sort_order: int = 0
    cover_path: str | None = None
    category_ids: list[int] | None = None
    subcategory_ids: list[int] | None = None


class ProjectImageIn(BaseModel):
    before_path: str
    after_path: str
    caption_fa: str = ""
    sort_order: int = 0


@router.get("/projects")
def public_projects(category_slug: str | None = None, subcategory_slug: str | None = None, db: Session = Depends(get_db)):
    q = db.query(Project).filter(Project.is_published.is_(True))
    if category_slug:
        cat = db.query(Category).filter(Category.slug == category_slug).first()
        if not cat:
            return []
        sub_ids = [s.id for s in db.query(Subcategory).filter(Subcategory.category_id == cat.id)]
        conds = [Project.id.in_(select(ProjectCategoryLink.project_id).where(ProjectCategoryLink.category_id == cat.id))]
        if sub_ids:
            conds.append(Project.id.in_(select(ProjectSubcategoryLink.project_id).where(ProjectSubcategoryLink.subcategory_id.in_(sub_ids))))
        q = q.filter(or_(*conds))
    if subcategory_slug:
        sub = db.query(Subcategory).filter(Subcategory.slug == subcategory_slug).first()
        if not sub:
            return []
        q = q.filter(Project.id.in_(select(ProjectSubcategoryLink.project_id).where(ProjectSubcategoryLink.subcategory_id == sub.id)))
    rows = q.order_by(Project.sort_order, Project.id.desc()).all()
    return [_project_out(r, db) for r in rows]


@router.get("/projects/{slug}")
def public_project(slug: str, db: Session = Depends(get_db)):
    r = db.query(Project).filter(Project.slug == slug, Project.is_published.is_(True)).first()
    if not r:
        # graceful placeholders if none
        raise HTTPException(404, "پروژه پیدا نشد")
    return _project_out(r, db)


def _project_out(r: Project, db: Session) -> dict:
    imgs = db.query(ProjectImage).filter(ProjectImage.project_id == r.id).order_by(ProjectImage.sort_order).all()
    return {
        "id": r.id, "slug": r.slug, "title_fa": r.title_fa, "summary_fa": r.summary_fa,
        "body_fa": r.body_fa, "city_fa": r.city_fa, "cover_path": r.cover_path,
        "is_published": r.is_published, "sort_order": r.sort_order,
        **project_links(db, r.id),
        "images": [
            {"id": i.id, "before_path": i.before_path, "after_path": i.after_path,
             "caption_fa": i.caption_fa, "sort_order": i.sort_order}
            for i in imgs
        ],
    }


@router.get("/admin/projects")
def admin_projects(db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    rows = db.query(Project).order_by(Project.sort_order, Project.id.desc()).all()
    return [_project_out(r, db) | {"is_published": r.is_published, "sort_order": r.sort_order} for r in rows]


@router.post("/admin/projects")
def admin_create_project(body: ProjectIn, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    if db.query(Project).filter(Project.slug == body.slug).first():
        raise HTTPException(400, "slug exists")
    r = Project(**body.model_dump(exclude={"category_ids", "subcategory_ids"}))
    db.add(r)
    db.flush()
    set_project_links(db, r.id, body.category_ids, body.subcategory_ids)
    _audit(db, admin, "create", "project", r.id, {}, body.model_dump(),
           ip=request.client.host if request.client else "")
    db.commit()
    return _project_out(r, db)


@router.patch("/admin/projects/{project_id}")
def admin_patch_project(project_id: int, body: ProjectIn, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    r = db.query(Project).filter(Project.id == project_id).first()
    if not r:
        raise HTTPException(404)
    for k, v in body.model_dump(exclude={"category_ids", "subcategory_ids"}, exclude_unset=True).items():
        setattr(r, k, v)
    set_project_links(db, r.id, body.category_ids, body.subcategory_ids)
    r.updated_at = _now()
    _audit(db, admin, "patch", "project", project_id, {}, body.model_dump(),
           ip=request.client.host if request.client else "")
    db.commit()
    return _project_out(r, db)


@router.post("/admin/projects/{project_id}/images")
def admin_add_project_image(project_id: int, body: ProjectImageIn, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    r = db.query(Project).filter(Project.id == project_id).first()
    if not r:
        raise HTTPException(404)
    img = ProjectImage(project_id=project_id, **body.model_dump())
    db.add(img)
    db.commit()
    db.refresh(img)
    return {"id": img.id, **body.model_dump()}


@router.post("/admin/projects/{project_id}/cover")
async def admin_project_cover(project_id: int, file: UploadFile = File(...), request: Request = None,
                              db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    r = db.query(Project).filter(Project.id == project_id).first()
    if not r:
        raise HTTPException(404)
    old = r.cover_path
    r.cover_path = await save_upload(file, f"project-{project_id}-cover-{uuid4().hex[:10]}")
    if old and old != r.cover_path:
        unlink_media(old)
    _audit(db, admin, "cover_upload", "project", project_id, {"cover_path": old}, {"cover_path": r.cover_path},
           ip=request.client.host if request and request.client else "")
    db.commit()
    return _project_out(r, db)


@router.post("/admin/projects/{project_id}/images/upload")
async def admin_upload_project_pair(
    project_id: int,
    before: UploadFile = File(...),
    after: UploadFile = File(...),
    caption_fa: str = Form(""),
    request: Request = None,
    db: Session = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    r = db.query(Project).filter(Project.id == project_id).first()
    if not r:
        raise HTTPException(404)
    n = db.query(ProjectImage).filter(ProjectImage.project_id == project_id).count()
    token = uuid4().hex[:10]
    before_path = await save_upload(before, f"project-{project_id}-b-{token}")
    after_path = await save_upload(after, f"project-{project_id}-a-{token}")
    img = ProjectImage(project_id=project_id, before_path=before_path, after_path=after_path,
                       caption_fa=(caption_fa or "").strip(), sort_order=n)
    db.add(img)
    _audit(db, admin, "image_upload", "project", project_id, {}, {"before": before_path, "after": after_path},
           ip=request.client.host if request and request.client else "")
    db.commit()
    db.refresh(img)
    return {"id": img.id, "before_path": img.before_path, "after_path": img.after_path,
            "caption_fa": img.caption_fa, "sort_order": img.sort_order}


@router.delete("/admin/projects/{project_id}/images/{image_id}")
def admin_delete_project_image(project_id: int, image_id: int, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    row = db.query(ProjectImage).filter(ProjectImage.id == image_id, ProjectImage.project_id == project_id).first()
    if not row:
        raise HTTPException(404)
    before_path, after_path = row.before_path, row.after_path
    db.delete(row)
    _audit(db, admin, "image_delete", "project", project_id, {"id": image_id}, {},
           ip=request.client.host if request.client else "")
    db.commit()
    unlink_media(before_path)
    unlink_media(after_path)
    return {"ok": True}


class ProjectReorderIn(BaseModel):
    image_ids: list[int]


@router.post("/admin/projects/{project_id}/images/reorder")
def admin_reorder_project_images(project_id: int, body: ProjectReorderIn, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    rows = {r.id: r for r in db.query(ProjectImage).filter(ProjectImage.project_id == project_id).all()}
    for i, iid in enumerate(body.image_ids):
        if iid in rows:
            rows[iid].sort_order = i
    db.commit()
    return {"ok": True}


@router.delete("/admin/projects/{project_id}")
def admin_delete_project(project_id: int, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    r = db.query(Project).filter(Project.id == project_id).first()
    if not r:
        raise HTTPException(404)
    imgs = db.query(ProjectImage).filter(ProjectImage.project_id == project_id).all()
    paths = [r.cover_path] + [i.before_path for i in imgs] + [i.after_path for i in imgs]
    db.delete(r)
    _audit(db, admin, "delete", "project", project_id, {}, {},
           ip=request.client.host if request.client else "")
    db.commit()
    for path in paths:
        unlink_media(path)
    return {"ok": True}


@router.post("/admin/projects/seed-placeholders")
def seed_placeholders(db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    """Idempotent demo projects with editable placeholder before/after."""
    placeholders = [
        ("villa-north", "ویلای شمال", "نورپردازی و کنترل اقلیم", "تهران"),
        ("apt-saadat", "آپارتمان سعادت‌آباد", "آینه هوشمند و امنیت", "تهران"),
    ]
    created = 0
    for slug, title, summary, city in placeholders:
        if db.query(Project).filter(Project.slug == slug).first():
            continue
        r = Project(
            slug=slug, title_fa=title, summary_fa=summary, body_fa=summary,
            city_fa=city, is_published=True, cover_path="/images/placeholders/cat-1.png",
        )
        db.add(r)
        db.flush()
        db.add(ProjectImage(
            project_id=r.id,
            before_path="/images/placeholders/product-demo.png",
            after_path="/images/placeholders/cat-1.png",
            caption_fa="نمونه قبل / بعد — قابل ویرایش",
            sort_order=0,
        ))
        created += 1
    db.commit()
    return {"ok": True, "created": created}



class StockAdjustIn(BaseModel):
    on_hand: int
    reason: str = "manual_adjust"
    note: str = ""


@router.get("/admin/products/{product_id}/inventory-ledger")
def admin_inventory_ledger(product_id: int, limit: int = 100, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    p = db.query(Product).filter(Product.id == product_id).first()
    if not p:
        raise HTTPException(404)
    return {"product": {"id": p.id, "sku": p.sku, "name_fa": p.name_fa, **product_stock_view(p)}, "items": get_backend().ledger(db, product_id, limit=limit)}


@router.post("/admin/products/{product_id}/stock-adjust")
def admin_stock_adjust(product_id: int, body: StockAdjustIn, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    p = db.query(Product).filter(Product.id == product_id).first()
    if not p:
        raise HTTPException(404)
    before = _product_dict(p)
    actor = int(admin["sub"]) if admin.get("sub") else None
    get_backend().set_on_hand(
        db, p.id, int(body.on_hand), reason=body.reason or REASON_MANUAL,
        actor_user_id=actor, note=body.note,
    )
    db.refresh(p)
    _audit(db, admin, "stock_adjust", "product", product_id, before, _product_dict(p),
           ip=request.client.host if request.client else "")
    db.commit()
    return _product_dict(p)
