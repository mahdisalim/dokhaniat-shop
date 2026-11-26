"""One-time data step for the shop improvement plan (013). Idempotent and guarded by a
builder_config marker so later admin edits are never reverted. Run from app.seed.

Products, requires links and kits are not seeded: they are added from admin.
"""
from __future__ import annotations

from app.branding import BRAND_FA
import json

from app.models import Article, BuilderConfig, Category, Product, ProductType, ProductTypeField

MARKER = "plan_seed_v1"

# Product types + typed fields come from content/product-schema.yaml (insert-missing only).

# Educational drafts (generic, no specs / numbers / prices). Saved as DRAFT for Mahdi to review.
def _h(t, level=2):
    return {"type": "heading", "level": level, "text": t}


def _p(html):
    return {"type": "paragraph", "html": html}


def _ul(*items, ordered=False):
    return {"type": "list", "ordered": ordered, "items": list(items)}


def _tip(html, tone="tip"):
    return {"type": "callout", "tone": tone, "html": html}


def _cta(title="برای طراحی سیستم خودتان مشاوره بگیرید", text="فهرست اتاق‌ها و نیازهایتان را بفرستید تا کارشناسان " + BRAND_FA + " تجهیزات و زیرساخت لازم را دقیق مشخص کنند."):
    return {"type": "cta", "title": title, "text": text, "label": "درخواست مشاوره"}


