"""Round 6: sections (categories) and subsections content API + product/project links.

Public:
  GET /sections                      → all active sections with visible subsections (+ counts)
  GET /sections/{slug}               → one section page payload (subs, products, projects)
  GET /sections/{slug}/{sub_slug}    → one subsection page payload
  GET /search/suggest?q=             → {products, sections}
Admin:
  GET   /admin/sections
  POST  /admin/sections/categories
  PATCH /admin/sections/categories/{id}
  PATCH /admin/sections/subcategories/{id}
  POST  /admin/sections/categories/{id}/subcategories
  POST  /admin/sections/categories/{id}/image | /admin/sections/subcategories/{id}/image
  POST  /admin/sections/reorder
  GET/PUT /admin/products/{id}/subcategories
"""
from __future__ import annotations

import json
import re
from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, joinedload

from app.db import get_db
from app.media import save_upload
from app.models import (
    AuditLog, Category, Product, ProductSubcategoryLink, Project,
    ProjectCategoryLink, ProjectSubcategoryLink, Subcategory,
)
from app.schemas import ProductOut
from app.public_stock import to_public_products
from app.wholesale import Channel, visible_product
from app.product_query import live_product, not_deleted
from app.security import require_admin

router = APIRouter(tags=["sections"])

CONSULT_TYPES = ("general", "product_inquiry", "wholesale", "vendor_lead", "smart_home", "bms", "hotel", "building", "smart_lock", "industrial", "solar")
PAGE_KINDS = ("products", "projects")
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")

# ---------- helpers ----------
def _jl(raw: str | None) -> list:
    try:
        v = json.loads(raw or "[]")
        return v if isinstance(v, list) else []
    except Exception:
        return []


def _clean_list(items: list | None, max_items: int = 12, max_len: int = 200) -> str:
    out = []
    for it in items or []:
        s = str(it or "").strip()
        if s:
            out.append(s[:max_len])
        if len(out) >= max_items:
            break
    return json.dumps(out, ensure_ascii=False)


def product_ids_in_subs(sub_ids: list[int]):
    """SELECT of product ids whose primary OR secondary subsection is in sub_ids."""
    linked = select(ProductSubcategoryLink.product_id).where(ProductSubcategoryLink.subcategory_id.in_(sub_ids))
    return or_(Product.subcategory_id.in_(sub_ids), Product.id.in_(linked))


def sub_ids_of_category(db: Session, category_id: int) -> list[int]:
    return [r[0] for r in db.query(Subcategory.id).filter(Subcategory.category_id == category_id).all()]


def linked_sub_ids(db: Session, product_id: int) -> list[int]:
    return [r[0] for r in db.query(ProductSubcategoryLink.subcategory_id)
            .filter(ProductSubcategoryLink.product_id == product_id).all()]


def _effective_consult(sub: Subcategory | None, cat: Category) -> str:
    if sub is not None and sub.consult_type:
        return sub.consult_type
    return cat.consult_type or "general"


def _sub_out(s: Subcategory, *, product_count: int | None = None) -> dict:
    d = {
        "id": s.id, "category_id": s.category_id, "slug": s.slug, "name_fa": s.name_fa,
        "tagline_fa": s.tagline_fa or "", "description_fa": s.description_fa or "",
        "image_path": s.image_path, "icon": s.icon or "",
        "applications": _jl(s.applications_json), "benefits": _jl(s.benefits_json),
        "consult_type": s.consult_type or "", "page_kind": s.page_kind or "products",
        "show_builder": bool(s.show_builder), "is_default": bool(s.is_default),
        "sort_order": s.sort_order, "is_active": bool(s.is_active),
    }
    if product_count is not None:
        d["product_count"] = product_count
    return d


def _cat_out(c: Category, subs: list[dict], *, product_count: int | None = None) -> dict:
    d = {
        "id": c.id, "slug": c.slug, "name_fa": c.name_fa, "tagline_fa": c.tagline_fa or "",
        "description_fa": c.description_fa or "", "image_path": c.image_path, "icon": c.icon or "",
        "applications": _jl(c.applications_json), "benefits": _jl(c.benefits_json),
        "consult_type": c.consult_type or "general", "sort_order": c.sort_order,
        "is_active": bool(c.is_active), "subcategories": subs,
        "has_subsections": any(not s["is_default"] for s in subs),
    }
    if product_count is not None:
        d["product_count"] = product_count
    return d


