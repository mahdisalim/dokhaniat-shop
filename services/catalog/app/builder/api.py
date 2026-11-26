"""Catalog builder HTTP routes — mounted from main."""
from __future__ import annotations
import json
import re
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.db import get_db
from app.product_query import live_product
from app.models import (
    Product, BuilderRoom, BuilderNeed, BuilderRoomNeed, BuilderConfig, Subcategory, ProductRequirement,
)
from app.sections import product_ids_in_subs
from app.schemas import BuilderAnswersIn, ProductBuilderPatch
from app.security import require_admin
from app.builder.engine import BuilderEngine, BuilderAnswers

router = APIRouter(tags=["builder"])


def _cfg_map(db: Session) -> dict:
    out = {}
    for row in db.query(BuilderConfig).all():
        try:
            out[row.key] = json.loads(row.value_json)
        except Exception:
            out[row.key] = row.value_json
    return out


def _jd(raw) -> dict:
    try:
        v = json.loads(raw or "{}")
        return v if isinstance(v, dict) else {}
    except Exception:
        return {}


def _room_needs_map(db: Session) -> dict[str, list[str]]:
    rooms = {r.id: r.key for r in db.query(BuilderRoom).all()}
    needs = {n.id: n.key for n in db.query(BuilderNeed).all()}
    m: dict[str, list[str]] = {k: [] for k in rooms.values()}
    for link in db.query(BuilderRoomNeed).all():
        rk = rooms.get(link.room_id)
        nk = needs.get(link.need_id)
        if rk and nk and nk not in m[rk]:
            m[rk].append(nk)
    return m


def _source_filter(db: Session, cfg: dict | None):
    """Optional: restrict builder candidates to products listed (primary or linked) in given subsections."""
    slugs = (cfg or {}).get("source_subcategory_slugs") or []
    if not isinstance(slugs, list) or not slugs:
        return None
    ids = [s.id for s in db.query(Subcategory).filter(Subcategory.slug.in_([str(x) for x in slugs])).all()]
    return product_ids_in_subs(ids or [-1])


def _product_dicts(db: Session, cfg: dict | None = None) -> list[dict]:
    """Live products (inactive / unpublished / demo / deleted excluded by live_product) with what the
    engine matches on: type, typed specs, availability, admin builder mode and requires links."""
    from app.inventory import available as calc_available
    q = db.query(Product).filter(live_product())
    src = _source_filter(db, cfg)
    if src is not None:
        q = q.filter(src)
    rows = q.all()
    req_rows = db.query(ProductRequirement).order_by(ProductRequirement.sort_order).all()
    requires: dict[int, list[tuple[int, str]]] = {}
    for r in req_rows:
        requires.setdefault(r.product_id, []).append((r.required_product_id, r.note_fa or ""))
    # Required infrastructure must be resolvable even when listed outside the builder source subsections.
    have = {p.id for p in rows}
    extra_ids = {r.required_product_id for r in req_rows if r.required_product_id not in have}
    if extra_ids:
        rows = rows + db.query(Product).filter(Product.id.in_(extra_ids), live_product()).all()
    return [
        {
            "id": p.id, "sku": p.sku, "slug": p.slug or "", "name_fa": p.name_fa, "image_path": p.image_path or "",
            "product_type": p.product_type or "", "specs_json": p.specs_json or "{}",
            "price_toman": p.price_toman, "price_on_request": bool(p.price_on_request),
            "available": int(calc_available(p.stock or 0, p.reserved or 0)), "is_active": p.is_active,
            "builder_mode": getattr(p, "builder_mode", "auto") or "auto",
            "builder_needs_json": p.builder_needs_json or "[]", "builder_rooms_json": p.builder_rooms_json or "[]",
            "requires": requires.get(p.id, []),
        }
        for p in rows
    ]


def _engine(db: Session) -> BuilderEngine:
    cfg = _cfg_map(db)
    return BuilderEngine(
        rooms=[{"key": r.key, "label_fa": r.label_fa, "is_active": r.is_active, "sort_order": r.sort_order}
               for r in db.query(BuilderRoom).all()],
        needs=[{"key": n.key, "label_fa": n.label_fa, "is_active": n.is_active, "match_json": n.match_json or "{}"}
               for n in db.query(BuilderNeed).all()],
        room_needs=_room_needs_map(db),
        config=cfg,
        products=_product_dicts(db, cfg),
    )


