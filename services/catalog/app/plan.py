"""Product types, typed spec schema, facets, requires relation, kits and articles (013).

Public:  /product-types, /spec-schema, /products/facets, /compare, /kits, /articles, /articles/{slug}
Admin:   /admin/spec-schema, /admin/product-types(+fields, order), /admin/type-fields/{id},
         /admin/products/{id}/requires, /admin/products/{id}/spec-check,
         /admin/kits, /admin/articles (+cover upload)
"""
from __future__ import annotations

import json
import re
from uuid import uuid4
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.hookah_builder.models import FitInterface, FitInterfaceValue
from app.wholesale import Channel, visible_product
from app.db import get_db
from app.models import (
    Article, ArticleProduct, AuditLog, Author, Category, Kit, Product, ProductRequirement,
    ProductType, ProductTypeField, Subcategory,
)
from app.product_content import (
    COMMON, FIELD_KINDS, LIVE_OPTION_FIELDS, field_options, fields_for, is_empty, parse_content, spec_rows, _jl,
)
from app.blog import (
    blocks_from_text, clean_blocks, plain_text as blog_plain_text, reading_minutes as blog_reading_minutes,
    toc as blog_toc, normalize_tag, normalize_tags, rank_related, tag_slug,
)
from app.product_query import live_product, not_deleted
from app.security import require_admin
from app.authors import byline

router = APIRouter(tags=["plan"])

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,126}$")
KIT_KINDS = ("kit", "room")
ARTICLE_STATUSES = ("draft", "scheduled", "published")


def _now():
    return datetime.now(timezone.utc)


def _audit(db: Session, admin: dict, action: str, entity_type: str, entity_id, after=None, request: Request | None = None):
    db.add(AuditLog(
        actor_user_id=int(admin.get("sub")) if admin.get("sub") else None,
        actor_email=str(admin.get("email") or admin.get("role") or ""),
        action=action, entity_type=entity_type, entity_id=str(entity_id),
        before_json="{}", after_json=json.dumps(after or {}, ensure_ascii=False, default=str),
        ip=(request.client.host if request and request.client else ""),
    ))


def _slug(v: str) -> str:
    s = (v or "").strip().lower()
    if not SLUG_RE.match(s):
        raise HTTPException(422, "اسلاگ فقط حروف انگلیسی کوچک، عدد و خط تیره")
    return s


def _gangs_of(p: Product) -> str:
    specs = _jl(p.specs_json, {})
    return str(specs.get("gangs") or "").strip()


def _card(p: Product) -> dict:
    """Minimal product card payload (no stock numbers)."""
    return {
        "id": p.id, "sku": p.sku, "slug": p.slug, "name_fa": p.name_fa, "image_path": p.image_path,
        "price_toman": p.price_toman, "price_on_request": bool(p.price_on_request),
        "product_type": p.product_type or "",
    }


def _type_labels(db: Session) -> dict[str, str]:
    return {t.key: t.label_fa for t in db.query(ProductType).all()}


# --- public: types / schema / facets ------------------------------------------

def _type_out(t: ProductType) -> dict:
    return {"key": t.key, "label_fa": t.label_fa, "category_id": t.category_id, "description_fa": t.description_fa or "",
            "is_key_family": bool(t.is_key_family), "is_active": bool(t.is_active), "sort_order": t.sort_order}


@router.get("/product-types")
def list_product_types(db: Session = Depends(get_db)):
    rows = db.query(ProductType).filter(ProductType.is_active == True).order_by(ProductType.sort_order, ProductType.id).all()  # noqa: E712
    return [_type_out(t) for t in rows]


def _field_out(db: Session, f: ProductTypeField) -> dict:
    options = _fit_enum_options(db, f.key) if f.kind == "enum" else None
    return {"id": f.id, "type_key": f.type_key, "key": f.key, "label_fa": f.label_fa, "kind": f.kind or "text",
            "unit": f.unit or "", "options": options if options is not None else field_options(db, f), "live_options": f.key in LIVE_OPTION_FIELDS,
            "group_fa": f.group_fa or "", "help_fa": f.help_fa or "", "filterable": bool(f.filterable),
            "comparable": bool(f.comparable), "aliases": _jl(f.aliases_json, []), "sort_order": f.sort_order}


def _fit_enum_options(db: Session, field_key: str) -> list[dict] | None:
    """Use the builder's fit vocabulary as the source of truth for matching enum specs."""
    interface = db.query(FitInterface).filter(FitInterface.key == field_key).first()
    if interface is None or interface.kind != "enum":
        return None
    return [
        {"value": row.code, "label": row.label_fa or row.code}
        for row in db.query(FitInterfaceValue).filter(
            FitInterfaceValue.interface_id == interface.id,
            FitInterfaceValue.is_active.is_(True),
        ).order_by(FitInterfaceValue.sort_order, FitInterfaceValue.id)
    ]


@router.get("/spec-schema")
def spec_schema(product_type: str = "", db: Session = Depends(get_db)):
    """Fields the product form / storefront use for one type (common fields included)."""
    return [_field_out(db, f) for f in fields_for(db, product_type)]


def filtered_product_query(db: Session, *, category_slug=None, subcategory_slug=None, q=None):
    from app.sections import product_ids_in_subs, sub_ids_of_category
    query = db.query(Product).filter(live_product())
    if subcategory_slug:
        sub = db.query(Subcategory).filter(Subcategory.slug == subcategory_slug).first()
        query = query.filter(product_ids_in_subs([sub.id if sub else -1]))
    if category_slug:
        cat = db.query(Category).filter(Category.slug == category_slug).first()
        sub_ids = sub_ids_of_category(db, cat.id) if cat else []
        query = query.filter(product_ids_in_subs(sub_ids or [-1]))
    if q:
        like = f"%{q.strip()}%"
        query = query.filter((Product.name_fa.ilike(like)) | (Product.sku.ilike(like)) | (Product.description_fa.ilike(like)))
    return query