ARTICLES = [
    {
        "slug": "what-is-bms", "category": "هتل و ساختمان", "tags": ["BMS", "مدیریت ساختمان", "ساختمان هوشمند"],
        "title": "BMS چیست؟ آشنایی با سیستم مدیریت هوشمند ساختمان",
        "excerpt": "BMS یا سیستم مدیریت ساختمان، تأسیسات یک ساختمان را از یک نقطه پایش و کنترل می‌کند. در این راهنما می‌خوانید BMS چه بخش‌هایی را مدیریت می‌کند، از چه اجزایی ساخته شده و چه تفاوتی با خانهٔ هوشمند دارد.",
        "products": [],
        "blocks": [
            _p("هر ساختمان بزرگ، از یک برج اداری تا یک هتل یا مجتمع مسکونی، ده‌ها سیستم جداگانه دارد: گرمایش و سرمایش، تهویه، روشنایی، کنترل تردد، اعلام حریق و پمپ‌ها. اگر هر کدام جدا کار کنند، مدیریتشان سخت و پرهزینه است. <b>BMS</b> برای حل همین مسئله به وجود آمده است."),
            _h("BMS چیست؟"),
            _p("<b>BMS</b> مخفف <b>Building Management System</b> به معنای «سیستم مدیریت ساختمان» است؛ گاهی به آن <b>BAS</b> (Building Automation System) هم می‌گویند. BMS مجموعه‌ای از سخت‌افزار و نرم‌افزار است که تأسیسات مکانیکی و الکتریکی ساختمان را به هم وصل می‌کند تا بتوان وضعیت آن‌ها را از یک نقطه دید، کنترل کرد و برایشان برنامه و سناریو تعریف کرد."),
            _tip("به زبان ساده: BMS مثل «مغز» ساختمان است؛ اطلاعات را از حسگرها می‌گیرد، بر اساس قوانینی که تعریف شده تصمیم می‌گیرد و به تجهیزات فرمان می‌دهد.", "info"),
            _h("BMS چه بخش‌هایی را مدیریت می‌کند؟"),
            _ul(
                "<b>گرمایش، سرمایش و تهویه (HVAC):</b> کنترل دما، زمان‌بندی روشن و خاموش شدن تجهیزات و تنظیم تهویه بر اساس حضور افراد یا شرایط محیط.",
                "<b>روشنایی:</b> زمان‌بندی، کنترل بر اساس حضور یا نور روز و خاموش کردن خودکار فضاهای بدون استفاده.",
                "<b>کنترل تردد و امنیت:</b> هماهنگی با کارت‌خوان‌ها، درها، آیفون تصویری و دوربین‌ها.",
                "<b>پایش انرژی:</b> اندازه‌گیری مصرف برق، آب و گاز و شناسایی بخش‌های پرمصرف.",
                "<b>هشدارها:</b> اعلام خطا یا وضعیت غیرعادی تجهیزات، نشت آب و هماهنگی با سیستم اعلام حریق.",
            ),
            _h("اجزای اصلی یک سیستم BMS"),
            _h("۱. حسگرها", 3),
            _p("حسگرها چشم و گوش سیستم‌اند؛ مثل حسگر دما و رطوبت، حسگر حضور، حسگر نور، کیفیت هوا یا نشت آب. اطلاعات واقعی محیط را به سیستم می‌دهند."),
            _h("۲. کنترلرها", 3),
            _p("کنترلرها اطلاعات حسگرها را دریافت می‌کنند و بر اساس منطق و برنامهٔ تعریف‌شده تصمیم می‌گیرند؛ مثلاً اگر دمای یک فضا از مقدار تنظیم‌شده بالاتر رفت، فرمان سرمایش صادر کنند."),
            _h("۳. عملگرها", 3),
            _p("عملگرها فرمان کنترلر را اجرا می‌کنند: رله‌ها، شیرهای موتوری، دمپرها، درایوهای موتور و کلیدهایی که مدارها را قطع و وصل می‌کنند."),
            _h("۴. شبکه و پروتکل‌های ارتباطی", 3),
            _p("اجزای سیستم باید با هم «حرف بزنند». برای این کار از پروتکل‌های ارتباطی استفاده می‌شود؛ چند نمونهٔ رایج:"),
            _ul(
                "<b>BACnet:</b> پروتکل استاندارد و رایج در اتوماسیون ساختمان، به‌ویژه برای تأسیسات HVAC.",
                "<b>KNX:</b> استاندارد شناخته‌شده برای کنترل روشنایی، پرده، دما و دیگر تجهیزات ساختمان و خانه.",
                "<b>Modbus:</b> پروتکلی ساده و پرکاربرد برای ارتباط با تجهیزات صنعتی و تأسیساتی.",
            ),
            _p("در بسیاری از پروژه‌ها چند پروتکل کنار هم استفاده می‌شوند و درگاه‌ها (Gateway) وظیفهٔ ارتباط بین آن‌ها را دارند."),
            _h("۵. نرم‌افزار نظارتی", 3),
            _p("نرم‌افزار نظارتی همان چیزی است که اپراتور یا مدیر ساختمان می‌بیند: نمای کلی تأسیسات، وضعیت لحظه‌ای تجهیزات، هشدارها، گزارش‌ها و امکان تعریف برنامه‌های زمانی و سناریوها."),
            _h("مزایای استفاده از BMS"),
            _ul(
                "<b>کاهش هدررفت انرژی:</b> تجهیزات فقط وقتی و به اندازه‌ای که لازم است کار می‌کنند.",
                "<b>آسایش بیشتر:</b> دما، نور و تهویهٔ مناسب برای ساکنان و کارکنان.",
                "<b>مدیریت متمرکز:</b> دیدن و کنترل همهٔ تأسیسات از یک نقطه.",
                "<b>نگهداری بهتر:</b> تشخیص زودهنگام خطا و برنامه‌ریزی تعمیرات پیش از خرابی جدی.",
                "<b>امنیت و ایمنی:</b> هماهنگی سیستم‌های امنیتی و هشدار در شرایط اضطراری.",
            ),
            _h("تفاوت BMS با خانهٔ هوشمند"),
            {"type": "table", "header": True, "rows": [
                ["", "BMS", "خانهٔ هوشمند"],
                ["مقیاس", "کل ساختمان و تأسیسات مشترک", "یک واحد یا خانه"],
                ["کاربر اصلی", "مدیر ساختمان و تیم تأسیسات", "ساکنان خانه"],
                ["تمرکز", "بهره‌وری، انرژی، نگهداری و ایمنی", "آسایش، راحتی و سناریوهای شخصی"],
                ["نمونهٔ کار", "پایش موتورخانه و تهویهٔ مشاعات", "کنترل روشنایی و پردهٔ اتاق با کلید یا موبایل"],
            ]},
            _p("این دو رقیب هم نیستند؛ در یک مجتمع مسکونی هوشمند، BMS تأسیسات مشترک را مدیریت می‌کند و هر واحد می‌تواند سیستم خانهٔ هوشمند خودش را داشته باشد."),
            _h("BMS کجا استفاده می‌شود؟"),
            _ul(
                "<b>هتل‌ها:</b> مدیریت تأسیسات مرکزی در کنار سیستم مدیریت اتاق مهمان (GRMS).",
                "<b>ساختمان‌های اداری و تجاری:</b> کنترل تهویه، روشنایی و پایش انرژی در طبقات.",
                "<b>مجتمع‌های مسکونی:</b> مدیریت مشاعات، موتورخانه، پارکینگ، ورودی‌ها و آیفون تصویری.",
                "<b>بیمارستان‌ها، دانشگاه‌ها و مراکز خرید:</b> جایی که تأسیسات زیاد و حساس‌اند.",
            ),
            _h(BRAND_FA + " و مدیریت هوشمند ساختمان"),
            _p(BRAND_FA + " در زمینهٔ تجهیزات هوشمندسازی خانه، هتل و ساختمان فعالیت می‌کند. هر ساختمان نیازها و زیرساخت متفاوتی دارد؛ برای همین انتخاب تجهیزات و طراحی سیستم باید بر اساس نقشه، کاربری و تأسیسات همان ساختمان انجام شود."),
            _tip("پیش از خرید تجهیزات، نیازهای ساختمان را با یک کارشناس بررسی کنید تا سیستم از ابتدا درست و قابل توسعه طراحی شود."),
            _cta("برای مدیریت هوشمند ساختمان خود مشاوره بگیرید",
                 "نوع ساختمان و نیازهایتان را بفرستید تا کارشناسان " + BRAND_FA + " راهکار مناسب را با شما بررسی کنند."),
        ],
    },
]


