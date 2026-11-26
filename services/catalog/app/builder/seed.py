"""Idempotent seed of builder rules from YAML (callable from API or CLI)."""
from __future__ import annotations
import json
import os
from pathlib import Path


def _yaml_path() -> Path:
    candidates = []
    env = os.environ.get("BUILDER_RULES_PATH") or ""
    if env:
        candidates.append(Path(env))
    candidates.extend([
        Path("/content/builder-rules.yaml"),
        Path("/app/content/builder-rules.yaml"),
    ])
    here = Path(__file__).resolve()
    for i in range(1, len(here.parents)):
        candidates.append(here.parents[i] / "content" / "builder-rules.yaml")
    for p in candidates:
        try:
            if p.is_file():
                return p
        except OSError:
            continue
    raise FileNotFoundError("builder-rules.yaml not found; tried: " + ", ".join(str(c) for c in candidates[:8]))


def seed_builder_rules(db) -> dict:
    import yaml
    from app.models import BuilderRoom, BuilderNeed, BuilderRoomNeed, BuilderConfig

    data = yaml.safe_load(_yaml_path().read_text(encoding="utf-8"))
    counts = {"rooms": 0, "needs": 0, "links": 0, "config_keys": 0}
    need_by_key: dict = {}
    for i, (key, meta) in enumerate((data.get("needs") or {}).items()):
        n = db.query(BuilderNeed).filter(BuilderNeed.key == key).first()
        if not n:
            n = BuilderNeed(key=key, label_fa=meta.get("label_fa") or key, sort_order=i)
            db.add(n)
            db.flush()
            counts["needs"] += 1
        else:
            n.label_fa = meta.get("label_fa") or n.label_fa
            n.sort_order = i
            n.is_active = True
        n.match_json = json.dumps(meta.get("match") or {}, ensure_ascii=False)
        need_by_key[key] = n

    # Needs / rooms removed from the YAML are deactivated (demo needs like mirror/appliances).
    yaml_needs = set((data.get("needs") or {}).keys())
    for n in db.query(BuilderNeed).all():
        if n.key not in yaml_needs:
            n.is_active = False
    yaml_rooms = {r["id"] for r in (data.get("rooms") or [])}
    for r in db.query(BuilderRoom).all():
        if r.key not in yaml_rooms:
            r.is_active = False

    for i, room in enumerate(data.get("rooms") or []):
        key = room["id"]
        r = db.query(BuilderRoom).filter(BuilderRoom.key == key).first()
        if not r:
            r = BuilderRoom(key=key, label_fa=room.get("label_fa") or key, sort_order=i)
            db.add(r)
            db.flush()
            counts["rooms"] += 1
        else:
            r.label_fa = room.get("label_fa") or r.label_fa
            r.sort_order = i
            r.is_active = True
        db.query(BuilderRoomNeed).filter(BuilderRoomNeed.room_id == r.id).delete()
        for nk in room.get("needs") or []:
            n = need_by_key.get(nk)
            if not n:
                continue
            db.add(BuilderRoomNeed(room_id=r.id, need_id=n.id))
            counts["links"] += 1

    cfg = data.get("config") or {}
    cfg_payload = {
        "title_fa": data.get("title_fa") or "",
        "intro_fa": data.get("intro_fa") or "",
        "budget_presets_toman": cfg.get("budget_presets_toman") or [],
        "budget_slider": cfg.get("budget_slider") or {},
        "home_types": cfg.get("home_types") or [],
        "building_states": cfg.get("building_states") or [],
        "priorities": cfg.get("priorities") or [],
        "package_tiers": cfg.get("package_tiers") or [],
        "min_products_for_run": cfg.get("min_products_for_run", 3),
        "low_stock_threshold": cfg.get("low_stock_threshold", 5),
        "ready_allow_wired": cfg.get("ready_allow_wired", True),
        "source_subcategory_slugs": cfg.get("source_subcategory_slugs") or [],
        "include_out_of_stock_price_on_request": bool(cfg.get("include_out_of_stock_price_on_request", False)),
        "consult_line_fa": cfg.get("consult_line_fa") or "برای این بخش مشاوره بگیرید",
    }
    for key, value in cfg_payload.items():
        row = db.query(BuilderConfig).filter(BuilderConfig.key == key).first()
        payload = json.dumps(value, ensure_ascii=False)
        if not row:
            db.add(BuilderConfig(key=key, value_json=payload))
        else:
            row.value_json = payload
        counts["config_keys"] += 1
    # Demo SKU hints are retired; the engine matches by type / spec fields only.
    db.query(BuilderConfig).filter(BuilderConfig.key == "need_sku_hints").delete()
    db.commit()
    return counts
