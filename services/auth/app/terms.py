"""Public, file-backed terms content and signup acceptance helpers."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app import branding
from app.models import TermsAcceptance
from app.ratelimit import client_ip

PERSONAS = ("customer", "vendor", "creator")
TERMS_PATH = Path(__file__).resolve().parents[1] / "content" / "terms.md"
router = APIRouter(tags=["terms"])


def _read_terms() -> tuple[str, str, dict[str, list[dict[str, str]]]]:
    raw = TERMS_PATH.read_text(encoding="utf-8")
    parts = raw.split("---", 2)
    if len(parts) != 3:
        raise RuntimeError("terms.md must have a front matter block")
    front_matter, body = parts[1], parts[2]
    version_match = re.search(r"^version:\s*(\S+)\s*$", front_matter, re.MULTILINE)
    title_match = re.search(r"^title:\s*(.*?)\s*$", front_matter, re.MULTILINE)
    if not version_match or not title_match:
        raise RuntimeError("terms.md must define version and title")

    groups: dict[str, list[dict[str, str]]] = {}
    group: str | None = None
    heading: str | None = None
    lines: list[str] = []

    def finish_section() -> None:
        nonlocal heading, lines
        if heading and group is not None and (group == "common" or group in PERSONAS):
            content = "\n".join(lines).strip()
            groups.setdefault(group, []).append({"heading": heading, "content": content})
        heading = None
        lines = []

    for line in body.splitlines():
        if line.startswith("## "):
            finish_section()
            group = line[3:].strip().lower()
        elif line.startswith("### "):
            finish_section()
            heading = line[4:].strip()
        elif heading:
            lines.append(line)
    finish_section()

    if not groups.get("common") or any(not groups.get(persona) for persona in PERSONAS):
        raise RuntimeError("terms.md must define common and persona sections")
    return version_match.group(1), title_match.group(1), groups


def current_terms_version() -> str:
    return _read_terms()[0]


def require_terms_acceptance(accept_terms: bool, submitted_version: str | None = None) -> str:
    if not accept_terms:
        raise HTTPException(
            status_code=422,
            detail={"message_fa": "برای ثبت‌نام باید قوانین و مقررات را بپذیرید.", "code": "terms_not_accepted"},
        )
    version = current_terms_version()
    if submitted_version and submitted_version != version:
        raise HTTPException(
            status_code=409,
            detail={"message_fa": "نسخهٔ قوانین تغییر کرده است؛ صفحه را تازه‌سازی و دوباره تأیید کنید.",
                    "code": "terms_version_changed"},
        )
    return version


def record_terms_acceptance(
    db: Session,
    user_id: int,
    persona: str,
    terms_version: str,
    request: Request | None = None,
) -> None:
    existing = db.query(TermsAcceptance.id).filter_by(
        user_id=user_id, persona=persona, terms_version=terms_version,
    ).first()
    if existing:
        return
    client = request.client if request is not None else None
    user_agent = request.headers.get("user-agent") if request is not None else None
    ip = client_ip(request) if request is not None else None
    db.add(TermsAcceptance(
        user_id=user_id,
        persona=persona,
        terms_version=terms_version,
        accepted_at=datetime.now(timezone.utc),
        ip=(ip[:64] if ip and ip != "unknown" else (client.host[:64] if client and client.host else None)),
        user_agent=user_agent[:512] if user_agent else None,
    ))


@router.get("/terms")
def get_terms(persona: str | None = Query(None)):
    if persona not in PERSONAS:
        raise HTTPException(
            status_code=422,
            detail={"message_fa": "نوع حساب برای نمایش قوانین معتبر نیست.", "code": "invalid_persona"},
        )
    version, title, groups = _read_terms()
    brand = branding.BRAND_FA
    sections = groups["common"] + groups[persona]
    return {
        "version": version,
        "title": title.replace("{brand}", brand),
        "sections": [
            {"heading": item["heading"].replace("{brand}", brand),
             "content": item["content"].replace("{brand}", brand)}
            for item in sections
        ],
    }