def _values_of(p: Product, key: str) -> list[str]:
    v = _jl(p.specs_json, {}).get(key)
    if is_empty(v):
        return []
    if isinstance(v, bool):
        return ["1" if v else "0"]
    if isinstance(v, list):
        return [str(x).strip() for x in v if str(x).strip()]
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return [str(v).strip()]


def _num_key(s: str):
    try:
        return (0, float(s), s)
    except ValueError:
        return (1, 0.0, s)


def _category_type_keys(db: Session, category_slug: str | None, subcategory_slug: str | None) -> list[str]:
    cat_id = None
    if subcategory_slug:
        sub = db.query(Subcategory).filter(Subcategory.slug == subcategory_slug).first()
        cat_id = sub.category_id if sub else None
    elif category_slug:
        cat = db.query(Category).filter(Category.slug == category_slug).first()
        cat_id = cat.id if cat else None
    if not cat_id:
        return []
    rows = (db.query(ProductType).filter(ProductType.category_id == cat_id, ProductType.is_active == True)  # noqa: E712
            .order_by(ProductType.sort_order, ProductType.id).all())
    return [t.key for t in rows]


def _in_range(values: list[str], spec: str) -> bool:
    lo, _, hi = spec.partition("..")
    for v in values:
        try:
            x = float(v)
        except ValueError:
            continue
        if (not lo or x >= float(lo)) and (not hi or x <= float(hi)):
            return True
    return False


@router.get("/products/facets")
def product_facets(
    category_slug: str | None = None, subcategory_slug: str | None = None, q: str | None = None,
    product_type: str | None = None, db: Session = Depends(get_db), mode: Channel = "retail",
):
    """Filter options for the current listing, built from the typed schema: product types (key families)
    plus every filterable field that has at least two distinct filled values here. Empty -> hidden."""
    rows = filtered_product_query(db, category_slug=category_slug, subcategory_slug=subcategory_slug, q=q).filter(visible_product(mode)).limit(500).all()
    types = {t.key: t for t in db.query(ProductType).all()}
    tcount: dict[str, int] = {}
    for p in rows:
        if p.product_type:
            tcount[p.product_type] = tcount.get(p.product_type, 0) + 1
    wanted = [x for x in (product_type or "").split(",") if x]
    scope = [p for p in rows if not wanted or (p.product_type or "") in wanted]
    type_keys = sorted({p.product_type for p in scope if p.product_type})
    # Category attribute schema: product types bound to the selected category (product_types.category_id)
    # always contribute their filterable fields, so a category shows its filters even before it has products.
    cat_types = _category_type_keys(db, category_slug, subcategory_slug)
    schema_keys = [k for k in cat_types if not wanted or k in wanted]
    fields: dict[str, ProductTypeField] = {}
    for tk in [COMMON] + type_keys + schema_keys:
        for f in db.query(ProductTypeField).filter(ProductTypeField.type_key == tk, ProductTypeField.filterable == True).all():  # noqa: E712
            fields.setdefault(f.key, f)
    facets = []
    for key, f in sorted(fields.items(), key=lambda kv: (kv[1].sort_order, kv[1].id)):
        counts: dict[str, int] = {}
        for p in scope:
            for v in set(_values_of(p, key)):
                counts[v] = counts.get(v, 0) + 1
        from_schema = bool(cat_types) and (f.type_key == COMMON or f.type_key in schema_keys)
        if len(counts) < 2 and not from_schema:
            continue
        labels = {o["value"]: o["label"] for o in field_options(db, f)}
        order = [o["value"] for o in field_options(db, f)]
        if f.kind == "bool":
            labels = {"1": "دارد", "0": "ندارد"}
            order = ["1", "0"]
        vocab = order if from_schema and f.kind in ("enum", "multi", "bool") else []
        vals = sorted(set(counts) | set(vocab), key=lambda v: (order.index(v) if v in order else 999, _num_key(v)))
        nums = [float(v) for v in counts if _num_key(v)[0] == 0]
        facets.append({"key": key, "label_fa": f.label_fa, "kind": f.kind, "unit": f.unit or "",
                       "range": ({"min": min(nums), "max": max(nums)} if nums else {"min": None, "max": None}) if f.kind == "number" else None,
                       "options": [{"value": v, "label_fa": labels.get(v, v), "count": counts.get(v, 0)} for v in vals]})
    for k in cat_types:
        tcount.setdefault(k, 0)
    out_types = sorted(
        [{"key": k, "label_fa": types[k].label_fa if k in types else k, "count": n,
          "is_key_family": bool(types[k].is_key_family) if k in types else False,
          "sort_order": types[k].sort_order if k in types else 999} for k, n in tcount.items()],
        key=lambda x: (x["sort_order"], x["key"]),
    )
    gangs = next((x for x in facets if x["key"] == "gangs"), None)
    return {"types": out_types if len(out_types) > 1 else [], "facets": facets,
            "schema_scoped": bool(cat_types),
            # legacy shape kept for the current storefront chips
            "gangs": gangs["options"] if gangs else []}


def apply_spec_filters(rows: list[Product], product_type: str | None, spec_filters: dict[str, list[str]]) -> list[Product]:
    types = [x for x in (product_type or "").split(",") if x]
    if types:
        rows = [p for p in rows if (p.product_type or "") in types]
    for key, wanted in spec_filters.items():
        if not wanted:
            continue
        ranges = [w for w in wanted if ".." in w]
        ws = set(w for w in wanted if ".." not in w)
        rows = [p for p in rows
                if (ws & set(_values_of(p, key))) or any(_in_range(_values_of(p, key), r) for r in ranges)]
    return rows