def _count_products(db: Session, sub_ids: list[int], mode: Channel = "retail", *, public: bool = True) -> int:
    if not sub_ids:
        return 0
    query = db.query(Product.id).filter(live_product(), product_ids_in_subs(sub_ids))
    return (query.filter(visible_product(mode)) if public else query).count()


def _products(db: Session, sub_ids: list[int], limit: int = 24, *, mode: Channel = "retail") -> list[Product]:
    if not sub_ids:
        return []
    return (
        db.query(Product)
        .filter(live_product(), product_ids_in_subs(sub_ids), visible_product(mode))
        .order_by(Product.avg_rating.desc(), Product.id.desc())
        .limit(limit)
        .all()
    )


def _projects_for(db: Session, *, category_id: int | None = None, sub_ids: list[int] | None = None, limit: int = 6) -> list[dict]:
    conds = []
    if category_id is not None:
        conds.append(Project.id.in_(select(ProjectCategoryLink.project_id).where(ProjectCategoryLink.category_id == category_id)))
    if sub_ids:
        conds.append(Project.id.in_(select(ProjectSubcategoryLink.project_id).where(ProjectSubcategoryLink.subcategory_id.in_(sub_ids))))
    if not conds:
        return []
    rows = (
        db.query(Project)
        .filter(Project.is_published.is_(True), or_(*conds))
        .order_by(Project.sort_order, Project.id.desc())
        .limit(limit)
        .all()
    )
    return [
        {"id": r.id, "slug": r.slug, "title_fa": r.title_fa, "summary_fa": r.summary_fa,
         "city_fa": r.city_fa, "cover_path": r.cover_path}
        for r in rows
    ]


def _active_cat(db: Session, slug: str) -> Category:
    c = (
        db.query(Category)
        .options(joinedload(Category.subcategories))
        .filter(Category.slug == slug, Category.is_active.is_(True))
        .first()
    )
    if not c:
        raise HTTPException(404, "بخش پیدا نشد")
    return c


def _visible_subs(c: Category) -> list[Subcategory]:
    return sorted([s for s in c.subcategories if s.is_active], key=lambda s: (s.sort_order, s.id))


# ---------- public ----------
@router.get("/sections")
def list_sections(db: Session = Depends(get_db), mode: Channel = "retail"):
    cats = (
        db.query(Category)
        .options(joinedload(Category.subcategories))
        .filter(Category.is_active.is_(True))
        .order_by(Category.sort_order, Category.id)
        .all()
    )
    out = []
    for c in cats:
        subs = _visible_subs(c)
        sub_dicts = [_sub_out(s, product_count=_count_products(db, [s.id], mode)) for s in subs]
        out.append(_cat_out(c, sub_dicts, product_count=_count_products(db, [s.id for s in subs], mode)))
    return out


@router.get("/sections/{slug}")
def get_section(slug: str, db: Session = Depends(get_db), mode: Channel = "retail"):
    c = _active_cat(db, slug)
    subs = _visible_subs(c)
    sub_ids = [s.id for s in subs]
    sub_dicts = [_sub_out(s, product_count=_count_products(db, [s.id], mode)) for s in subs]
    d = _cat_out(c, sub_dicts, product_count=_count_products(db, sub_ids, mode))
    d["products"] = to_public_products(_products(db, sub_ids, mode=mode), db, mode)
    d["projects"] = _projects_for(db, category_id=c.id, sub_ids=sub_ids)
    return d