def _now():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc)


def load_articles() -> list[dict]:
    """Seed articles: ARTICLES_PATH (vertical content pack YAML) when set, else the built-in draft."""
    import os
    from pathlib import Path
    p = (os.environ.get("ARTICLES_PATH") or "").strip()
    if p and Path(p).exists():
        import yaml
        data = yaml.safe_load(Path(p).read_text(encoding="utf-8")) or {}
        out = []
        for a in data.get("articles") or []:
            blocks = []
            for b in a.get("blocks") or []:
                if "h" in b:
                    blocks.append(_h(b["h"]))
                elif "p" in b:
                    blocks.append(_p(b["p"]))
                elif "ul" in b:
                    blocks.append(_ul(*b["ul"]))
                elif "tip" in b:
                    blocks.append(_tip(b["tip"], b.get("tone", "tip")))
            out.append({"slug": a["slug"], "title": a["title"], "excerpt": a.get("excerpt", ""), "category": a.get("category", ""),
                        "tags": a.get("tags") or [], "blocks": blocks, "status": a.get("status", "draft"),
                        "cover": a.get("cover")})
        return out
    return ARTICLES


def _schema_path():
    from pathlib import Path
    import os
    here = Path(__file__).resolve()
    # White-label: a vertical pack can point PRODUCT_SCHEMA_PATH at its own attribute schema
    # (e.g. /app/content/verticals/tobacco/product-schema.yaml). Insert-missing only.
    env_path = (os.environ.get("PRODUCT_SCHEMA_PATH") or "").strip()
    cands = ([Path(env_path)] if env_path else []) + [Path("/app/content/product-schema.yaml")] + [d / "content" / "product-schema.yaml" for d in list(here.parents)[1:4]]
    for c in cands:
        if c.exists():
            return c
    return None


