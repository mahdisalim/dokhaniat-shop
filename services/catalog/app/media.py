"""Shared image upload validation and storage under media_root."""
from __future__ import annotations

from pathlib import Path

from fastapi import HTTPException, UploadFile

from app.config import settings

IMG_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".avif"}
MAX_IMG_BYTES = 8 * 1024 * 1024
IMG_ACCEPT = "image/png,image/jpeg,image/webp,image/gif,image/avif"


MAX_ZIP_BYTES = 60 * 1024 * 1024
MAX_ZIP_FILES = 300
MAX_ZIP_TOTAL = 250 * 1024 * 1024


def sniff_image(data: bytes) -> str | None:
    """Return the real image extension from magic bytes, or None (#11)."""
    h = data[:32]
    if h.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if h.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if h[:6] in (b"GIF87a", b"GIF89a"):
        return ".gif"
    if h[:4] == b"RIFF" and h[8:12] == b"WEBP":
        return ".webp"
    if h[4:8] == b"ftyp" and h[8:12] in (b"avif", b"avis"):
        return ".avif"
    return None


def ext_matches(ext: str, sniffed: str) -> bool:
    ext = ext.lower()
    return ext == sniffed or (ext == ".jpeg" and sniffed == ".jpg")


def media_path(name: str) -> Path:
    root = Path(settings.media_root)
    root.mkdir(parents=True, exist_ok=True)
    return root / name


def unlink_media(url_path: str | None) -> None:
    if not url_path or not url_path.startswith("/media/"):
        return
    name = Path(url_path).name
    if not name or name in {".", ".."}:
        return
    try:
        dest = Path(settings.media_root) / name
        if dest.is_file() and dest.resolve().is_relative_to(Path(settings.media_root).resolve()):
            dest.unlink(missing_ok=True)
    except OSError:
        pass


async def save_upload(file: UploadFile, stem: str) -> str:
    ext = (Path(file.filename or "").suffix or "").lower()
    if ext not in IMG_EXT:
        raise HTTPException(422, "فرمت تصویر مجاز نیست. فرمت‌های مجاز: PNG، JPG، WEBP، GIF، AVIF")
    data = await file.read()
    if len(data) > MAX_IMG_BYTES:
        raise HTTPException(413, "حجم تصویر بیش از ۸ مگابایت است")
    if not data:
        raise HTTPException(422, "فایل تصویر خالی است")
    sniffed = sniff_image(data)
    if not sniffed or not ext_matches(ext, sniffed):
        raise HTTPException(422, "محتوای فایل با یک تصویر معتبر مطابقت ندارد")
    safe_stem = Path(stem).name
    dest = media_path(f"{safe_stem}{ext}")
    dest.write_bytes(data)
    return f"/media/{dest.name}"


# Web variants: high quality, never upscale, long side at most 1000px.
WEB_MAX_PX = 1000
WEB_QUALITY = 90


def _trim_near_white_margins(im, *, max_diff: int = 18, min_keep: float = 0.18, pad: float = 0.05):
    """Crop large near-white (or transparent) margins, keeping a small pad.

    Only runs when the four corners agree on a near-white background. If the
    remaining subject would be too small, the original image is returned.
    """
    src = im
    rgba = im.convert("RGBA") if im.mode != "RGBA" else im
    w, h = rgba.size
    if w < 8 or h < 8:
        return src
    px = rgba.load()
    corners = [px[0, 0], px[w - 1, 0], px[0, h - 1], px[w - 1, h - 1]]

    def near_white(c) -> bool:
        r, g, b, a = c
        return a < 16 or min(r, g, b) >= 255 - max_diff

    if not all(near_white(c) for c in corners):
        return src

    def is_bg(c) -> bool:
        r, g, b, a = c
        if a < 16:
            return True
        return min(r, g, b) >= 255 - max_diff

    top = 0
    while top < h and all(is_bg(px[x, top]) for x in range(w)):
        top += 1
    bottom = h - 1
    while bottom > top and all(is_bg(px[x, bottom]) for x in range(w)):
        bottom -= 1
    left = 0
    while left < w and all(is_bg(px[left, y]) for y in range(top, bottom + 1)):
        left += 1
    right = w - 1
    while right > left and all(is_bg(px[right, y]) for y in range(top, bottom + 1)):
        right -= 1
    bw, bh = right - left + 1, bottom - top + 1
    if bw <= 0 or bh <= 0:
        return src
    if (bw * bh) / (w * h) < min_keep:
        return src
    pad_x = max(2, int(bw * pad))
    pad_y = max(2, int(bh * pad))
    box = (
        max(0, left - pad_x),
        max(0, top - pad_y),
        min(w, right + 1 + pad_x),
        min(h, bottom + 1 + pad_y),
    )
    cropped = src.crop(box)
    return cropped


