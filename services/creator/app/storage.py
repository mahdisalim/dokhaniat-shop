"""Backend-neutral object keys. Incoming fragments and unpublished originals are always private."""

import contextlib
import hashlib
import os
import shutil
import tempfile
from pathlib import Path
from typing import Protocol

from app.config import settings


class MediaStorage(Protocol):
    def put(self, key, stream, mime): ...
    def open(self, key): ...
    def stat(self, key): ...
    def delete(self, key): ...
    def list(self, prefix): ...


def copy_digest(source, dest):
    hash_ = hashlib.sha256()
    size = 0
    while block := source.read(1024 * 1024):
        dest.write(block)
        hash_.update(block)
        size += len(block)
    return size, hash_.hexdigest()


class LocalStorage:
    def __init__(self, root):
        self.root = Path(root).resolve()

    def path(self, key):
        p = (self.root / key).resolve()
        if not p.is_relative_to(self.root) or p == self.root:
            raise ValueError("invalid media key")
        return p

    def put(self, key, stream, mime):
        p = self.path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=p.parent, delete=False) as file:
            try:
                result = copy_digest(stream, file)
                file.flush()
                os.fsync(file.fileno())
                # The read-only nginx volume may use a different uid from the creator worker.
                # Only reviewed delivery endpoints can issue an internal redirect to these renditions.
                if p.name in {"720p.mp4", "cover.webp"}:
                    for directory in p.parents:
                        mode = directory.stat().st_mode & 0o7777
                        if mode & 0o011 != 0o011:
                            directory.chmod(mode | 0o011)
                        if directory == self.root:
                            break
                    os.fchmod(file.fileno(), 0o644)
                os.replace(file.name, p)
            finally:
                Path(file.name).unlink(missing_ok=True)
        return result

    def open(self, key):
        return self.path(key).open("rb")

    def stat(self, key):
        s = self.path(key).stat()
        return s.st_size, s.st_mtime

    def delete(self, key):
        self.path(key).unlink(missing_ok=True)

    def list(self, prefix):
        return (
            str(p.relative_to(self.root))
            for p in self.path(prefix).rglob("*")
            if p.is_file()
        )


class S3Storage:
    def __init__(self):
        import boto3
        from botocore.config import Config

        self.client = boto3.client(
            "s3",
            endpoint_url=settings.media_s3_endpoint or None,
            region_name=settings.media_s3_region,
            config=Config(s3={"addressing_style": "path"}),
        )
        self.bucket = settings.media_s3_bucket

    def put(self, key, stream, mime):
        with tempfile.TemporaryFile() as staging:
            result = copy_digest(stream, staging)
            staging.seek(0)
            self.client.upload_fileobj(
                staging, self.bucket, key, ExtraArgs={"ContentType": mime}
            )
        return result

    def open(self, key):
        return contextlib.closing(
            self.client.get_object(Bucket=self.bucket, Key=key)["Body"]
        )

    def stat(self, key):
        r = self.client.head_object(Bucket=self.bucket, Key=key)
        return r["ContentLength"], r["LastModified"].timestamp()

    def delete(self, key):
        self.client.delete_object(Bucket=self.bucket, Key=key)

    def list(self, prefix):
        pages = self.client.get_paginator("list_objects_v2").paginate(
            Bucket=self.bucket, Prefix=prefix
        )
        return (item["Key"] for page in pages for item in page.get("Contents", []))

    def signed(self, key):
        return self.client.generate_presigned_url(
            "get_object", Params={"Bucket": self.bucket, "Key": key}, ExpiresIn=60
        )


def storage(backend=None):
    kind = backend or settings.media_storage
    if kind == "s3":
        return S3Storage()
    if kind == "local":
        return LocalStorage(settings.media_local_dir)
    raise ValueError("unsupported MEDIA_STORAGE")
