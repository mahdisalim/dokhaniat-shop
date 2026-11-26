"""Product page content sections + typed spec helpers (013).

content_json (admin-editable, every section optional; storefront hides empty ones):
  overview: str            — نمای کلی
  features: [str]          — ویژگی‌ها
  in_box: [str]            — اقلام داخل جعبه
  compatibility: str       — سازگاری
  installation: str        — نصب و راه‌اندازی
  use_cases: [str]         — کاربردها
  faq: [{q, a}]            — پرسش‌های متداول
  downloads: [{label, url}] — دانلودها (http(s) or site-relative)
"""
from __future__ import annotations

import json
import re

from fastapi import HTTPException

TEXT_KEYS = ("overview", "compatibility", "installation")
LIST_KEYS = ("features", "in_box", "use_cases")
MAX_TEXT = 8000
MAX_ITEM = 400
MAX_ITEMS = 30


def _s(v, n: int) -> str:
    return str(v or "").strip()[:n]


def _safe_url(u: str) -> str:
    u = (u or "").strip()
    if u.startswith("/") and not u.startswith("//"):
        return u[:512]
    if re.match(r"^https?://", u, re.I):
        return u[:512]
    return ""


def clean_content(raw) -> dict:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw or "{}")
        except json.JSONDecodeError:
            raise HTTPException(422, "محتوای بخش‌های محصول نامعتبر است")
    if not isinstance(raw, dict):
        raw = {}
    out: dict = {}
    for k in TEXT_KEYS:
        v = _s(raw.get(k), MAX_TEXT)
        if v:
            out[k] = v
    for k in LIST_KEYS:
        items = raw.get(k) or []
        if isinstance(items, str):
            items = items.splitlines()
        vals = [_s(x, MAX_ITEM) for x in items if isinstance(x, (str, int, float))]
        vals = [v for v in vals if v][:MAX_ITEMS]
        if vals:
            out[k] = vals
    faq = []
    for it in raw.get("faq") or []:
        if isinstance(it, dict):
            q, a = _s(it.get("q"), 300), _s(it.get("a"), 2000)
            if q and a:
                faq.append({"q": q, "a": a})
    if faq:
        out["faq"] = faq[:MAX_ITEMS]
    dl = []
    for it in raw.get("downloads") or []:
        if isinstance(it, dict):
            label, url = _s(it.get("label"), 200), _safe_url(str(it.get("url") or ""))
            if label and url:
                dl.append({"label": label, "url": url})
    if dl:
        out["downloads"] = dl[:MAX_ITEMS]
    return out


def clean_content_json(raw) -> str:
    return json.dumps(clean_content(raw), ensure_ascii=False)


def parse_content(raw: str | None) -> dict:
    try:
        return clean_content(raw or "{}")
    except HTTPException:
        return {}


# --- typed specs -------------------------------------------------------------

def _jl(raw, default):
    try:
        v = json.loads(raw or "")
        return v if isinstance(v, type(default)) else default
    except (TypeError, json.JSONDecodeError):
        return default


COMMON = "_common"
FIELD_KINDS = ("text", "number", "enum", "multi", "bool")
LIVE_OPTION_FIELDS = {"room_use": "rooms", "functions": "needs"}  # options come from builder rooms / needs


def live_options(db, key: str) -> list[dict] | None:
    src = LIVE_OPTION_FIELDS.get(key)
    if not src:
        return None
    from app.models import BuilderNeed, BuilderRoom
    model = BuilderRoom if src == "rooms" else BuilderNeed
    rows = db.query(model).filter(model.is_active == True).order_by(model.sort_order, model.id).all()  # noqa: E712
    return [{"value": r.key, "label": r.label_fa} for r in rows]


def field_options(db, f) -> list[dict]:
    live = live_options(db, f.key) if db is not None else None
    if live is not None:
        return live
    out = []
    for o in _jl(getattr(f, "options_json", "[]"), []):
        if isinstance(o, dict) and str(o.get("value", "")).strip():
            out.append({"value": str(o["value"]), "label": str(o.get("label") or o["value"])})
        elif isinstance(o, (str, int, float)) and str(o).strip():
            out.append({"value": str(o), "label": str(o)})
    return out


def fields_for(db, product_type: str) -> list:
    """Schema fields for a product: its type's fields first on key clash, then common; ordered."""
    from app.models import ProductTypeField
    keys = [COMMON] + ([product_type] if product_type else [])
    rows = db.query(ProductTypeField).filter(ProductTypeField.type_key.in_(keys)).all()
    seen, out = set(), []
    for r in sorted(rows, key=lambda r: (0 if r.type_key != COMMON else 1, r.sort_order, r.id)):
        if r.key in seen:
            continue
        seen.add(r.key)
        out.append(r)
    # type fields interleave with common ones by sort_order (group order is set in the schema manager)
    return sorted(out, key=lambda r: (r.sort_order, 0 if r.type_key != COMMON else 1, r.id))




def is_empty(v) -> bool:
    if v is None:
        return True
    if isinstance(v, (list, tuple)):
        return not any(str(x).strip() for x in v)
    return str(v).strip() == ""