@router.get("/builder/meta")
def builder_meta(db: Session = Depends(get_db)):
    cfg = _cfg_map(db)
    rooms = [
        {"key": r.key, "label_fa": r.label_fa, "sort_order": r.sort_order}
        for r in db.query(BuilderRoom).filter(BuilderRoom.is_active == True).order_by(BuilderRoom.sort_order)  # noqa: E712
    ]
    needs = [
        {"key": n.key, "label_fa": n.label_fa, "sort_order": n.sort_order, "match": _jd(n.match_json)}
        for n in db.query(BuilderNeed).filter(BuilderNeed.is_active == True).order_by(BuilderNeed.sort_order)  # noqa: E712
    ]
    rn = _room_needs_map(db)
    for r in rooms:
        r["needs"] = rn.get(r["key"]) or []
    return {
        "title_fa": cfg.get("title_fa") or "خانه‌ی هوشمند من",
        "intro_fa": cfg.get("intro_fa") or "",
        "rooms": rooms,
        "needs": needs,
        "budget_presets_toman": cfg.get("budget_presets_toman") or [],
        "budget_slider": cfg.get("budget_slider") or {},
        "home_types": cfg.get("home_types") or [],
        "building_states": cfg.get("building_states") or [],
        "priorities": cfg.get("priorities") or [],
        "package_tiers": cfg.get("package_tiers") or [],
        "min_products_for_run": cfg.get("min_products_for_run", 3),
        "share_path_prefix": "/builder/p/",
        "source_subcategory_slugs": cfg.get("source_subcategory_slugs") or [],
        "consult_line_fa": cfg.get("consult_line_fa") or "برای این بخش مشاوره بگیرید",
        "include_out_of_stock_price_on_request": bool(cfg.get("include_out_of_stock_price_on_request", False)),
    }


@router.post("/builder/recommend")
def builder_recommend(body: BuilderAnswersIn, db: Session = Depends(get_db)):
    return _engine(db).recommend(BuilderAnswers.from_dict(body.model_dump())).to_dict()


@router.post("/builder/refresh")
def builder_refresh(body: dict, db: Session = Depends(get_db)):
    """Re-check a saved / shared list: unavailable items are swapped for the closest available match or
    become consult lines (still part of the consult BOM)."""
    items = body.get("items") if isinstance(body, dict) else None
    if not isinstance(items, list) or len(items) > 200:
        raise HTTPException(422, "فهرست نامعتبر است")
    from dataclasses import asdict
    out = _engine(db).refresh_items([i for i in items if isinstance(i, dict)], str(body.get("tier") or "standard"))
    return {"items": [asdict(i) for i in out]}