def spec_filters_from_query(params) -> dict[str, list[str]]:
    """?spec.gangs=1,2&spec.colors=سفید  (and legacy ?gangs=)"""
    out: dict[str, list[str]] = {}
    for k, v in params.multi_items():
        if k.startswith("spec.") and re.match(r"^[a-z][a-z0-9_]{0,63}$", k[5:]):
            out.setdefault(k[5:], []).extend(x for x in str(v).split(",") if x)
    if params.get("gangs"):
        out.setdefault("gangs", []).extend(x for x in params["gangs"].split(",") if x)
    return out


def apply_type_gang_filters(rows: list[Product], product_type: str | None, gangs: str | None) -> list[Product]:
    return apply_spec_filters(rows, product_type, {"gangs": [x for x in (gangs or "").split(",") if x]})


@router.get("/compare")
def compare_products(ids: str = Query(..., max_length=200), db: Session = Depends(get_db)):
    """Aligned comparison: comparable schema fields in order; rows where every product is empty are dropped."""
    want = [int(x) for x in ids.split(",") if x.strip().isdigit()][:4]
    by_id = {p.id: p for p in db.query(Product).filter(Product.id.in_(want or [-1]), live_product()).all()}
    prods = [by_id[i] for i in want if i in by_id]
    labels = _type_labels(db)
    cols = [{**_card(p), "product_type_label": labels.get(p.product_type or "", "")} for p in prods]
    rows: list[dict] = []
    seen: set[str] = set()
    per = []
    for p in prods:
        fs = fields_for(db, p.product_type or "")
        per.append({r["key"]: r for r in spec_rows(db, p, fs)})
        for f in fs:
            if f.comparable and f.key not in seen and f.key not in LIVE_OPTION_FIELDS:
                seen.add(f.key)
                rows.append({"key": f.key, "label": f.label_fa, "unit": f.unit or "", "group": f.group_fa or ""})
    out_rows = []
    for r in rows:
        vals = [(m.get(r["key"]) or {}).get("value", "") for m in per]
        if any(vals):
            out_rows.append({**r, "values": vals})
    if any(t["product_type_label"] for t in cols):
        out_rows.insert(0, {"key": "_type", "label": "نوع محصول", "unit": "", "group": "", "values": [c["product_type_label"] for c in cols]})
    return {"products": cols, "rows": out_rows}


# --- public: single product enrichment -----------------------------------------

def requires_of(db: Session, product_id: int, live_only: bool = True) -> list[dict]:
    links = (db.query(ProductRequirement).filter(ProductRequirement.product_id == product_id)
             .order_by(ProductRequirement.sort_order).all())
    if not links:
        return []
    q = db.query(Product).filter(Product.id.in_([l.required_product_id for l in links]))
    q = q.filter(live_product()) if live_only else q.filter(not_deleted())
    by_id = {p.id: p for p in q.all()}
    out = []
    for l in links:
        p = by_id.get(l.required_product_id)
        if p:
            out.append({**_card(p), "note_fa": l.note_fa or ""})
    return out


def articles_for_product(db: Session, product_id: int) -> list[dict]:
    ids = [r.article_id for r in db.query(ArticleProduct).filter(ArticleProduct.product_id == product_id)]
    if not ids:
        return []
    rows = (_public_filter(db.query(Article)).filter(Article.id.in_(ids))
            .order_by(Article.sort_order, Article.id.desc()).limit(6).all())
    return [{"slug": a.slug, "title_fa": a.title_fa, "excerpt_fa": a.excerpt_fa, "cover_path": a.cover_path} for a in rows]


def enrich_public_product(db: Session, p: Product, data: dict) -> dict:
    data["content"] = parse_content(p.content_json)
    data["spec_rows"] = spec_rows(db, p)
    data["product_type_label"] = _type_labels(db).get(p.product_type or "", "") if p.product_type else ""
    data["requires"] = requires_of(db, p.id)
    data["articles"] = articles_for_product(db, p.id)
    return data


# --- admin: product types & their fields (schema manager) -------------------------

class ProductTypeIn(BaseModel):
    key: str
    label_fa: str
    category_id: int | None = None
    description_fa: str = ""
    is_key_family: bool = False
    is_active: bool = True
    sort_order: int = 0


