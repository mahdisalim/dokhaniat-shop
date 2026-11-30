"""Blog content: structured blocks (no markdown/HTML knowledge needed), sanitized on save.

Block types:
  heading   {level: 2|3, text}
  paragraph {html}                 inline subset only: b strong i em a[href] br
  list      {ordered: bool, items: [html]}
  quote     {html, cite}
  image     {src, srcset, alt, caption}
  table     {rows: [[text]], header: bool}
  callout   {tone: info|tip|warn, html}
  product   {product_id}
  cta       {title, text, label}   consultation call-to-action (links to /consult)
"""
from __future__ import annotations

import html as _html
import json
import math
import re
from html.parser import HTMLParser

BLOCK_TYPES = ("heading", "paragraph", "list", "quote", "image", "table", "callout", "product", "video", "cta")
INLINE_TAGS = {"b": "b", "strong": "b", "i": "i", "em": "i", "a": "a", "br": "br"}
MAX_BLOCKS = 300


def _safe_href(h: str) -> str:
    h = (h or "").strip()
    if h.startswith("/") and not h.startswith("//"):
        return h[:500]
    if re.match(r"^https?://", h, re.I) or re.match(r"^mailto:|^tel:", h, re.I):
        return h[:500]
    return ""


class _Inline(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.stack: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag.lower() in ("script", "style", "template", "iframe", "object"):
            self.skip += 1
            return
        t = INLINE_TAGS.get(tag.lower())
        if not t:
            return
        if t == "br":
            self.out.append("<br>")
            return
        if t == "a":
            href = _safe_href(dict(attrs).get("href") or "")
            if not href:
                return
            self.out.append(f'<a href="{_html.escape(href, quote=True)}">')
        else:
            self.out.append(f"<{t}>")
        self.stack.append(t)

    def handle_endtag(self, tag):
        if tag.lower() in ("script", "style", "template", "iframe", "object"):
            self.skip = max(0, self.skip - 1)
            return
        t = INLINE_TAGS.get(tag.lower())
        if t and t != "br" and t in self.stack:
            while self.stack:
                x = self.stack.pop()
                self.out.append(f"</{x}>")
                if x == t:
                    break

    def handle_data(self, data):
        if self.skip:
            return
        self.out.append(_html.escape(data, quote=False))

    def result(self) -> str:
        while self.stack:
            self.out.append(f"</{self.stack.pop()}>")
        return "".join(self.out).strip()


def clean_inline(raw, limit: int = 6000) -> str:
    p = _Inline()
    p.feed(str(raw or "")[: limit * 2])
    p.close()
    out = p.result()
    out = re.sub(r"(<br>\s*){3,}", "<br><br>", out)
    return out[:limit]


def strip_tags(s: str) -> str:
    return _html.unescape(re.sub(r"<[^>]+>", " ", s or "")).strip()


def _txt(v, n: int) -> str:
    s = str(v or "")
    if "<" in s:
        s = strip_tags(clean_inline(s))
    return re.sub(r"\s+", " ", s).strip()[:n]


def _media(v: str) -> str:
    v = (v or "").strip()
    return v[:512] if v.startswith("/media/") or re.match(r"^https?://", v) else ""


def clean_blocks(raw) -> list[dict]:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw or "[]")
        except json.JSONDecodeError:
            raw = []
    out: list[dict] = []
    for b in (raw if isinstance(raw, list) else [])[:MAX_BLOCKS]:
        if not isinstance(b, dict):
            continue
        t = b.get("type")
        if t == "heading":
            text = _txt(b.get("text"), 200)
            if text:
                out.append({"type": t, "level": 3 if int(b.get("level") or 2) == 3 else 2, "text": text})
        elif t == "paragraph":
            h = clean_inline(b.get("html"))
            if strip_tags(h):
                out.append({"type": t, "html": h})
        elif t == "list":
            items = [clean_inline(x, 1500) for x in (b.get("items") or []) if isinstance(x, str)]
            items = [x for x in items if strip_tags(x)][:60]
            if items:
                out.append({"type": t, "ordered": bool(b.get("ordered")), "items": items})
        elif t == "quote":
            h = clean_inline(b.get("html"), 2000)
            if strip_tags(h):
                out.append({"type": t, "html": h, "cite": _txt(b.get("cite"), 120)})
        elif t == "image":
            src = _media(b.get("src") or "")
            if src:
                srcset = ", ".join(x.strip() for x in str(b.get("srcset") or "").split(",")
                                   if re.match(r"^/media/[\w.\-]+ \d+w$", x.strip()))
                out.append({"type": t, "src": src, "srcset": srcset, "alt": _txt(b.get("alt"), 200),
                            "caption": _txt(b.get("caption"), 300)})
        elif t == "table":
            rows = []
            for r in (b.get("rows") or [])[:40]:
                if isinstance(r, list):
                    rows.append([_txt(c, 300) for c in r[:8]])
            if rows and any(any(c for c in r) for r in rows):
                width = max(len(r) for r in rows)
                rows = [r + [""] * (width - len(r)) for r in rows]
                out.append({"type": t, "rows": rows, "header": bool(b.get("header", True))})
        elif t == "callout":
            h = clean_inline(b.get("html"), 2000)
            if strip_tags(h):
                tone = b.get("tone") if b.get("tone") in ("info", "tip", "warn") else "info"
                out.append({"type": t, "tone": tone, "html": h})
        elif t == "video":
            value = b.get("video_id")
            if type(value) is int and value > 0:
                out.append({"type": t, "video_id": value})
        elif t == "product":
            try:
                pid = int(b.get("product_id") or 0)
            except (TypeError, ValueError):
                pid = 0
            if pid > 0:
                out.append({"type": t, "product_id": pid})
        elif t == "cta":
            out.append({"type": t, "title": _txt(b.get("title"), 160) or "برای طراحی سیستم خود مشاوره بگیرید",
                        "text": _txt(b.get("text"), 400), "label": _txt(b.get("label"), 60) or "درخواست مشاوره"})
    return out


