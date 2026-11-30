"""One private ffmpeg job per transaction; polling workers skip rows claimed by another worker."""

import argparse
import contextlib
import hashlib
import json
import logging
import shutil
import subprocess
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select
from app.config import settings
from app.db import SessionLocal
from app.models import MediaObject, UploadSession, Variant, Video
from app.storage import LocalStorage, storage

log = logging.getLogger("creator-worker")


def fmt(path):
    with path.open("rb") as f:
        head = f.read(32)
    if head[4:8] == b"ftyp":
        return "mov"
    if head.startswith(b"\x1a\x45\xdf\xa3"):
        return "matroska"
    raise ValueError("قالب فایل پشتیبانی نمی‌شود")


def probe(path, container):
    p = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-protocol_whitelist",
            "file,pipe",
            "-f",
            container,
            "-show_streams",
            "-show_format",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        check=True,
        timeout=30,
    )
    info = json.loads(p.stdout)
    stream = next(
        (
            s
            for s in info["streams"]
            if s["codec_type"] == "video"
            and not s.get("disposition", {}).get("attached_pic")
        ),
        None,
    )
    seconds = float(info["format"]["duration"])
    if (
        not stream
        or not 0 < seconds <= settings.creator_video_max_seconds
        or max(stream["width"], stream["height"]) > 8192
    ):
        raise ValueError("مدت یا ابعاد ویدیو معتبر نیست")
    return stream, int(seconds * 1000)


def encode(raw, out, poster):
    container = fmt(raw)
    _, duration = probe(raw, container)
    args = [
        "ffmpeg",
        "-v",
        "error",
        "-nostdin",
        "-y",
        "-protocol_whitelist",
        "file,pipe",
        "-threads",
        "1",
        "-f",
        container,
        "-i",
        str(raw),
    ]
    subprocess.run(
        args
        + [
            "-map",
            "0:v:0",
            "-map",
            "0:a:0?",
            "-map_metadata",
            "-1",
            "-map_chapters",
            "-1",
            "-vf",
            "scale=w='min(1280,iw)':h='min(720,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2",
            "-c:v",
            "libx264",
            "-threads",
            "1",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-movflags",
            "+faststart",
            str(out),
        ],
        check=True,
        timeout=max(60, duration // 1000 * 6),
        capture_output=True,
    )
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-y",
            "-i",
            str(out),
            "-frames:v",
            "1",
            "-map_metadata",
            "-1",
            "-c:v",
            "libwebp",
            "-threads",
            "1",
            str(poster),
        ],
        check=True,
        timeout=45,
        capture_output=True,
    )
    stream, _ = probe(out, "mov")
    return duration, stream["width"], stream["height"], container


