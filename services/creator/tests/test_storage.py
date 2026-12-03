import io
import hashlib
import os

os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "test")
import boto3
from moto import mock_aws
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.db import Base
from app.models import MediaObject, Profile, Video
from app import worker
from app.storage import LocalStorage, S3Storage


@mock_aws
def test_s3_copy_readback_digest_and_local_roundtrip(tmp_path, monkeypatch):
    s3 = boto3.client("s3", region_name="us-east-1")
    s3.create_bucket(Bucket="creator-test")
    monkeypatch.setattr(settings, "media_s3_bucket", "creator-test")
    monkeypatch.setattr(settings, "media_local_dir", str(tmp_path))
    sessions = sessionmaker(create_engine("sqlite+pysqlite:///:memory:"))
    Base.metadata.create_all(sessions.kw["bind"])
    monkeypatch.setattr(worker, "SessionLocal", sessions)
    content = b"development-only"
    key = "videos/test/variant.mp4"
    size, digest = LocalStorage(tmp_path).put(key, io.BytesIO(content), "video/mp4")
    with sessions.begin() as db:
        profile = Profile(
            user_id=1,
            display_name="Test",
            slug="test",
            bio="",
            topics=[],
            content_kinds=[],
            links=[],
        )
        db.add(profile)
        db.flush()
        video = Video(
            uuid="test",
            profile_id=profile.id,
            primary_product_id=1,
            tagged=[],
            title="test",
            summary="",
            kind="intro",
        )
        db.add(video)
        db.flush()
        db.add(
            MediaObject(
                owner_profile_id=profile.id,
                video_id=video.id,
                storage_key=key,
                storage_backend="local",
                size_bytes=size,
                sha256=digest,
                role="variant",
                mime="video/mp4",
            )
        )
    worker.migrate("s3")
    store = S3Storage()
    assert list(store.list("videos/")) == [key]
    assert store.stat(key)[0] == len(content)
    with store.open(key) as f:
        assert f.read() == content
    assert "Signature" in store.signed(key)
    LocalStorage(tmp_path).delete(key)
    worker.migrate("local")
    with LocalStorage(tmp_path).open(key) as f:
        assert hashlib.sha256(f.read()).hexdigest() == digest
    with sessions() as db:
        assert db.query(MediaObject).one().storage_backend == "local"
    store.delete(key)
    assert not list(store.list("videos/"))


def test_only_renditions_are_readable_by_the_gateway_uid(tmp_path):
    store = LocalStorage(tmp_path)
    for leaf, mode in [("raw.mov", 0o600), ("720p.mp4", 0o644), ("cover.webp", 0o644)]:
        key = "videos/2026/01/test/" + leaf
        store.put(key, io.BytesIO(b"QA"), "application/octet-stream")
        assert store.path(key).stat().st_mode & 0o777 == mode
    assert all(path.stat().st_mode & 0o001 for path in (tmp_path, store.path(key).parent))