def plain_text(blocks: list[dict]) -> str:
    parts = []
    for b in blocks:
        t = b["type"]
        if t == "heading":
            parts.append(b["text"])
        elif t in ("paragraph", "quote", "callout"):
            parts.append(strip_tags(b["html"]))
        elif t == "list":
            parts.extend(strip_tags(x) for x in b["items"])
        elif t == "table":
            parts.extend(" ".join(r) for r in b["rows"])
        elif t == "cta":
            parts.append(b["title"] + " " + b["text"])
    return "\n".join(p for p in parts if p)


def reading_minutes(blocks: list[dict]) -> int:
    words = len(plain_text(blocks).split())
    return max(1, math.ceil(words / 200)) if words else 0


def toc(blocks: list[dict]) -> list[dict]:
    out, n = [], 0
    for b in blocks:
        if b["type"] == "heading":
            n += 1
            out.append({"id": f"h-{n}", "text": b["text"], "level": b["level"]})
    return out


def blocks_from_text(body: str) -> list[dict]:
    """Seed helper: '## heading', '- item', blank-line paragraphs, [text](/link) -> blocks."""
    def inline(s: str) -> str:
        s = _html.escape(s, quote=False)
        s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
        return re.sub(r"\[([^\]]+)\]\((/[^)\s]*|https?://[^)\s]+)\)", r'<a href="\2">\1</a>', s)
    blocks: list[dict] = []
    for chunk in re.split(r"\n\s*\n", (body or "").strip()):
        lines = [ln.rstrip() for ln in chunk.splitlines() if ln.strip()]
        if not lines:
            continue
        i = 0
        while i < len(lines):
            ln = lines[i]
            if ln.startswith("### ") or ln.startswith("## "):
                blocks.append({"type": "heading", "level": 3 if ln.startswith("### ") else 2, "text": ln.lstrip("# ").strip()})
                i += 1
            elif re.match(r"^(- |\d+\. )", ln):
                ordered = bool(re.match(r"^\d+\. ", ln))
                items = []
                while i < len(lines) and re.match(r"^(- |\d+\. )", lines[i]):
                    items.append(inline(re.sub(r"^(- |\d+\. )", "", lines[i])))
                    i += 1
                blocks.append({"type": "list", "ordered": ordered, "items": items})
            elif ln.startswith("> "):
                blocks.append({"type": "callout", "tone": "tip", "html": inline(ln[2:])})
                i += 1
            else:
                para = []
                while i < len(lines) and not re.match(r"^(#{2,3} |- |\d+\. |> )", lines[i]):
                    para.append(inline(lines[i]))
                    i += 1
                blocks.append({"type": "paragraph", "html": "<br>".join(para)})
    return clean_blocks(blocks)


# --- tags -------------------------------------------------------------------------
import unicodedata as _ud

_AR_FA = str.maketrans({"ي": "ی", "ى": "ی", "ك": "ک", "ۀ": "هٔ", "ة": "ه", "\u200b": "", "\u200d": "", "\ufeff": "", "\u200e": "", "\u200f": ""})
MAX_TAG = 40


def normalize_tag(raw) -> str:
    """Canonical tag text: NFC, Arabic ي/ك → Persian ی/ک, one ZWNJ max (none at word edges),
    collapsed spaces, no '#'. Case is kept for display; comparisons go through tag_slug (Latin lower-cased)."""
    s = _ud.normalize("NFC", str(raw or "")).translate(_AR_FA)
    s = s.replace("#", " ").replace("_", " ")
    s = re.sub(r"\u200c+", "\u200c", s)
    s = re.sub(r"\s*\u200c\s*", lambda m: " " if " " in m.group(0) else "\u200c", s)
    s = re.sub(r"\s+", " ", s).strip(" \u200c")
    return s[:MAX_TAG].strip(" \u200c")


def normalize_tags(raw, limit: int = 15) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    items = raw if isinstance(raw, list) else re.split(r"[,،\n]", str(raw or ""))
    for t in items:
        n = normalize_tag(t)
        k = tag_slug(n)
        if n and k and k not in seen:
            seen.add(k)
            out.append(n)
    return out[:limit]


def tag_slug(tag: str) -> str:
    """URL slug that keeps Persian letters: spaces / ZWNJ / punctuation → '-'."""
    s = "".join(ch.lower() if "LATIN" in _ud.name(ch, "") else ch for ch in normalize_tag(tag))
    s = re.sub(r"[\s\u200c]+", "-", s)
    s = "".join(ch for ch in s if ch == "-" or ch.isalnum())
    return re.sub(r"-+", "-", s).strip("-")


def rank_related(current: dict, others: list[dict], limit: int = 3) -> list[dict]:
    """Related articles: most shared tags, then same category, then newest.
    Items: {id, tags: [str], category: str, published: sortable (iso str / datetime / None)}."""
    mine = {tag_slug(t) for t in current.get("tags") or []}
    cat = current.get("category") or ""

    def key(o):
        shared = len(mine & {tag_slug(t) for t in o.get("tags") or []})
        same = 1 if cat and o.get("category") == cat else 0
        pub = o.get("published")
        return (-shared, -same, str(pub or ""), o.get("id") or 0)

    pool = [o for o in others if o.get("id") != current.get("id")]
    pool.sort(key=lambda o: (str(o.get("published") or ""), o.get("id") or 0), reverse=True)  # newest first
    pool.sort(key=lambda o: key(o)[:2])  # stable: shared tags, then same category
    return pool[:limit]