def _as_list(v) -> list[str]:
    if isinstance(v, (list, tuple)):
        return [str(x).strip() for x in v if str(x).strip()]
    s = str(v or "").strip()
    if not s:
        return []
    return [x.strip() for x in re.split(r"[،,؛;]\s*", s) if x.strip()]


TRUE_WORDS = ("1", "true", "yes", "دارد", "بله", "on")


def display_value(db, f, v) -> str:
    opts = {o["value"]: o["label"] for o in field_options(db, f)} if f.kind in ("enum", "multi") else {}
    if f.kind == "bool":
        return "دارد" if str(v).strip().lower() in TRUE_WORDS else "ندارد"
    if f.kind == "multi":
        return "، ".join(opts.get(x, x) for x in _as_list(v))
    if f.kind == "enum":
        return opts.get(str(v).strip(), str(v).strip())
    return str(v).strip()


def spec_rows(db, product, fields: list | None = None) -> list[dict]:
    """Labelled, grouped, schema-ordered rows; empty values are dropped (storefront never shows N/A)."""
    specs = _jl(getattr(product, "specs_json", "{}"), {})
    if not specs:
        return []
    fields = fields if fields is not None else fields_for(db, getattr(product, "product_type", "") or "")
    rows, used = [], set()
    for f in fields:
        v = specs.get(f.key)
        if is_empty(v):
            continue
        used.add(f.key)
        if f.key in LIVE_OPTION_FIELDS:
            continue  # builder matching tags, not a spec line
        rows.append({"key": f.key, "label": f.label_fa, "value": display_value(db, f, v), "unit": f.unit or "",
                     "group": f.group_fa or "", "comparable": bool(f.comparable)})
    for k, v in specs.items():
        if k in used or is_empty(v) or k in LIVE_OPTION_FIELDS:
            continue
        rows.append({"key": k, "label": k, "value": "، ".join(_as_list(v)) if isinstance(v, list) else str(v).strip(),
                     "unit": "", "group": "", "comparable": False})
    return rows


def coerce_specs(db, product_type: str, specs: dict) -> dict:
    """Clean an admin payload against the schema: numbers parsed, enum/multi limited to options
    (except live-option fields), bools normalised, empties dropped. Unknown keys kept as text."""
    fields = {f.key: f for f in fields_for(db, product_type)}
    out: dict = {}
    for k, v in (specs or {}).items():
        k = str(k).strip()[:64]
        if not k or is_empty(v):
            continue
        f = fields.get(k)
        if f is None:
            out[k] = "، ".join(_as_list(v)) if isinstance(v, list) else str(v).strip()[:500]
            continue
        if f.kind == "number":
            sv = str(v).strip().translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٫", "0123456789."))
            try:
                n = float(sv)
                out[k] = int(n) if n.is_integer() else n
            except ValueError:
                raise HTTPException(422, f"«{f.label_fa}» باید عدد باشد")
        elif f.kind == "bool":
            out[k] = str(v).strip().lower() in TRUE_WORDS
        elif f.kind in ("enum", "multi"):
            label_to_val = {o["label"]: o["value"] for o in field_options(db, f)}
            vals = [label_to_val.get(x, x) for x in _as_list(v)]
            # values outside the option list (old imported text) are kept so a save never loses data;
            # the admin form flags them so they can be mapped onto an option.
            if f.kind == "enum":
                out[k] = vals[0] if vals else ""
            else:
                out[k] = vals
        else:
            out[k] = str(v).strip()[:500]
    return out


def normalize_specs(specs: dict, fields: list, db=None) -> tuple[dict, bool]:
    """Rename free-form keys onto schema keys using labels + aliases; enum labels -> values."""
    alias_map: dict[str, str] = {}
    for f in fields:
        alias_map[f.label_fa.strip()] = f.key
        for al in _jl(getattr(f, "aliases_json", "[]"), []):
            alias_map[str(al).strip()] = f.key
    by_key = {f.key: f for f in fields}
    out: dict = {}
    changed = False
    for k, v in (specs or {}).items():
        nk = alias_map.get(str(k).strip(), k)
        if nk != k:
            changed = True
        f = by_key.get(nk)
        if f is not None and f.kind in ("enum", "multi") and isinstance(v, str):
            opts = field_options(db, f)
            lab = {o["label"].strip(): o["value"] for o in opts}
            vals = {o["value"] for o in opts}
            parts = _as_list(v) if f.kind == "multi" else [v.strip()]
            mapped = [lab.get(x, x) for x in parts]
            if all(x in vals for x in mapped):
                v = mapped if f.kind == "multi" else mapped[0]
                changed = True
            # values outside the vocabulary stay as text; the admin fixes them in the form
        if nk in out and not is_empty(out[nk]):
            if not is_empty(v) and str(v).strip() != str(out[nk]).strip() and not isinstance(v, list):
                out[nk] = f"{out[nk]}؛ {v}" if not isinstance(out[nk], list) else out[nk]
            continue
        out[nk] = v
    return out, changed