def seed_schema(db, cat_id=None) -> dict:
    """Insert product types and typed fields that do not exist yet; never overwrite admin edits."""
    import yaml
    path = _schema_path()
    if not path:
        return {"types": 0, "fields": 0}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    groups = list(data.get("groups") or [])
    nt = nf = 0
    for i, t in enumerate(data.get("types") or []):
        # optional "category: <slug>" binds the type to a category (category attribute schema / filters)
        tcat = cat_id
        if t.get("category"):
            c = db.query(Category).filter(Category.slug == t["category"]).first()
            tcat = c.id if c else cat_id
        row = db.query(ProductType).filter(ProductType.key == t["key"]).first()
        if not row:
            db.add(ProductType(key=t["key"], label_fa=t["label"], category_id=tcat,
                               is_key_family=bool(t.get("key_family")), sort_order=i * 10))
            nt += 1
        elif row.category_id is None and tcat is not None:
            row.category_id = tcat  # fill a missing binding; never move an admin-assigned type
    db.flush()
    seq: dict[str, int] = {}
    for f in data.get("fields") or []:
        for tk in f.get("types") or []:
            g = f.get("group") or ""
            # group order first, then file order inside the group
            base = (groups.index(g) if g in groups else len(groups)) * 1000
            seq[tk] = seq.get(tk, 0) + 1
            if db.query(ProductTypeField).filter(ProductTypeField.type_key == tk, ProductTypeField.key == f["key"]).first():
                continue
            opts = []
            for o in f.get("options") or []:
                opts.append({"value": str(o["value"]), "label": str(o.get("label") or o["value"])} if isinstance(o, dict)
                            else {"value": str(o), "label": str(o)})
            db.add(ProductTypeField(
                type_key=tk, key=f["key"], label_fa=f["label"], kind=f.get("kind") or "text", unit=str(f.get("unit") or ""),
                options_json=json.dumps(opts, ensure_ascii=False), group_fa=g, help_fa=str(f.get("help") or "")[:255],
                filterable=bool(f.get("filterable")), comparable=bool(f.get("comparable", True)),
                aliases_json=json.dumps(f.get("aliases") or [], ensure_ascii=False), sort_order=base + seq[tk] * 10,
            ))
            nf += 1
    db.flush()
    return {"types": nt, "fields": nf}


def run(db) -> dict:
    """Typed schema, builder rules and the educational article draft. No products are created here:
    products, requires links and kits are added from admin."""
    report: dict = {}
    if db.query(BuilderConfig).filter(BuilderConfig.key == MARKER).first():
        return {"skipped": True}
    building = db.query(Category).filter(Category.slug == "smart-building").first()
    report["schema"] = seed_schema(db, building.id if building else None)
    db.flush()

    # Builder matching is by type / spec fields; legacy per-product builder tags are cleared.
    for p in db.query(Product).filter(Product.deleted_at.is_(None)).all():
        if p.builder_enabled or (p.builder_needs_json or "[]") != "[]":
            p.builder_enabled = False
            p.builder_needs_json = "[]"
            p.builder_rooms_json = "[]"
            p.builder_prereq_skus_json = "[]"
            p.builder_alt_skus_json = "[]"
    db.flush()
    try:
        from app.builder.seed import seed_builder_rules
        seed_builder_rules(db)
    except FileNotFoundError:
        pass

    from app.blog import clean_blocks, plain_text, reading_minutes
    n = 0
    for i, art in enumerate(load_articles()):
        if db.query(Article).filter(Article.slug == art["slug"]).first():
            continue
        blocks = clean_blocks([b for b in art["blocks"] if b.get("type") != "product"])
        db.add(Article(slug=art["slug"], title_fa=art["title"], excerpt_fa=art["excerpt"], status=art.get("status") or "draft", sort_order=i,
                       blocks_json=json.dumps(blocks, ensure_ascii=False), body_fa=plain_text(blocks),
                       reading_minutes=reading_minutes(blocks), category_fa=art["category"],
                       tags_json=json.dumps(art["tags"], ensure_ascii=False), author_fa="تیم " + BRAND_FA,
                       meta_title_fa=art["title"], meta_description_fa=art["excerpt"][:300],
                       cover_path=art.get("cover") or None,
                       published_at=_now() if art.get("status") == "published" else None))

        n += 1
    report["article_drafts"] = n

    db.add(BuilderConfig(key=MARKER, value_json=json.dumps(report, ensure_ascii=False)))
    db.commit()
    return report


if __name__ == "__main__":
    from app.db import SessionLocal
    s = SessionLocal()
    try:
        print(json.dumps(run(s), ensure_ascii=False))
    finally:
        s.close()