@router.get("/sections/{slug}/{sub_slug}")
def get_subsection(slug: str, sub_slug: str, db: Session = Depends(get_db), mode: Channel = "retail"):
    c = _active_cat(db, slug)
    subs = _visible_subs(c)
    s = next((x for x in subs if x.slug == sub_slug and not x.is_default), None)
    if not s:
        raise HTTPException(404, "زیربخش پیدا نشد")
    d = _sub_out(s, product_count=_count_products(db, [s.id], mode))
    d["consult_type_effective"] = _effective_consult(s, c)
    d["section"] = {
        "id": c.id, "slug": c.slug, "name_fa": c.name_fa, "tagline_fa": c.tagline_fa or "",
        "icon": c.icon or "", "consult_type": c.consult_type or "general",
    }
    d["siblings"] = [
        {"slug": x.slug, "name_fa": x.name_fa, "icon": x.icon or "", "tagline_fa": x.tagline_fa or ""}
        for x in subs if not x.is_default
    ]
    d["products"] = to_public_products(_products(db, [s.id], mode=mode), db, mode)
    if s.page_kind == "projects":
        # "executed projects" subsection: everything linked to this section or this subsection
        d["projects"] = _projects_for(db, category_id=c.id, sub_ids=[x.id for x in subs], limit=24)
    else:
        d["projects"] = _projects_for(db, sub_ids=[s.id])
    return d


@router.get("/search/suggest")
def search_suggest(q: str = Query("", max_length=80), limit: int = 8, db: Session = Depends(get_db), mode: Channel = "retail"):
    q = (q or "").strip()
    if not q:
        return {"products": [], "sections": []}
    like = f"%{q}%"
    products = (
        db.query(Product)
        .filter(live_product(), visible_product(mode))
        .filter(or_(Product.name_fa.ilike(like), Product.sku.ilike(like), Product.description_fa.ilike(like)))
        .order_by(Product.id.desc())
        .limit(min(max(limit, 1), 20))
        .all()
    )
    sections = []
    for c in db.query(Category).options(joinedload(Category.subcategories)).filter(Category.is_active.is_(True)).order_by(Category.sort_order):
        if q.lower() in f"{c.name_fa} {c.tagline_fa} {c.slug}".lower():
            sections.append({"kind": "section", "name_fa": c.name_fa, "tagline_fa": c.tagline_fa or "",
                             "href": f"/category/{c.slug}", "icon": c.icon or ""})
        for s in _visible_subs(c):
            if s.is_default:
                continue
            if q.lower() in f"{s.name_fa} {s.tagline_fa} {s.slug}".lower():
                sections.append({"kind": "subsection", "name_fa": s.name_fa, "tagline_fa": s.tagline_fa or "",
                                 "parent_fa": c.name_fa, "href": f"/category/{c.slug}/{s.slug}", "icon": s.icon or ""})
    return {"products": to_public_products(products, db, mode), "sections": sections[:6]}


# ---------- admin ----------
class SectionPatch(BaseModel):
    name_fa: str | None = Field(default=None, min_length=1, max_length=255)
    slug: str | None = None
    tagline_fa: str | None = Field(default=None, max_length=255)
    description_fa: str | None = Field(default=None, max_length=8000)
    image_path: str | None = Field(default=None, max_length=512)
    icon: str | None = Field(default=None, max_length=32)
    applications: list[str] | None = None
    benefits: list[str] | None = None
    consult_type: str | None = None
    sort_order: int | None = None
    is_active: bool | None = None


class SubsectionPatch(SectionPatch):
    page_kind: str | None = None
    show_builder: bool | None = None


class SubsectionCreate(BaseModel):
    slug: str
    name_fa: str = Field(min_length=1, max_length=255)
    tagline_fa: str = ""
    consult_type: str = ""
    page_kind: str = "products"


class SectionCreate(BaseModel):
    slug: str
    name_fa: str = Field(min_length=1, max_length=255)
    tagline_fa: str = ""
    consult_type: str = "general"
    icon: str = ""


class ReorderIn(BaseModel):
    kind: str  # category|subcategory
    ids: list[int]


class ProductLinksIn(BaseModel):
    subcategory_ids: list[int] = Field(default_factory=list)


