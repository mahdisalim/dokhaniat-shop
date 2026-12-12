"""Legacy normalization for imported site JSON: drop old guide links, inject FAQ if missing."""
from __future__ import annotations

OLD_HREFS = {
    # "/guides" is the blog now (kept as a real link)
    "/downloads",
    "/guide",
    "/download",
    "/help",
    "/support/guides",
    "/support/downloads",
    "/support#guides",
    "/support#downloads",
}
OLD_LABELS = {"راهنما و دانلود", "راهنمای نصب", "دانلودها"}
DROP_SLUGS = {"guides", "downloads", "guide", "download"}


def _rewrite_link(link: dict) -> dict:
    href = (link.get("href") or "").strip()
    label = (link.get("label") or "").strip()
    if href in OLD_HREFS or label in OLD_LABELS:
        return {**link, "href": "/faq", "label": "سوالات متداول"}
    return link


def _ensure_link(links: list, label: str, href: str) -> list:
    if any((l.get("href") or "").split("#")[0] == href for l in links):
        return links
    return list(links) + [{"label": label, "href": href}]



def _as_contact_entries(raw) -> list[dict]:
    """Coerce a scalar or list into [{value, label?}]. Drops empty values."""
    out: list[dict] = []
    if raw is None or raw == "":
        return out
    if isinstance(raw, str):
        v = raw.strip()
        return [{"value": v}] if v else out
    if not isinstance(raw, list):
        return out
    seen: set[str] = set()
    for it in raw:
        value = label = ""
        if isinstance(it, str):
            value = it.strip()
        elif isinstance(it, dict):
            value = str(
                it.get("value") or it.get("text") or it.get("phone")
                or it.get("email") or it.get("address") or ""
            ).strip()
            label = str(it.get("label") or it.get("title") or it.get("name") or "").strip()
        if not value or value in seen:
            continue
        seen.add(value)
        entry = {"value": value}
        if label:
            entry["label"] = label
        out.append(entry)
    return out


def normalize_contact(contact: dict) -> tuple[dict, bool]:
    """Migrate scalar phone/email/address into lists and keep scalars = first entry.

    If a list key is present, that list is the source of truth — including when it
    is empty, in which case the legacy scalar is cleared. A scalar is adopted only
    when the list key is absent (first migration of old payloads). Safe to rerun.
    """
    if not isinstance(contact, dict):
        return {}, bool(contact)
    nxt = dict(contact)
    changed = False
    for list_key, scalar_key in (("phones", "phone"), ("emails", "email"), ("addresses", "address")):
        has_list = list_key in nxt
        entries = _as_contact_entries(nxt.get(list_key)) if has_list else []
        scalar = nxt.get(scalar_key)
        scalar_s = scalar.strip() if isinstance(scalar, str) else (str(scalar).strip() if scalar else "")
        if not has_list and scalar_s:
            entries = [{"value": scalar_s}]
        first = entries[0]["value"] if entries else ""
        old_entries = nxt.get(list_key)
        if old_entries != entries or (nxt.get(scalar_key) or "") != first:
            nxt[list_key] = entries
            nxt[scalar_key] = first
            changed = True
    return nxt, changed


def persist_normalized_site() -> dict:
    """Load the live SiteContent row, normalize, and write back if it changed.

    Prints one JSON object and no secrets. Intended to run inside shop-catalog:
      PYTHONPATH=/app python -m app.site_content
    """
    import json
    from app.db import SessionLocal
    from app.models import SiteContent

    db = SessionLocal()
    try:
        row = db.query(SiteContent).order_by(SiteContent.id).first()
        if not row:
            return {"ok": True, "changed": False, "reason": "no-row"}
        try:
            current = json.loads(row.payload_json or "{}")
        except json.JSONDecodeError:
            return {"ok": False, "error": "invalid-json"}
        patched, changed = normalize_site_payload(current)
        contact = (patched.get("site") or {}).get("contact") or {}
        summary = {
            "ok": True,
            "changed": changed,
            "phones": len(contact.get("phones") or []),
            "emails": len(contact.get("emails") or []),
            "addresses": len(contact.get("addresses") or []),
        }
        if changed:
            row.payload_json = json.dumps(patched, ensure_ascii=False)
            db.commit()
        return summary
    finally:
        db.close()


def normalize_site_payload(payload: dict, faq_default: dict | None = None) -> tuple[dict, bool]:
    """Return (payload, changed). Safe to run repeatedly; does not overwrite an existing faq."""
    if not isinstance(payload, dict):
        payload = {}
    changed = False

    if faq_default and not payload.get("faq"):
        payload["faq"] = faq_default
        changed = True

    site = payload.get("site") if isinstance(payload.get("site"), dict) else {}
    contact = site.get("contact") if isinstance(site.get("contact"), dict) else {}
    new_contact, contact_changed = normalize_contact(contact)
    if contact_changed:
        site["contact"] = new_contact
        changed = True

    nav = list(site.get("nav") or [])
    new_nav = [_rewrite_link(l) if isinstance(l, dict) else l for l in nav]
    new_nav = _ensure_link(new_nav, "سوالات متداول", "/faq")
    if new_nav != nav:
        site["nav"] = new_nav
        changed = True

    footer = site.get("footer") if isinstance(site.get("footer"), dict) else {}
    cols = footer.get("columns") or []
    new_cols = []
    cols_changed = False
    for col in cols:
        if not isinstance(col, dict):
            new_cols.append(col)
            continue
        links = [_rewrite_link(l) if isinstance(l, dict) else l for l in (col.get("links") or [])]
        if (col.get("title") or "").strip() == "پشتیبانی":
            links = _ensure_link(links, "ثبت تیکت", "/support/tickets/new")
        if links != (col.get("links") or []):
            cols_changed = True
        new_cols.append({**col, "links": links})
    if cols_changed:
        footer["columns"] = new_cols
        site["footer"] = footer
        changed = True

    if site:
        payload["site"] = {**(payload.get("site") or {}), **site}

    support = payload.get("support") if isinstance(payload.get("support"), dict) else {}
    pages = support.get("pages") or []
    kept = [p for p in pages if not (isinstance(p, dict) and p.get("slug") in DROP_SLUGS)]
    if kept != pages:
        support["pages"] = kept
        payload["support"] = support
        changed = True

    home = payload.get("home") if isinstance(payload.get("home"), dict) else {}
    for key in ("features", "trust"):
        items = home.get(key) or []
        updated = []
        key_changed = False
        for it in items:
            if not isinstance(it, dict):
                updated.append(it)
                continue
            body = it.get("body") or ""
            if "دانلود" in body or body == "راهنما و پاسخ‌گویی برای راه‌اندازی":
                nxt = {**it}
                if "دانلود" in body:
                    nxt["body"] = body.replace("راهنما، دانلودها و پاسخ‌گویی تیم آی‌سنس", "سوالات متداول و پاسخ‌گویی تیم آی‌سنس").replace("دانلودها", "سوالات متداول")
                else:
                    nxt["body"] = "پاسخ‌گویی برای راه‌اندازی؛ پرسش‌های رایج در سوالات متداول"
                updated.append(nxt)
                key_changed = True
            else:
                updated.append(it)
        if key_changed:
            home[key] = updated
            payload["home"] = {**(payload.get("home") or {}), **home}
            changed = True

    return payload, changed


if __name__ == "__main__":
    import json
    print(json.dumps(persist_normalized_site(), ensure_ascii=False))
