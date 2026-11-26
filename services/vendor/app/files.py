"""Private file storage for vendor documents and logos (VENDOR_MEDIA_DIR, a volume of this service).

Names are generated (never the client's), contents are sniffed (not trusted from the extension or
Content-Type) and documents are only ever served through authenticated endpoints.
"""
from __future__ import annotations

import hashlib
import secrets
from pathlib import Path

from fastapi import HTTPException, UploadFile
from fastapi.responses import FileResponse

from app.config import settings

DOC_TYPES = {".pdf": "application/pdf", ".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
LOGO_TYPES = {".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}


def sniff(data: bytes) -> str | None:
    h = data[:16]
    if h.startswith(b"%PDF-"):
        return ".pdf"
    if h.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if h.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if h[:4] == b"RIFF" and h[8:12] == b"WEBP":
        return ".webp"
    return None


def root() -> Path:
    return Path(settings.vendor_media_dir)


async def read_limited(file: UploadFile, max_mb: int) -> bytes:
    limit = max_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if not data:
        raise HTTPException(422, detail={"message_fa": "فایل خالی است", "code": "empty_file"})
    if len(data) > limit:
        raise HTTPException(413, detail={"message_fa": f"حجم فایل بیش از {max_mb} مگابایت است", "code": "file_too_large"})
    return data


def store(data: bytes, sub: str, allowed: dict[str, str]) -> dict:
    ext = sniff(data)
    if ext not in allowed:
        names = "، ".join(e.lstrip(".").upper() for e in allowed)
        raise HTTPException(422, detail={"message_fa": f"فرمت فایل مجاز نیست ({names})", "code": "bad_file_type"})
    folder = root() / sub
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{secrets.token_hex(16)}{ext}"
    (folder / name).write_bytes(data)
    return {"file_path": f"{sub}/{name}", "mime": allowed[ext], "size_bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest()}


def resolve(rel: str) -> Path | None:
    if not rel:
        return None
    base = root().resolve()
    p = (base / rel).resolve()
    if not p.is_relative_to(base) or not p.is_file():
        return None
    return p


def remove(rel: str) -> None:
    p = resolve(rel)
    if p:
        try:
            p.unlink()
        except OSError:
            pass


def serve(rel: str, mime: str, download_name: str = "") -> FileResponse:
    p = resolve(rel)
    if not p:
        raise HTTPException(404, detail={"message_fa": "فایل پیدا نشد", "code": "file_missing"})
    headers = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
               "Content-Security-Policy": "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; sandbox"}
    return FileResponse(p, media_type=mime or "application/octet-stream", headers=headers,
                        content_disposition_type="inline", filename=download_name or p.name)