@router.get("/admin/spec-schema")
def admin_spec_schema(db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    """Everything the schema manager needs: types (+product counts) and fields per type ("_common" first)."""
    counts: dict[str, int] = {}
    for (t,) in db.query(Product.product_type).filter(not_deleted()).all():
        counts[t or ""] = counts.get(t or "", 0) + 1
    types = [{**_type_out(t), "product_count": counts.get(t.key, 0)}
             for t in db.query(ProductType).order_by(ProductType.sort_order, ProductType.id).all()]
    fields: dict[str, list] = {}
    for f in db.query(ProductTypeField).order_by(ProductTypeField.sort_order, ProductTypeField.id).all():
        fields.setdefault(f.type_key, []).append(_field_out(db, f))
    return {"types": types, "fields": fields, "kinds": list(FIELD_KINDS), "common_key": COMMON,
            "untyped_products": counts.get("", 0)}


@router.get("/admin/product-types")
def admin_product_types(db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    return admin_spec_schema(db, _)["types"]


def _apply_type(t: ProductType, body: ProductTypeIn):
    t.label_fa = body.label_fa.strip()[:128] or t.key
    t.category_id = body.category_id
    t.description_fa = (body.description_fa or "").strip()[:2000]
    t.is_key_family = body.is_key_family
    t.is_active = body.is_active
    t.sort_order = body.sort_order


@router.post("/admin/product-types")
def admin_create_type(body: ProductTypeIn, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    key = _slug(body.key)
    if key == COMMON or db.query(ProductType).filter(ProductType.key == key).first():
        raise HTTPException(400, "این کلید قبلاً ثبت شده است")
    t = ProductType(key=key)
    _apply_type(t, body)
    db.add(t)
    _audit(db, admin, "create", "product_type", key, body.model_dump(), request)
    db.commit()
    return {"ok": True, "key": key}


@router.patch("/admin/product-types/{key}")
def admin_patch_type(key: str, body: ProductTypeIn, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    t = db.query(ProductType).filter(ProductType.key == key).first()
    if not t:
        raise HTTPException(404)
    _apply_type(t, body)
    _audit(db, admin, "patch", "product_type", key, body.model_dump(), request)
    db.commit()
    return {"ok": True}


@router.delete("/admin/product-types/{key}")
def admin_delete_type(key: str, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    t = db.query(ProductType).filter(ProductType.key == key).first()
    if not t:
        raise HTTPException(404)
    n = db.query(Product).filter(Product.product_type == key, not_deleted()).count()
    if n:
        raise HTTPException(400, f"{n} محصول از این نوع استفاده می‌کنند؛ ابتدا نوعشان را عوض کنید یا نوع را غیرفعال کنید")
    db.query(ProductTypeField).filter(ProductTypeField.type_key == key).delete()
    db.delete(t)
    _audit(db, admin, "delete", "product_type", key, {}, request)
    db.commit()
    return {"ok": True}


class OrderIn(BaseModel):
    keys: list[str] = Field(default_factory=list)


@router.put("/admin/product-types-order")
def admin_order_types(body: OrderIn, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    pos = {k: i for i, k in enumerate(body.keys)}
    for t in db.query(ProductType).all():
        if t.key in pos:
            t.sort_order = pos[t.key] * 10
    _audit(db, admin, "reorder", "product_type", "*", body.model_dump(), request)
    db.commit()
    return {"ok": True}


class FieldIn(BaseModel):
    key: str
    label_fa: str
    kind: str = "text"
    unit: str = ""
    options: list = Field(default_factory=list)
    group_fa: str = ""
    help_fa: str = ""
    filterable: bool = False
    comparable: bool = True
    aliases: list[str] = Field(default_factory=list)
    sort_order: int | None = None


def _clean_options(raw: list) -> list[dict]:
    out, seen = [], set()
    for o in raw or []:
        if isinstance(o, dict):
            v, lab = str(o.get("value") or "").strip()[:64], str(o.get("label") or o.get("value") or "").strip()[:128]
        else:
            v = lab = str(o or "").strip()[:64]
        if v and v not in seen:
            seen.add(v)
            out.append({"value": v, "label": lab or v})
    return out[:80]


def _apply_field(db: Session, f: ProductTypeField, body: FieldIn):
    key = (body.key or "").strip()
    if not re.match(r"^[a-z][a-z0-9_]{0,63}$", key):
        raise HTTPException(422, "کلید فیلد فقط حروف انگلیسی کوچک، عدد و _")
    if body.kind not in FIELD_KINDS:
        raise HTTPException(422, "نوع فیلد نامعتبر است")
    f.key = key
    f.label_fa = body.label_fa.strip()[:128] or key
    f.kind = body.kind
    f.unit = (body.unit or "").strip()[:32]
    fit_options = _fit_enum_options(db, key) if body.kind == "enum" else None
    options = fit_options if fit_options is not None else (_clean_options(body.options) if body.kind in ("enum", "multi") else [])
    f.options_json = json.dumps(options, ensure_ascii=False)
    f.group_fa = (body.group_fa or "").strip()[:64]
    f.help_fa = (body.help_fa or "").strip()[:255]
    f.filterable = body.filterable
    f.comparable = body.comparable
    f.aliases_json = json.dumps([str(x).strip()[:128] for x in body.aliases if str(x).strip()][:30], ensure_ascii=False)
    if body.sort_order is not None:
        f.sort_order = body.sort_order


def _type_exists(db: Session, type_key: str):
    if type_key != COMMON and not db.query(ProductType).filter(ProductType.key == type_key).first():
        raise HTTPException(404, "نوع محصول پیدا نشد")


@router.post("/admin/product-types/{type_key}/fields")
def admin_create_field(type_key: str, body: FieldIn, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    _type_exists(db, type_key)
    if db.query(ProductTypeField).filter(ProductTypeField.type_key == type_key, ProductTypeField.key == body.key.strip()).first():
        raise HTTPException(400, "این کلید برای این نوع قبلاً تعریف شده است")
    f = ProductTypeField(type_key=type_key)
    _apply_field(db, f, body)
    if body.sort_order is None:
        last = db.query(ProductTypeField).filter(ProductTypeField.type_key == type_key).order_by(ProductTypeField.sort_order.desc()).first()
        f.sort_order = (last.sort_order + 10) if last else 0
    db.add(f)
    db.flush()
    _audit(db, admin, "create", "type_field", f.id, {"type": type_key, **body.model_dump()}, request)
    db.commit()
    return _field_out(db, f)


@router.patch("/admin/type-fields/{field_id}")
def admin_patch_field(field_id: int, body: FieldIn, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    f = db.query(ProductTypeField).filter(ProductTypeField.id == field_id).first()
    if not f:
        raise HTTPException(404)
    old_key = f.key
    _apply_field(db, f, body)
    if f.key != old_key and db.query(ProductTypeField).filter(ProductTypeField.type_key == f.type_key, ProductTypeField.key == f.key, ProductTypeField.id != f.id).first():
        raise HTTPException(400, "این کلید برای این نوع قبلاً تعریف شده است")
    _audit(db, admin, "patch", "type_field", field_id, body.model_dump(), request)
    db.commit()
    return _field_out(db, f)


@router.delete("/admin/type-fields/{field_id}")
def admin_delete_field(field_id: int, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    f = db.query(ProductTypeField).filter(ProductTypeField.id == field_id).first()
    if not f:
        raise HTTPException(404)
    db.delete(f)
    _audit(db, admin, "delete", "type_field", field_id, {}, request)
    db.commit()
    return {"ok": True}


class FieldOrderIn(BaseModel):
    ids: list[int] = Field(default_factory=list)


@router.put("/admin/product-types/{type_key}/fields-order")
def admin_order_fields(type_key: str, body: FieldOrderIn, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    pos = {i: n for n, i in enumerate(body.ids)}
    for f in db.query(ProductTypeField).filter(ProductTypeField.type_key == type_key).all():
        if f.id in pos:
            f.sort_order = pos[f.id] * 10
    _audit(db, admin, "reorder", "type_field", type_key, body.model_dump(), request)
    db.commit()
    return {"ok": True}


@router.get("/admin/products/{product_id}/spec-check")
def admin_spec_check(product_id: int, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    """Which schema fields are still empty for this product (the «to fill» list)."""
    p = db.query(Product).filter(Product.id == product_id).first()
    if not p:
        raise HTTPException(404)
    specs = _jl(p.specs_json, {})
    fs = fields_for(db, p.product_type or "")
    return {"product_type": p.product_type or "", "empty": [f.key for f in fs if is_empty(specs.get(f.key))],
            "filled": [f.key for f in fs if not is_empty(specs.get(f.key))],
            "extra": [k for k in specs if k not in {f.key for f in fs}]}


# --- admin: requires ------------------------------------------------------------

class RequireItem(BaseModel):
    product_id: int
    note_fa: str = ""


class RequiresIn(BaseModel):
    items: list[RequireItem] = Field(default_factory=list)


@router.get("/admin/products/{product_id}/requires")
def admin_get_requires(product_id: int, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    return {"items": requires_of(db, product_id, live_only=False),
            "required_by": [_card(p) for p in db.query(Product).filter(
                Product.id.in_([r.product_id for r in db.query(ProductRequirement).filter(
                    ProductRequirement.required_product_id == product_id)]), not_deleted()).all()]}


@router.put("/admin/products/{product_id}/requires")
def admin_put_requires(product_id: int, body: RequiresIn, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    if not db.query(Product).filter(Product.id == product_id).first():
        raise HTTPException(404)
    seen: list[int] = []
    for it in body.items[:12]:
        if it.product_id == product_id or it.product_id in seen:
            continue
        if not db.query(Product).filter(Product.id == it.product_id, not_deleted()).first():
            raise HTTPException(422, f"محصول {it.product_id} پیدا نشد")
        seen.append(it.product_id)
    db.query(ProductRequirement).filter(ProductRequirement.product_id == product_id).delete()
    notes = {it.product_id: it.note_fa for it in body.items}
    for i, pid in enumerate(seen):
        db.add(ProductRequirement(product_id=product_id, required_product_id=pid,
                                  note_fa=(notes.get(pid) or "").strip()[:255], sort_order=i))
    _audit(db, admin, "set_requires", "product", product_id, {"items": [it.model_dump() for it in body.items]}, request)
    db.commit()
    return {"ok": True, "items": requires_of(db, product_id, live_only=False)}


# --- kits ----------------------------------------------------------------------

def _kit_items(db: Session, k: Kit, live_only: bool = True) -> tuple[list[dict], list[dict]]:
    raw = _jl(k.items_json, [])
    ids = [int(x.get("product_id")) for x in raw if isinstance(x, dict) and str(x.get("product_id") or "").isdigit()]
    q = db.query(Product).filter(Product.id.in_(ids or [-1]))
    q = q.filter(live_product()) if live_only else q.filter(not_deleted())
    by_id = {p.id: p for p in q.all()}
    items = []
    for x in raw:
        if not isinstance(x, dict):
            continue
        try:
            pid = int(x.get("product_id"))
        except (TypeError, ValueError):
            continue
        p = by_id.get(pid)
        if not p:
            continue
        qty = x.get("qty")
        items.append({**_card(p), "qty": int(qty) if str(qty or "").isdigit() and int(qty) > 0 else None,
                      "note_fa": str(x.get("note_fa") or "")[:255]})
    # Infrastructure the kit's items need (relay / RSIP) — named once, not listed as kit items.
    req_ids: list[int] = []
    for l in db.query(ProductRequirement).filter(ProductRequirement.product_id.in_(list(by_id) or [-1])).order_by(ProductRequirement.sort_order):
        if l.required_product_id not in req_ids and l.required_product_id not in by_id:
            req_ids.append(l.required_product_id)
    infra = []
    if req_ids:
        rq = db.query(Product).filter(Product.id.in_(req_ids), live_product()).all()
        rmap = {p.id: p for p in rq}
        infra = [{"id": rmap[i].id, "name_fa": rmap[i].name_fa, "slug": rmap[i].slug} for i in req_ids if i in rmap]
    return items, infra


def _kit_out(db: Session, k: Kit, live_only: bool = True) -> dict:
    items, infra = _kit_items(db, k, live_only)
    return {"id": k.id, "slug": k.slug, "context": k.context, "kind": k.kind, "title_fa": k.title_fa,
            "summary_fa": k.summary_fa, "sort_order": k.sort_order, "is_published": k.is_published,
            "items": items, "requires": infra}


@router.get("/kits")
def public_kits(context: str = Query(..., max_length=64), db: Session = Depends(get_db)):
    rows = (db.query(Kit).filter(Kit.context == context, Kit.is_published.is_(True))
            .order_by(Kit.sort_order, Kit.id).all())
    out = [_kit_out(db, k) for k in rows]
    return [k for k in out if k["items"]]


class KitIn(BaseModel):
    slug: str
    context: str
    kind: str = "kit"
    title_fa: str
    summary_fa: str = ""
    items: list[dict] = Field(default_factory=list)
    sort_order: int = 0
    is_published: bool = True


def _apply_kit(k: Kit, body: KitIn):
    if body.kind not in KIT_KINDS:
        raise HTTPException(422, "نوع کیت نامعتبر است")
    k.slug = _slug(body.slug)
    k.context = (body.context or "").strip()[:64]
    if not k.context:
        raise HTTPException(422, "صفحهٔ نمایش کیت مشخص نیست")
    k.kind = body.kind
    k.title_fa = body.title_fa.strip()[:255]
    if not k.title_fa:
        raise HTTPException(422, "عنوان کیت الزامی است")
    k.summary_fa = (body.summary_fa or "").strip()[:2000]
    items = []
    for it in body.items[:30]:
        try:
            pid = int(it.get("product_id"))
        except (TypeError, ValueError):
            continue
        qty = it.get("qty")
        qty = int(qty) if str(qty or "").isdigit() and int(qty) > 0 else None
        items.append({"product_id": pid, "qty": qty, "note_fa": str(it.get("note_fa") or "").strip()[:255]})
    k.items_json = json.dumps(items, ensure_ascii=False)
    k.sort_order = body.sort_order
    k.is_published = body.is_published


@router.get("/admin/kits")
def admin_kits(db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    rows = db.query(Kit).order_by(Kit.context, Kit.kind, Kit.sort_order, Kit.id).all()
    out = []
    for k in rows:
        d = _kit_out(db, k, live_only=False)
        d["raw_items"] = _jl(k.items_json, [])
        out.append(d)
    return out


@router.post("/admin/kits")
def admin_create_kit(body: KitIn, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    if db.query(Kit).filter(Kit.slug == body.slug.strip().lower()).first():
        raise HTTPException(400, "این اسلاگ قبلاً استفاده شده است")
    k = Kit()
    _apply_kit(k, body)
    db.add(k)
    db.flush()
    _audit(db, admin, "create", "kit", k.id, body.model_dump(), request)
    db.commit()
    return _kit_out(db, k, live_only=False)


@router.patch("/admin/kits/{kit_id}")
def admin_patch_kit(kit_id: int, body: KitIn, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    k = db.query(Kit).filter(Kit.id == kit_id).first()
    if not k:
        raise HTTPException(404)
    if db.query(Kit).filter(Kit.slug == body.slug.strip().lower(), Kit.id != kit_id).first():
        raise HTTPException(400, "این اسلاگ قبلاً استفاده شده است")
    _apply_kit(k, body)
    _audit(db, admin, "patch", "kit", kit_id, body.model_dump(), request)
    db.commit()
    return _kit_out(db, k, live_only=False)


@router.delete("/admin/kits/{kit_id}")
def admin_delete_kit(kit_id: int, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    k = db.query(Kit).filter(Kit.id == kit_id).first()
    if not k:
        raise HTTPException(404)
    db.delete(k)
    _audit(db, admin, "delete", "kit", kit_id, {}, request)
    db.commit()
    return {"ok": True}


# --- articles / blog -------------------------------------------------------------

def _article_products(db: Session, article_id: int, live_only: bool = True) -> list[dict]:
    ids = [r.product_id for r in db.query(ArticleProduct).filter(ArticleProduct.article_id == article_id)]
    if not ids:
        return []
    q = db.query(Product).filter(Product.id.in_(ids))
    q = q.filter(live_product()) if live_only else q.filter(not_deleted())
    return [_card(p) for p in q.order_by(Product.id).all()]


def _is_public(a: Article) -> bool:
    if a.status == "published":
        return True
    if a.status == "scheduled" and a.publish_at:
        pa = a.publish_at if a.publish_at.tzinfo else a.publish_at.replace(tzinfo=timezone.utc)
        return pa <= _now()
    return False


def _public_filter(q):
    from sqlalchemy import and_, or_
    return q.filter(or_(Article.status == "published",
                        and_(Article.status == "scheduled", Article.publish_at.isnot(None), Article.publish_at <= _now())))


def _iso(dt):
    return dt.isoformat() if dt else None


def _article_out(db: Session, a: Article, *, full: bool = True, live_only: bool = True) -> dict:
    shown = a.published_at or (a.publish_at if a.status == "scheduled" else None)
    d = {"id": a.id, "slug": a.slug, "title_fa": a.title_fa, "excerpt_fa": a.excerpt_fa,
         "cover_path": a.cover_path, "cover_srcset": a.cover_srcset or "", "status": a.status,
         "category_fa": a.category_fa or "", "tags": _jl(a.tags_json, []),
         "tag_links": [{"name": t, "slug": tag_slug(t)} for t in _jl(a.tags_json, []) if tag_slug(t)], "author_fa": a.author_fa or "",
         "author_id": a.author_id, "author": byline(db.get(Author, a.author_id) if a.author_id else None, a.author_fa or ""),
         "reading_minutes": a.reading_minutes or 0, "sort_order": a.sort_order,
         "published_at": _iso(shown), "publish_at": _iso(a.publish_at), "updated_at": _iso(a.updated_at)}
    if full:
        blocks = clean_blocks(a.blocks_json or "[]")
        if not blocks and (a.body_fa or "").strip():
            blocks = blocks_from_text(a.body_fa)
        ids = [b["product_id"] for b in blocks if b["type"] == "product"]
        q = db.query(Product).filter(Product.id.in_(ids or [-1]))
        q = q.filter(live_product()) if live_only else q.filter(not_deleted())
        cards = {p.id: _card(p) for p in q.all()}
        d.update({"blocks": blocks, "toc": blog_toc(blocks), "product_cards": {str(k): v for k, v in cards.items()},
                  "meta_title_fa": a.meta_title_fa, "meta_description_fa": a.meta_description_fa,
                  "products": _article_products(db, a.id, live_only)})
    return d


@router.get("/articles")
def public_articles(category: str | None = Query(None, max_length=64), tag: str | None = Query(None, max_length=64),
                    db: Session = Depends(get_db)):
    q = _public_filter(db.query(Article))
    if category:
        q = q.filter(Article.category_fa == category.strip())
    rows = q.order_by(Article.sort_order, Article.published_at.desc(), Article.id.desc()).limit(200).all()
    out = [_article_out(db, a, full=False) for a in rows]
    if tag:
        key = tag_slug(tag)
        out = [a for a in out if any(t["slug"] == key for t in a["tag_links"])]
    return out


def _tag_counts(rows) -> list[dict]:
    """[{name_fa, slug, count}] grouped by slug; display name = most used spelling."""
    groups: dict[str, dict] = {}
    for a in rows:
        for t in normalize_tags(_jl(a.tags_json, [])):
            g = groups.setdefault(tag_slug(t), {"count": 0, "names": {}})
            g["count"] += 1
            g["names"][t] = g["names"].get(t, 0) + 1
    out = [{"name_fa": max(g["names"].items(), key=lambda kv: kv[1])[0], "slug": k, "count": g["count"]}
           for k, g in groups.items()]
    return sorted(out, key=lambda x: (-x["count"], x["name_fa"]))


@router.get("/article-tags")
def public_article_tags(db: Session = Depends(get_db)):
    return _tag_counts(_public_filter(db.query(Article)).all())


@router.get("/article-categories")
def public_article_categories(db: Session = Depends(get_db)):
    counts: dict[str, int] = {}
    for a in _public_filter(db.query(Article)).all():
        if a.category_fa:
            counts[a.category_fa] = counts.get(a.category_fa, 0) + 1
    return [{"name_fa": k, "count": n} for k, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]


@router.get("/articles/{slug}")
def public_article(slug: str, db: Session = Depends(get_db)):
    a = _public_filter(db.query(Article)).filter(Article.slug == slug.strip()).first()
    if not a:
        raise HTTPException(404, "مقاله پیدا نشد")
    d = _article_out(db, a)
    # related: most shared tags, then same category, then newest
    others = {x.id: x for x in _public_filter(db.query(Article)).filter(Article.id != a.id).all()}
    def item(x):
        return {"id": x.id, "tags": _jl(x.tags_json, []), "category": x.category_fa or "",
                "published": _iso(x.published_at or x.publish_at)}
    ranked = rank_related(item(a), [item(x) for x in others.values()])
    d["related"] = [_article_out(db, others[r["id"]], full=False) for r in ranked]
    return d


class ArticleIn(BaseModel):
    slug: str
    title_fa: str
    excerpt_fa: str = ""
    body_fa: str = ""
    blocks: list = Field(default_factory=list)
    status: str = "draft"
    publish_at: datetime | None = None
    category_fa: str = ""
    tags: list[str] = Field(default_factory=list)
    author_fa: str = ""
    author_id: int | None = None
    cover_path: str | None = None
    cover_srcset: str = ""
    meta_title_fa: str = ""
    meta_description_fa: str = ""
    sort_order: int = 0
    product_ids: list[int] = Field(default_factory=list)


def _apply_article(db: Session, a: Article, body: ArticleIn):
    if body.status not in ARTICLE_STATUSES:
        raise HTTPException(422, "وضعیت نامعتبر است")
    a.slug = _slug(body.slug)
    if a.slug == "preview" and a.id != 0:
        raise HTTPException(422, "این اسلاگ رزرو شده است")
    a.title_fa = body.title_fa.strip()[:255]
    if not a.title_fa:
        raise HTTPException(422, "عنوان مقاله الزامی است")
    a.excerpt_fa = (body.excerpt_fa or "").strip()[:1000]
    blocks = clean_blocks(body.blocks)
    if not blocks and (body.body_fa or "").strip():
        blocks = blocks_from_text(body.body_fa)
    a.blocks_json = json.dumps(blocks, ensure_ascii=False)
    a.body_fa = blog_plain_text(blocks)[:60000]
    a.reading_minutes = blog_reading_minutes(blocks)
    if body.status == "scheduled":
        if not body.publish_at:
            raise HTTPException(422, "برای زمان‌بندی، تاریخ و ساعت انتشار را وارد کنید")
        a.publish_at = body.publish_at if body.publish_at.tzinfo else body.publish_at.replace(tzinfo=timezone.utc)
        a.published_at = None
    else:
        a.publish_at = None
    if body.status == "published" and a.status != "published":
        a.published_at = a.published_at or _now()
    if body.status == "draft":
        a.published_at = None
    a.status = body.status
    a.category_fa = (body.category_fa or "").strip()[:64]
    a.tags_json = json.dumps(normalize_tags(body.tags), ensure_ascii=False)
    a.author_fa = (body.author_fa or "").strip()[:128]
    a.author_id = None
    if body.author_id:
        au = db.get(Author, body.author_id)
        if not au:
            raise HTTPException(422, "نویسنده انتخاب‌شده پیدا نشد")
        a.author_id, a.author_fa = au.id, au.display_name_fa[:128]  # snapshot keeps old clients working
    if body.cover_path is not None:
        cp = (body.cover_path or "").strip()
        # uploaded media, or a bundled storefront illustration (/images/...)
        a.cover_path = cp if (cp.startswith("/media/") or re.match(r"^/images/[\w./-]+\.(svg|png|jpe?g|webp)$", cp)) and ".." not in cp else None
        a.cover_srcset = ", ".join(x.strip() for x in (body.cover_srcset or "").split(",")
                                   if re.match(r"^/media/[\w.\-]+ \d+w$", x.strip())) if a.cover_path else ""
    a.meta_title_fa = (body.meta_title_fa or "").strip()[:255]
    a.meta_description_fa = (body.meta_description_fa or "").strip()[:512]
    a.sort_order = body.sort_order


def _set_article_products(db: Session, article_id: int, ids: list[int]):
    from app.creator_videos import article_placements
    article_placements(db, db.get(Article, article_id))
    db.query(ArticleProduct).filter(ArticleProduct.article_id == article_id).delete()
    valid = {p.id for p in db.query(Product).filter(Product.id.in_(ids or [-1]), not_deleted())}
    for pid in dict.fromkeys(ids):
        if pid in valid:
            db.add(ArticleProduct(article_id=article_id, product_id=pid))


@router.get("/admin/articles")
def admin_articles(status: str | None = None, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    q = db.query(Article)
    if status in ARTICLE_STATUSES:
        q = q.filter(Article.status == status)
    rows = q.order_by(Article.sort_order, Article.id.desc()).all()
    return [_article_out(db, a, full=False, live_only=False) for a in rows]


@router.get("/admin/article-tags")
def admin_article_tags(db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    return _tag_counts(db.query(Article).all())


class SuggestIn(BaseModel):
    title_fa: str = ""
    excerpt_fa: str = ""
    blocks: list = Field(default_factory=list)
    category_fa: str = ""
    tags: list[str] = Field(default_factory=list)


def _norm_text(s: str) -> str:
    return " " + re.sub(r"[\s\u200c\-]+", " ", "".join(
        ch.lower() for ch in normalize_tag_text(s))) + " "


def normalize_tag_text(s: str) -> str:
    return " ".join(normalize_tag(w) for w in re.split(r"\s+", s or "") if w)


@router.post("/admin/articles/suggest-tags")
def admin_suggest_tags(body: SuggestIn, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    """Keyword match of title/excerpt/body against existing tags + category / product-type names."""
    text = _norm_text(" ".join([body.title_fa, body.excerpt_fa, body.category_fa,
                                blog_plain_text(clean_blocks(body.blocks))[:40000]]))
    have = {tag_slug(t) for t in body.tags}
    cands: dict[str, dict] = {}
    for t in _tag_counts(db.query(Article).all()):
        cands[t["slug"]] = {"name_fa": t["name_fa"], "count": t["count"], "source": "tag"}
    names = [c.name_fa for c in db.query(Category).all()] + [c.name_fa for c in db.query(Subcategory).all()] \
        + [t.label_fa for t in db.query(ProductType).all()]
    for n in names:
        n = normalize_tag(n)
        k = tag_slug(n)
        if k and k not in cands:
            cands[k] = {"name_fa": n, "count": 0, "source": "catalog"}
    out = []
    for k, c in cands.items():
        if k in have:
            continue
        hits = text.count(_norm_text(c["name_fa"]))
        if hits:
            out.append({**c, "slug": k, "hits": hits})
    out.sort(key=lambda x: (-x["hits"], -x["count"], x["name_fa"]))
    return out[:10]


@router.get("/admin/articles/{article_id}")
def admin_article(article_id: int, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    a = db.query(Article).filter(Article.id == article_id).first()
    if not a:
        raise HTTPException(404)
    d = _article_out(db, a, live_only=False)
    d["product_ids"] = [p["id"] for p in d["products"]]
    return d


@router.post("/admin/articles/preview")
def admin_article_preview(body: ArticleIn, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    """Sanitized, storefront-shaped payload for the live preview (nothing is saved)."""
    tmp = Article(id=0, slug=body.slug or "preview", status=body.status)
    _apply_article(db, tmp, body.model_copy(update={"slug": body.slug or "preview"}))
    d = _article_out(db, tmp, live_only=False)
    d["products"] = [_card(p) for p in db.query(Product).filter(Product.id.in_(body.product_ids or [-1]), not_deleted()).all()]
    d["related"] = []
    return d


@router.post("/admin/articles")
def admin_create_article(body: ArticleIn, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    if db.query(Article).filter(Article.slug == body.slug.strip().lower()).first():
        raise HTTPException(400, "این اسلاگ قبلاً استفاده شده است")
    a = Article(status="draft")
    _apply_article(db, a, body)
    db.add(a)
    db.flush()
    _set_article_products(db, a.id, body.product_ids)
    _audit(db, admin, "create", "article", a.id, {"slug": a.slug, "status": a.status}, request)
    db.commit()
    return admin_article(a.id, db, admin)


@router.patch("/admin/articles/{article_id}")
def admin_patch_article(article_id: int, body: ArticleIn, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    a = db.query(Article).filter(Article.id == article_id).first()
    if not a:
        raise HTTPException(404)
    if db.query(Article).filter(Article.slug == body.slug.strip().lower(), Article.id != article_id).first():
        raise HTTPException(400, "این اسلاگ قبلاً استفاده شده است")
    _apply_article(db, a, body)
    _set_article_products(db, a.id, body.product_ids)
    _audit(db, admin, "patch", "article", article_id, {"slug": a.slug, "status": a.status}, request)
    db.commit()
    return admin_article(a.id, db, admin)


@router.delete("/admin/articles/{article_id}")
def admin_delete_article(article_id: int, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    a = db.query(Article).filter(Article.id == article_id).first()
    if not a:
        raise HTTPException(404)
    from app.models import VideoPlacement
    db.query(VideoPlacement).filter_by(target_type="article",target_id=a.id).delete()
    db.delete(a)
    _audit(db, admin, "delete", "article", article_id, {}, request)
    db.commit()
    return {"ok": True}


@router.post("/admin/articles/{article_id}/cover")
async def admin_article_cover(article_id: int, request: Request, file: UploadFile = File(...),
                              db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    from app.media import save_blog_image
    a = db.query(Article).filter(Article.id == article_id).first()
    if not a:
        raise HTTPException(404)
    img = await save_blog_image(file, f"article-{a.id}-{uuid4().hex[:8]}")
    a.cover_path, a.cover_srcset = img["src"], img["srcset"]
    _audit(db, admin, "cover", "article", article_id, {"cover_path": img["src"]}, request)
    db.commit()
    return {"ok": True, "cover_path": img["src"], "cover_srcset": img["srcset"]}


@router.post("/admin/blog/images")
async def admin_blog_image(request: Request, file: UploadFile = File(...), admin: dict = Depends(require_admin),
                           db: Session = Depends(get_db)):
    """Image block / cover upload before the article exists: WEBP variants + srcset."""
    from app.media import save_blog_image
    img = await save_blog_image(file, f"blog-{uuid4().hex[:12]}")
    _audit(db, admin, "upload", "blog_image", 0, {"src": img["src"]}, request)
    db.commit()
    return img