def _optimize_image_bytes(data: bytes, *, max_px: int = WEB_MAX_PX, quality: int = WEB_QUALITY, trim: bool = True) -> bytes | None:
    """Return WEBP bytes, or None if Pillow is unavailable / image cannot be transcoded.

    Never upscales. Long side is capped at max_px (default 1000). Quality default is 90.
    """
    try:
        from io import BytesIO
        from PIL import Image
    except Exception:
        return None
    try:
        im = Image.open(BytesIO(data))
        im = im.convert("RGBA") if im.mode in ("P", "RGBA", "LA") else im.convert("RGB")
        if trim:
            im = _trim_near_white_margins(im)
        w, h = im.size
        if max_px and max(w, h) > max_px:
            im.thumbnail((max_px, max_px), Image.Resampling.LANCZOS)
        # flatten alpha onto white for smaller webp
        if im.mode == "RGBA":
            bg = Image.new("RGB", im.size, (255, 255, 255))
            bg.paste(im, mask=im.split()[-1])
            im = bg
        buf = BytesIO()
        im.save(buf, format="WEBP", quality=quality, method=6)
        out = buf.getvalue()
        return out if out else None
    except Exception:
        return None


def reencode_webp_from_original(original_bytes: bytes, dest: Path) -> bool:
    """Overwrite dest with a fresh webp variant. Returns True if written."""
    optimized = _optimize_image_bytes(original_bytes)
    if not optimized:
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(optimized)
    return True


async def save_optimized_upload(file: UploadFile, stem: str) -> tuple[str, str]:
    """Save the original bytes and a web-optimized WEBP. Returns (optimized_path, original_path)."""
    ext = (Path(file.filename or "").suffix or "").lower()
    if ext not in IMG_EXT:
        raise HTTPException(422, "فرمت تصویر مجاز نیست. فرمت‌های مجاز: PNG، JPG، WEBP، GIF، AVIF")
    data = await file.read()
    if len(data) > MAX_IMG_BYTES:
        raise HTTPException(413, "حجم تصویر بیش از ۸ مگابایت است")
    if not data:
        raise HTTPException(422, "فایل تصویر خالی است")
    sniffed = sniff_image(data)
    if not sniffed or not ext_matches(ext, sniffed):
        raise HTTPException(422, "محتوای فایل با یک تصویر معتبر مطابقت ندارد")
    return store_original_and_optimized(data, stem, sniffed)


def store_original_and_optimized(data: bytes, stem: str, sniffed_ext: str) -> tuple[str, str]:
    """Write original + optimized files from already-validated image bytes."""
    safe_stem = Path(stem).name
    orig = media_path(f"{safe_stem}-original{sniffed_ext}")
    orig.write_bytes(data)
    original_url = f"/media/{orig.name}"
    optimized = _optimize_image_bytes(data)
    if optimized:
        dest = media_path(f"{safe_stem}.webp")
        dest.write_bytes(optimized)
        return f"/media/{dest.name}", original_url
    # fallback: serve the original
    return original_url, original_url


def unlink_media_pair(url_path: str | None, original_path: str | None = None) -> None:
    unlink_media(url_path)
    if original_path and original_path != url_path:
        unlink_media(original_path)


BLOG_WIDTHS = (480, 960, 1600)


async def save_blog_image(file: UploadFile, stem: str) -> dict:
    """Blog images: WEBP variants for srcset (480/960/1600w, never upscaled). No margin trimming."""
    ext = (Path(file.filename or "").suffix or "").lower()
    if ext not in IMG_EXT:
        raise HTTPException(422, "فرمت تصویر مجاز نیست. فرمت‌های مجاز: PNG، JPG، WEBP، GIF، AVIF")
    data = await file.read()
    if not data:
        raise HTTPException(422, "فایل تصویر خالی است")
    if len(data) > MAX_IMG_BYTES:
        raise HTTPException(413, "حجم تصویر بیش از ۸ مگابایت است")
    sniffed = sniff_image(data)
    if not sniffed or not ext_matches(ext, sniffed):
        raise HTTPException(422, "محتوای فایل با یک تصویر معتبر مطابقت ندارد")
    safe = Path(stem).name
    try:
        from io import BytesIO
        from PIL import Image
        width = Image.open(BytesIO(data)).size[0]
    except Exception:
        width = 0
    parts, src = [], ""
    for w in BLOG_WIDTHS:
        if width and w > width and w != BLOG_WIDTHS[0]:
            break
        out = _optimize_image_bytes(data, max_px=w, trim=False)
        if not out:
            break
        dest = media_path(f"{safe}-{w}.webp")
        dest.write_bytes(out)
        real = min(w, width) if width else w
        parts.append(f"/media/{dest.name} {real}w")
        src = f"/media/{dest.name}"
    if not src:
        orig = media_path(f"{safe}{sniffed}")
        orig.write_bytes(data)
        return {"src": f"/media/{orig.name}", "srcset": "", "width": width}
    return {"src": src, "srcset": ", ".join(parts), "width": width}