def _audit(db: Session, admin: dict, action: str, entity_type: str, entity_id, before=None, after=None, request: Request | None = None):
    db.add(AuditLog(
        actor_user_id=int(admin.get("sub")) if admin.get("sub") else None,
        actor_email=str(admin.get("email") or admin.get("role") or ""),
        action=action, entity_type=entity_type, entity_id=str(entity_id),
        before_json=json.dumps(before or {}, ensure_ascii=False, default=str),
        after_json=json.dumps(after or {}, ensure_ascii=False, default=str),
        ip=(request.client.host if request and request.client else ""),
    ))


def _apply_patch(row, body: SectionPatch, db: Session, model) -> dict:
    data = body.model_dump(exclude_unset=True)
    if "slug" in data and data["slug"] is not None:
        slug = data["slug"].strip().lower()
        if not SLUG_RE.match(slug):
            raise HTTPException(422, "اسلاگ فقط حروف کوچک انگلیسی، عدد و خط تیره")
        clash = db.query(model).filter(model.slug == slug, model.id != row.id).first()
        if clash:
            raise HTTPException(400, "این اسلاگ قبلاً استفاده شده است")
        data["slug"] = slug
    if "consult_type" in data and data["consult_type"] is not None:
        ct = data["consult_type"]
        allowed = CONSULT_TYPES + (("",) if model is Subcategory else ())
        if ct not in allowed:
            raise HTTPException(422, "نوع مشاوره نامعتبر است")
    if "page_kind" in data and data["page_kind"] not in PAGE_KINDS:
        raise HTTPException(422, "نوع صفحه نامعتبر است")
    if "applications" in data:
        data["applications_json"] = _clean_list(data.pop("applications"))
    if "benefits" in data:
        data["benefits_json"] = _clean_list(data.pop("benefits"))
    for k in ("name_fa", "tagline_fa", "description_fa", "icon"):
        if k in data and isinstance(data[k], str):
            data[k] = data[k].strip()
    if "image_path" in data and data["image_path"] is not None:
        ip = data["image_path"].strip()
        if ip and not (ip.startswith("/media/") or ip.startswith("/images/")):
            raise HTTPException(422, "مسیر تصویر باید با /media/ یا /images/ شروع شود")
        data["image_path"] = ip or None
    before = {k: getattr(row, k, None) for k in data}
    for k, v in data.items():
        if v is None and k not in ("image_path",):
            continue
        setattr(row, k, v)
    return before


def _admin_tree(db: Session) -> list[dict]:
    cats = db.query(Category).options(joinedload(Category.subcategories)).order_by(Category.sort_order, Category.id).all()
    out = []
    for c in cats:
        subs = sorted(c.subcategories, key=lambda s: (s.sort_order, s.id))
        sub_dicts = [_sub_out(s, product_count=_count_products(db, [s.id], public=False)) for s in subs]
        out.append(_cat_out(c, sub_dicts, product_count=_count_products(db, [s.id for s in subs], public=False)))
    return out


