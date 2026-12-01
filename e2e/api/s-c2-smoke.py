"""Resumable upload and real ffmpeg publication against isolated development services."""

import argparse
import hashlib
import importlib.util
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

import phase2c_journey as api
from phase2c_stack import development_stack, ROOT, python

spec = importlib.util.spec_from_file_location(
    "creator_article_smoke", Path(__file__).with_name("s-c1-smoke.py")
)
c1 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(c1)


def run(stack, fail):
    creator, admin, product, _ = c1.creator_fixture(stack)

    def worker(command, *extra):
        return subprocess.check_output(
            [python("creator"), "-m", "app.worker", command, *extra],
            cwd=ROOT / "services/creator",
            env=stack[3]["creator"],
            text=True,
        )

    api.call("creator", "/videos", headers=api.bearer(789, "customer"), status=403)
    metadata = {
        "title": "ویدیوی آزمون",
        "summary": "ویدیوی توسعه",
        "kind": "review",
        "primary_product_id": product,
        "tagged": [],
    }
    v = api.call("creator", "/videos", "POST", metadata, creator)

    def upload(vid, raw):
        path = f"/videos/{vid}/upload"
        offset = 0
        for part in (raw[: len(raw) // 2], raw[len(raw) // 2 :]):
            head = {**creator, "X-Chunk-SHA256": hashlib.sha256(part).hexdigest()}
            reply = api.call(
                "creator",
                f"{path}?total={len(raw)}&offset={offset}",
                "POST",
                (part, "application/octet-stream"),
                head,
            )
            offset += len(part)
            assert reply["offset"] == offset
            assert api.call("creator", path, headers=creator)["offset"] == offset
            if fail:
                raise RuntimeError("injected partial upload")
        worker("once")
        api.call("creator", f"/videos/{vid}/submit", "POST", headers=creator)

    with tempfile.TemporaryDirectory() as work:
        clip = Path(work) / "sample.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=128x96:rate=12",
                "-t",
                "1",
                "-c:v",
                "libx264",
                "-threads",
                "1",
                str(clip),
            ],
            check=True,
        )
        raw = clip.read_bytes()
        upload(v["id"], raw)
        pid = v["id"]
        api.call("catalog", f"/videos/{pid}", status=404)
        api.call("creator", f"/published/{pid}/{pid}/720p", status=404)
        api.call("creator", f"/published/{pid}/{pid}/raw", status=422)
        from urllib.request import Request

        with urlopen(
            Request(
                api.origins["creator"] + f"/admin/videos/{pid}/preview", headers=admin
            )
        ) as preview:
            assert b"ftyp" in preview.read(32)
        api.call("creator", f"/admin/videos/{pid}/approve", "POST", {}, admin)
        assert api.call("catalog", f"/products/{product}/videos")[0]["id"] == pid
        assert api.call("catalog", "/creators/qa-author")["videos"][0]["id"] == pid
        for _ in range(2):
            api.call("catalog", f"/videos/{pid}/view", "POST")
        assert api.call("catalog", f"/videos/{pid}")["views"] == 1
        for _ in range(28):
            api.call("catalog", f"/videos/{pid}/view", "POST")
        api.call("catalog", f"/videos/{pid}/view", "POST", status=429)
        assert api.call("catalog", f"/videos/{pid}")["views"] == 1
        owned = api.call("creator", "/videos", headers=creator)
        assert next(row for row in owned if row["id"] == pid)["view_count"] == 1
        with urlopen(
            Request(api.origins["creator"] + f"/videos/{pid}/cover", headers=creator)
        ) as poster:
            assert (
                poster.headers.get_content_type() == "image/webp"
                and poster.read(4) == b"RIFF"
            )
        assert pid in api.call("catalog", "/creator-sitemap")["videos"]
        article = api.call(
            "creator",
            "/articles",
            "POST",
            {
                "title": "ویدیو",
                "excerpt": "",
                "blocks_json": [{"type": "video", "video_id": pid}],
            },
            creator,
        )
        api.call(
            "creator", f"/articles/{article['id']}/submit", "POST", headers=creator
        )
        api.call(
            "creator",
            f"/admin/moderation/article/{article['id']}/approve",
            "POST",
            {},
            admin,
        )
        assert {
            p["target_type"]
            for p in api.call("creator", f"/videos/{pid}/placements", headers=creator)
        } == {"creator_profile", "product", "article"}
        with urlopen(
            Request(
                api.origins["creator"] + f"/published/{pid}/{pid}/720p",
                headers={"Range": "bytes=0-31"},
            )
        ) as public:
            assert public.status == 206 and b"ftyp" in public.read()
        rev = api.call(
            "creator",
            f"/videos/{pid}",
            "PUT",
            {**metadata, "title": "نسخهٔ دوم"},
            creator,
        )["id"]
        upload(rev, raw)
        assert api.call("catalog", f"/videos/{pid}")["title"] == metadata["title"]
        api.call(
            "creator",
            f"/admin/videos/{rev}/approve",
            "POST",
            {"title": "عنوان بازبینی‌شده", "summary": "خلاصهٔ نهایی"},
            admin,
        )
        approved = api.call("catalog", f"/videos/{pid}")
        assert (
            approved["title"] == "عنوان بازبینی‌شده"
            and approved["summary"] == "خلاصهٔ نهایی"
        )
        api.call(
            "creator",
            f"/admin/videos/{rev}/unpublish",
            "POST",
            {"reason": "بازبینی"},
            admin,
        )
        api.call("creator", f"/videos/{rev}/submit", "POST", headers=creator)
        api.call("creator", f"/admin/videos/{rev}/approve", "POST", {}, admin)
        assert api.call("catalog", f"/videos/{pid}")["revision_id"] == rev
        api.call("creator", f"/published/{pid}/{pid}/720p", status=404)
        api.call(
            "catalog",
            f"/admin/products/{product}",
            "DELETE",
            headers=admin,
            status=(200, 204),
        )
        assert not api.call("catalog", f"/videos/{pid}")["placements"][0].get("deleted")
        api.call(
            "catalog",
            "/internal/placements/reconcile",
            "POST",
            headers={"X-Internal-Token": stack[1]["INTERNAL_API_TOKEN"]},
        )
        assert any(
            n["action"] == "product_removed"
            for n in api.call("creator", "/me/notifications", headers=creator)
        )
        assert any(
            p.get("deleted")
            for p in api.call("creator", f"/videos/{rev}/placements", headers=creator)
        )
        api.call("creator", f"/videos/{rev}", "DELETE", headers=creator)
        api.call("catalog", f"/videos/{pid}", status=404)
        api.call("creator", f"/videos/{rev}/restore", "POST", headers=creator)
        orphan = Path(stack[1]["MEDIA_LOCAL_DIR"]) / "videos/qa-orphan"
        orphan.write_bytes(b"fixture")
        os.utime(orphan, (time.time() - 90000,) * 2)
        assert (
            json.loads(worker("media-gc", "--dry-run"))["orphans"] >= 1
            and orphan.exists()
        )
        assert json.loads(worker("media-gc"))["orphans"] >= 1 and not orphan.exists()
        pending = api.call(
            "creator",
            "/videos",
            "POST",
            metadata
            | {
                "primary_product_id": api.call(
                    "catalog",
                    "/admin/products",
                    "POST",
                    {
                        "sku": "GC-QA",
                        "name_fa": "نمونه پاک‌سازی",
                        "stock": 1,
                        "price_toman": 1000,
                    },
                    admin,
                )["id"]
            },
            creator,
        )
        piece = raw[:64]
        api.call(
            "creator",
            f"/videos/{pending['id']}/upload?offset=0&total={len(raw)}",
            "POST",
            (piece, "application/octet-stream"),
            creator | {"X-Chunk-SHA256": hashlib.sha256(piece).hexdigest()},
        )
        subprocess.run(
            stack[2]
            + [
                "psql",
                "-U",
                "postgres",
                "-d",
                "creator",
                "-c",
                "UPDATE upload_sessions SET updated_at=now()-interval '2 days'",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        assert json.loads(worker("media-gc", "--dry-run"))["expired_uploads"] == 1
        assert json.loads(worker("media-gc"))["expired_uploads"] == 1
        assert (
            api.call("creator", f"/videos/{pending['id']}/upload", headers=creator)[
                "offset"
            ]
            == 0
        )


if __name__ == "__main__":
    opts = argparse.ArgumentParser()
    opts.add_argument("--exercise-failure", action="store_true")
    args = opts.parse_args()
    try:
        with development_stack(creators=True) as stack:
            container = stack[2][-1]
            directory = Path(stack[1]["MEDIA_LOCAL_DIR"]).parent
            run(stack, args.exercise_failure)
    except RuntimeError as err:
        if not args.exercise_failure or str(err) != "injected partial upload":
            raise
    assert not directory.exists()
    assert not subprocess.check_output(
        ["docker", "ps", "-aq", "--filter", f"name=^{container}$"], text=True
    ).strip()
    print(
        "PASS video smoke"
        if not args.exercise_failure
        else "PASS interrupted upload cleanup"
    )