@router.get("/admin/builder/rules")
def admin_builder_rules(db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    meta = builder_meta(db)
    meta["config"] = _cfg_map(db)
    return meta


@router.put("/admin/builder/rules")
def admin_put_builder_rules(body: dict, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    """Replace rooms/needs/config from payload (admin)."""
    if "needs" in body:
        for i, need in enumerate(body["needs"]):
            n = db.query(BuilderNeed).filter(BuilderNeed.key == need["key"]).first()
            if not re.match(r"^[a-z][a-z0-9_-]{0,63}$", str(need.get("key") or "")):
                raise HTTPException(422, "کلید نیاز فقط حروف انگلیسی کوچک، عدد، - و _")
            if not n:
                n = BuilderNeed(key=need["key"], label_fa=need.get("label_fa") or need["key"], sort_order=i)
                db.add(n)
            else:
                n.label_fa = need.get("label_fa") or n.label_fa
                n.sort_order = i
                n.is_active = need.get("is_active", True)
            if isinstance(need.get("match"), dict):
                m = need["match"]
                clean = {
                    "types": [str(x)[:32] for x in (m.get("types") or []) if str(x).strip()][:30],
                    "qty": "once" if m.get("qty") == "once" else "per_room",
                    "prefer": {"gangs": str((m.get("prefer") or {}).get("gangs") or "")[:8]},
                    "why_fa": str(m.get("why_fa") or "")[:300],
                }
                n.match_json = json.dumps(clean, ensure_ascii=False)
    db.flush()
    if "rooms" in body:
        for i, room in enumerate(body["rooms"]):
            if not re.match(r"^[a-z][a-z0-9_-]{0,63}$", str(room.get("key") or "")):
                raise HTTPException(422, "کلید اتاق فقط حروف انگلیسی کوچک، عدد، - و _")
            r = db.query(BuilderRoom).filter(BuilderRoom.key == room["key"]).first()
            if not r:
                r = BuilderRoom(key=room["key"], label_fa=room.get("label_fa") or room["key"], sort_order=i)
                db.add(r)
                db.flush()
            else:
                r.label_fa = room.get("label_fa") or r.label_fa
                r.sort_order = i
                r.is_active = room.get("is_active", True)
            if "needs" in room:
                db.query(BuilderRoomNeed).filter(BuilderRoomNeed.room_id == r.id).delete()
                for nk in room["needs"]:
                    n = db.query(BuilderNeed).filter(BuilderNeed.key == nk).first()
                    if n:
                        db.add(BuilderRoomNeed(room_id=r.id, need_id=n.id))
    for key in (
        "title_fa", "intro_fa", "budget_presets_toman", "budget_slider",
        "home_types", "building_states", "priorities", "package_tiers",
        "min_products_for_run", "low_stock_threshold", "ready_allow_wired",
        "source_subcategory_slugs", "include_out_of_stock_price_on_request", "consult_line_fa",
    ):
        if key in body or (isinstance(body.get("config"), dict) and key in body["config"]):
            val = body.get(key, (body.get("config") or {}).get(key))
            row = db.query(BuilderConfig).filter(BuilderConfig.key == key).first()
            payload = json.dumps(val, ensure_ascii=False)
            if not row:
                db.add(BuilderConfig(key=key, value_json=payload))
            else:
                row.value_json = payload
    db.commit()
    return admin_builder_rules(db, _)


@router.post("/admin/builder/rules/reseed")
def admin_reseed_builder(body: dict | None = None, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    body = body or {}
    if not body.get("from_yaml", True):
        raise HTTPException(400, "only from_yaml supported")
    from app.builder.seed import seed_builder_rules
    counts = seed_builder_rules(db)
    return {"ok": True, "counts": counts}


@router.get("/admin/products/{product_id}/builder")
def admin_get_product_builder(product_id: int, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    p = db.query(Product).filter(Product.id == product_id).first()
    if not p:
        raise HTTPException(404)
    return {
        "id": p.id,
        "sku": p.sku,
        "slug": getattr(p, "slug", None),
        "meta_title_fa": getattr(p, "meta_title_fa", ""),
        "meta_description_fa": getattr(p, "meta_description_fa", ""),
        "builder_enabled": getattr(p, "builder_enabled", False),
        "builder_needs_json": getattr(p, "builder_needs_json", "[]"),
        "builder_rooms_json": getattr(p, "builder_rooms_json", "[]"),
        "builder_qty_rule": getattr(p, "builder_qty_rule", "per_room"),
        "builder_prereq_skus_json": getattr(p, "builder_prereq_skus_json", "[]"),
        "builder_supports_wired": getattr(p, "builder_supports_wired", True),
        "builder_supports_wireless": getattr(p, "builder_supports_wireless", True),
        "builder_tier": getattr(p, "builder_tier", "standard"),
        "builder_alt_skus_json": getattr(p, "builder_alt_skus_json", "[]"),
        "builder_why_template_fa": getattr(p, "builder_why_template_fa", ""),
        "builder_priority_tags_json": getattr(p, "builder_priority_tags_json", "[]"),
        "view_count": getattr(p, "view_count", 0),
        "low_stock_threshold": getattr(p, "low_stock_threshold", 5),
    }


@router.patch("/admin/products/{product_id}/builder")
def admin_patch_product_builder(
    product_id: int, body: ProductBuilderPatch, db: Session = Depends(get_db), _: dict = Depends(require_admin)
):
    p = db.query(Product).filter(Product.id == product_id).first()
    if not p:
        raise HTTPException(404)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(p, k, v)
    db.commit()
    return admin_get_product_builder(product_id, db, _)