@router.get("/admin/sections")
def admin_sections(db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    return {"sections": _admin_tree(db), "consult_types": list(CONSULT_TYPES), "page_kinds": list(PAGE_KINDS)}


@router.post("/admin/sections/categories")
def admin_create_section(body: SectionCreate, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    slug = body.slug.strip().lower()
    if not SLUG_RE.match(slug):
        raise HTTPException(422, "اسلاگ فقط حروف کوچک انگلیسی، عدد و خط تیره")
    if db.query(Category).filter(Category.slug == slug).first():
        raise HTTPException(400, "این اسلاگ قبلاً استفاده شده است")
    if body.consult_type not in CONSULT_TYPES:
        raise HTTPException(422, "نوع مشاوره نامعتبر است")
    last = db.query(Category.sort_order).order_by(Category.sort_order.desc()).first()
    last_order = last[0] if last else 0
    name = body.name_fa.strip()
    c = Category(
        slug=slug, name_fa=name, tagline_fa=(body.tagline_fa or "").strip(),
        consult_type=body.consult_type, icon=(body.icon or "").strip()[:32],
        sort_order=last_order + 1, is_active=True, is_demo=False,
    )
    db.add(c)
    db.flush()
    default_slug = f"{slug}-default"
    if db.query(Subcategory).filter(Subcategory.slug == default_slug).first():
        default_slug = f"{slug}-default-{c.id}"
    s = Subcategory(
        category_id=c.id, slug=default_slug, name_fa=name,
        is_default=True, is_active=True, is_demo=False, sort_order=0,
        consult_type="", page_kind="products",
    )
    db.add(s)
    db.flush()
    _audit(db, admin, "create", "section", c.id, {}, body.model_dump(), request)
    db.commit()
    db.refresh(c)
    # reload with subs for the response payload
    c = db.query(Category).options(joinedload(Category.subcategories)).filter(Category.id == c.id).first()
    subs = sorted(c.subcategories, key=lambda x: (x.sort_order, x.id))
    return _cat_out(c, [_sub_out(x) for x in subs])


@router.patch("/admin/sections/categories/{cat_id}")
def admin_patch_section(cat_id: int, body: SectionPatch, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    c = db.query(Category).filter(Category.id == cat_id).first()
    if not c:
        raise HTTPException(404)
    before = _apply_patch(c, body, db, Category)
    _audit(db, admin, "patch", "section", cat_id, before, body.model_dump(exclude_unset=True), request)
    db.commit()
    return {"ok": True}


@router.patch("/admin/sections/subcategories/{sub_id}")
def admin_patch_subsection(sub_id: int, body: SubsectionPatch, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    s = db.query(Subcategory).filter(Subcategory.id == sub_id).first()
    if not s:
        raise HTTPException(404)
    before = _apply_patch(s, body, db, Subcategory)
    _audit(db, admin, "patch", "subsection", sub_id, before, body.model_dump(exclude_unset=True), request)
    db.commit()
    return {"ok": True}


@router.post("/admin/sections/categories/{cat_id}/subcategories")
def admin_create_subsection(cat_id: int, body: SubsectionCreate, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    c = db.query(Category).filter(Category.id == cat_id).first()
    if not c:
        raise HTTPException(404)
    slug = body.slug.strip().lower()
    if not SLUG_RE.match(slug):
        raise HTTPException(422, "اسلاگ فقط حروف کوچک انگلیسی، عدد و خط تیره")
    if db.query(Subcategory).filter(Subcategory.slug == slug).first():
        raise HTTPException(400, "این اسلاگ قبلاً استفاده شده است")
    if body.consult_type not in CONSULT_TYPES + ("",):
        raise HTTPException(422, "نوع مشاوره نامعتبر است")
    if body.page_kind not in PAGE_KINDS:
        raise HTTPException(422, "نوع صفحه نامعتبر است")
    last = max([s.sort_order for s in c.subcategories] or [0])
    s = Subcategory(category_id=c.id, slug=slug, name_fa=body.name_fa.strip(), tagline_fa=body.tagline_fa.strip(),
                    consult_type=body.consult_type, page_kind=body.page_kind, sort_order=last + 1, is_demo=False)
    db.add(s)
    db.flush()
    _audit(db, admin, "create", "subsection", s.id, {}, body.model_dump(), request)
    db.commit()
    return _sub_out(s)


async def _save_image(file: UploadFile, stem: str) -> str:
    return await save_upload(file, stem)


@router.post("/admin/sections/categories/{cat_id}/image")
async def admin_section_image(cat_id: int, request: Request, file: UploadFile = File(...), db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    c = db.query(Category).filter(Category.id == cat_id).first()
    if not c:
        raise HTTPException(404)
    c.image_path = await _save_image(file, f"section-{c.id}")
    _audit(db, admin, "image", "section", cat_id, {}, {"image_path": c.image_path}, request)
    db.commit()
    return {"ok": True, "image_path": c.image_path}


@router.post("/admin/sections/subcategories/{sub_id}/image")
async def admin_subsection_image(sub_id: int, request: Request, file: UploadFile = File(...), db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    s = db.query(Subcategory).filter(Subcategory.id == sub_id).first()
    if not s:
        raise HTTPException(404)
    s.image_path = await _save_image(file, f"subsection-{s.id}")
    _audit(db, admin, "image", "subsection", sub_id, {}, {"image_path": s.image_path}, request)
    db.commit()
    return {"ok": True, "image_path": s.image_path}


@router.post("/admin/sections/reorder")
def admin_reorder(body: ReorderIn, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    model = {"category": Category, "subcategory": Subcategory}.get(body.kind)
    if model is None:
        raise HTTPException(422, "kind باید category یا subcategory باشد")
    rows = {r.id: r for r in db.query(model).filter(model.id.in_(body.ids)).all()}
    if len(rows) != len(set(body.ids)):
        raise HTTPException(404, "شناسهٔ نامعتبر")
    if model is Subcategory and len({r.category_id for r in rows.values()}) > 1:
        raise HTTPException(422, "زیربخش‌ها باید از یک بخش باشند")
    for i, rid in enumerate(body.ids, start=1):
        rows[rid].sort_order = i
    _audit(db, admin, "reorder", body.kind, ",".join(map(str, body.ids)), {}, {"ids": body.ids}, request)
    db.commit()
    return {"ok": True}


@router.get("/admin/products/{product_id}/subcategories")
def admin_product_links(product_id: int, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    p = db.query(Product).filter(Product.id == product_id).first()
    if not p:
        raise HTTPException(404)
    return {"primary_subcategory_id": p.subcategory_id, "subcategory_ids": linked_sub_ids(db, product_id)}


@router.put("/admin/products/{product_id}/subcategories")
def admin_put_product_links(product_id: int, body: ProductLinksIn, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    p = db.query(Product).filter(Product.id == product_id).first()
    if not p:
        raise HTTPException(404)
    wanted = sorted({int(i) for i in body.subcategory_ids if int(i) != (p.subcategory_id or 0)})
    if len(wanted) > 12:
        raise HTTPException(422, "حداکثر ۱۲ زیربخش اضافه")
    if wanted:
        found = {r[0] for r in db.query(Subcategory.id).filter(Subcategory.id.in_(wanted)).all()}
        missing = [i for i in wanted if i not in found]
        if missing:
            raise HTTPException(404, f"زیربخش نامعتبر: {missing}")
    before = linked_sub_ids(db, product_id)
    db.query(ProductSubcategoryLink).filter(ProductSubcategoryLink.product_id == product_id).delete()
    for sid in wanted:
        db.add(ProductSubcategoryLink(product_id=product_id, subcategory_id=sid))
    _audit(db, admin, "links", "product", product_id, {"subcategory_ids": before}, {"subcategory_ids": wanted}, request)
    db.commit()
    return {"ok": True, "primary_subcategory_id": p.subcategory_id, "subcategory_ids": wanted}


class SectionDeleteIn(BaseModel):
    reassign_to: int | None = None


def _live_products_in_subs(db: Session, sub_ids: list[int]) -> list[Product]:
    if not sub_ids:
        return []
    return db.query(Product).filter(not_deleted(), product_ids_in_subs(sub_ids)).all()


def _reassign_products(db: Session, from_ids: list[int], to_id: int) -> int:
    target = db.query(Subcategory).filter(Subcategory.id == to_id).first()
    if not target:
        raise HTTPException(404, "زیربخش مقصد پیدا نشد")
    if target.id in from_ids:
        raise HTTPException(422, "مقصد نمی‌تواند زیربخش در حال حذف باشد")
    rows = _live_products_in_subs(db, from_ids)
    moved = db.query(Product).filter(Product.subcategory_id.in_(from_ids)).update(
        {Product.subcategory_id: to_id}, synchronize_session="fetch"
    )
    db.query(ProductSubcategoryLink).filter(ProductSubcategoryLink.subcategory_id.in_(from_ids)).delete(synchronize_session=False)
    db.flush()
    return max(len(rows), int(moved or 0))


@router.get("/admin/sections/categories/{cat_id}/usage")
def admin_section_usage(cat_id: int, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    c = db.query(Category).filter(Category.id == cat_id).first()
    if not c:
        raise HTTPException(404)
    ids = sub_ids_of_category(db, cat_id)
    return {"product_count": len(_live_products_in_subs(db, ids)), "subcategory_ids": ids}


@router.delete("/admin/sections/categories/{cat_id}")
def admin_delete_section(cat_id: int, reassign_to: int | None = Query(default=None), request: Request = None, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    c = db.query(Category).filter(Category.id == cat_id).first()
    if not c:
        raise HTTPException(404)
    ids = sub_ids_of_category(db, cat_id)
    products = _live_products_in_subs(db, ids)
    if products and not reassign_to:
        raise HTTPException(409, f"این بخش {len(products)} محصول دارد؛ ابتدا زیربخش مقصد را مشخص کنید")
    moved = 0
    if products and reassign_to:
        moved = _reassign_products(db, ids, reassign_to)
    _audit(db, admin, "delete", "section", cat_id, {"slug": c.slug, "moved": moved}, {}, request)
    db.delete(c)
    db.commit()
    return {"ok": True, "moved": moved}


@router.delete("/admin/sections/subcategories/{sub_id}")
def admin_delete_subsection(sub_id: int, reassign_to: int | None = Query(default=None), request: Request = None, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    s = db.query(Subcategory).filter(Subcategory.id == sub_id).first()
    if not s:
        raise HTTPException(404)
    siblings = db.query(Subcategory).filter(Subcategory.category_id == s.category_id, Subcategory.id != s.id).all()
    if s.is_default and not siblings:
        raise HTTPException(422, "زیربخش پیش‌فرض تنها را نمی‌توان حذف کرد؛ کل بخش را حذف کنید")
    products = _live_products_in_subs(db, [s.id])
    if products and not reassign_to:
        default = next((x for x in siblings if x.is_default), siblings[0] if siblings else None)
        if default is None:
            raise HTTPException(409, f"این زیربخش {len(products)} محصول دارد؛ زیربخش مقصد را مشخص کنید")
        reassign_to = default.id
    moved = 0
    if products and reassign_to:
        moved = _reassign_products(db, [s.id], reassign_to)
    _audit(db, admin, "delete", "subsection", sub_id, {"slug": s.slug, "moved": moved}, {}, request)
    db.delete(s)
    db.commit()
    return {"ok": True, "moved": moved}


def set_project_links(db: Session, project_id: int, category_ids: list[int] | None, subcategory_ids: list[int] | None) -> None:
    if category_ids is not None:
        ids = sorted({int(i) for i in category_ids})
        if ids and db.query(Category.id).filter(Category.id.in_(ids)).count() != len(ids):
            raise HTTPException(404, "بخش نامعتبر")
        db.query(ProjectCategoryLink).filter(ProjectCategoryLink.project_id == project_id).delete()
        for i in ids:
            db.add(ProjectCategoryLink(project_id=project_id, category_id=i))
    if subcategory_ids is not None:
        ids = sorted({int(i) for i in subcategory_ids})
        if ids and db.query(Subcategory.id).filter(Subcategory.id.in_(ids)).count() != len(ids):
            raise HTTPException(404, "زیربخش نامعتبر")
        db.query(ProjectSubcategoryLink).filter(ProjectSubcategoryLink.project_id == project_id).delete()
        for i in ids:
            db.add(ProjectSubcategoryLink(project_id=project_id, subcategory_id=i))


def project_links(db: Session, project_id: int) -> dict:
    cats = [r[0] for r in db.query(ProjectCategoryLink.category_id).filter(ProjectCategoryLink.project_id == project_id).all()]
    subs = [r[0] for r in db.query(ProjectSubcategoryLink.subcategory_id).filter(ProjectSubcategoryLink.project_id == project_id).all()]
    sections = []
    if cats:
        for c in db.query(Category).filter(Category.id.in_(cats)).order_by(Category.sort_order):
            sections.append({"name_fa": c.name_fa, "href": f"/category/{c.slug}"})
    if subs:
        for s in db.query(Subcategory).options(joinedload(Subcategory.category)).filter(Subcategory.id.in_(subs)).order_by(Subcategory.sort_order):
            if s.category is not None:
                sections.append({"name_fa": s.name_fa, "href": f"/category/{s.category.slug}/{s.slug}"})
    return {"category_ids": cats, "subcategory_ids": subs, "sections": sections}