def process_one():
    with SessionLocal.begin() as db:
        v = db.scalar(
            select(Video)
            .where(Video.status == "processing", Video.deleted_at.is_(None))
            .order_by(Video.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if not v:
            return False
        session = db.get(UploadSession, v.id)
        chunks = LocalStorage(settings.media_local_dir)
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            raw = folder / "raw"
            output = folder / "720p.mp4"
            cover = folder / "cover.webp"
            with raw.open("wb") as target:
                for key in session.chunks:
                    with chunks.open(key) as src:
                        shutil.copyfileobj(src, target)
            try:
                duration, w, h, container = encode(raw, output, cover)
            except (ValueError, KeyError, subprocess.SubprocessError):
                v.status = "rejected"
                v.reason = "فایل ویدیو قابل پردازش نیست"
            else:
                store = storage()
                for path, role, label, mime in [
                    (
                        raw,
                        "raw",
                        "raw.mov" if container == "mov" else "raw.webm",
                        "video/quicktime" if container == "mov" else "video/webm",
                    ),
                    (output, "variant", "720p.mp4", "video/mp4"),
                    (cover, "cover", "cover.webp", "image/webp"),
                ]:
                    key = f"videos/{v.created_at:%Y/%m}/{v.uuid}/{label}"
                    with path.open("rb") as src:
                        size, digest = store.put(key, src, mime)
                    m = MediaObject(
                        video_id=v.id,
                        owner_profile_id=v.profile_id,
                        storage_backend=settings.media_storage,
                        storage_key=key,
                        size_bytes=size,
                        sha256=digest,
                        role=role,
                        mime=mime,
                    )
                    db.add(m)
                    db.flush()
                    if role != "raw":
                        db.add(
                            Variant(
                                video_id=v.id,
                                label="720p" if role == "variant" else "poster",
                                media_id=m.id,
                                width=w,
                                height=h,
                            )
                        )
                v.duration_ms, v.width, v.height = duration, w, h
                v.status = "draft"
                v.reason = ""
        keys = list(session.chunks)
        db.delete(session)
    for key in keys:
        chunks.delete(key)
    return True


def media_gc(dry=False):
    now = datetime.now(timezone.utc)
    media_dir = Path(settings.media_local_dir)
    media_dir.mkdir(parents=True, exist_ok=True)
    capacity = shutil.disk_usage(media_dir)
    if capacity.used >= capacity.total * 0.8:
        log.warning("Creator media volume at %.1f%% capacity", 100 * capacity.used / capacity.total)
    counts = {"expired_media": 0, "expired_uploads": 0, "orphans": 0, "missing": 0}
    with SessionLocal.begin() as db:
        for obj in db.scalars(
            select(MediaObject)
            .where(MediaObject.purge_after <= now)
            .with_for_update(skip_locked=True)
        ):
            counts["expired_media"] += 1
            if not dry:
                storage(obj.storage_backend).delete(obj.storage_key)
                db.delete(obj)
        local = LocalStorage(settings.media_local_dir)
        for sess in db.scalars(
            select(UploadSession)
            .join(Video)
            .where(
                UploadSession.updated_at < now - timedelta(hours=24),
                Video.status != "processing",
            )
            .with_for_update()
        ):
            counts["expired_uploads"] += 1
            if not dry:
                for key in sess.chunks:
                    local.delete(key)
                db.get(Video, sess.video_id).status = "draft"
                db.delete(sess)
        db.flush()
        live_chunks = {
            k for sess in db.scalars(select(UploadSession)) for k in sess.chunks
        }
        objects = list(db.scalars(select(MediaObject)))
        for backend in {
            settings.media_storage,
            "local",
            *(o.storage_backend for o in objects),
        }:
            store = storage(backend)
            live = {o.storage_key for o in objects if o.storage_backend == backend}
            known = live | live_chunks if backend == "local" else live
            seen = set()
            for prefix in ["videos", "chunks"] if backend == "local" else ["videos"]:
                for key in store.list(prefix):
                    seen.add(key)
                    if (
                        key not in known
                        and store.stat(key)[1] < now.timestamp() - 86400
                    ):
                        counts["orphans"] += 1
                        if not dry:
                            store.delete(key)
            counts["missing"] += len(live - seen)
    log.info("media_gc dry_run=%s %s", dry, counts)
    return counts


def migrate(target):
    with SessionLocal.begin() as db:
        for m in db.scalars(
            select(MediaObject)
            .where(MediaObject.storage_backend != target)
            .with_for_update()
        ):
            dest = storage(target)
            with storage(m.storage_backend).open(m.storage_key) as src:
                dest.put(m.storage_key, src, m.mime)
            with dest.open(m.storage_key) as verify:
                digest = hashlib.file_digest(verify, "sha256").hexdigest()
            if digest != m.sha256:
                raise ValueError("hash verification failed")
            m.storage_backend = target


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=["serve", "once", "media-gc", "media-migrate"])
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--target", choices=["local", "s3"])
    args = p.parse_args()
    if args.command == "once":
        process_one()
    elif args.command == "media-gc":
        print(json.dumps(media_gc(args.dry_run)))
    elif args.command == "media-migrate":
        if not args.target:
            p.error("--target is required")
        migrate(args.target)
    else:
        last_gc = 0
        while True:
            if time.monotonic() - last_gc >= 86400 or last_gc == 0:
                media_gc()
                from app.main import catalog

                try:
                    log.info(
                        "placement_reconcile %s",
                        catalog("POST", "/internal/placements/reconcile"),
                    )
                except Exception:
                    log.exception("placement reconciliation will retry")
                last_gc = time.monotonic()
            if not process_one():
                time.sleep(2)
