"""Web image variants: quality, no upscaling, 1000px cap, trim near-white margins."""
from io import BytesIO
from pathlib import Path

from PIL import Image

from app.media import WEB_MAX_PX, WEB_QUALITY, _optimize_image_bytes, reencode_webp_from_original


def _png(w, h, color=(255, 255, 255), box=None, box_color=(20, 20, 20)) -> bytes:
    im = Image.new("RGB", (w, h), color)
    if box:
        x0, y0, x1, y1 = box
        for y in range(y0, y1):
            for x in range(x0, x1):
                im.putpixel((x, y), box_color)
    buf = BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


def _open_webp(data: bytes) -> Image.Image:
    im = Image.open(BytesIO(data))
    assert im.format == "WEBP"
    return im


def test_defaults_are_q90_and_1000px():
    assert WEB_MAX_PX == 1000
    assert WEB_QUALITY == 90


def test_downscales_to_1000_without_upscaling():
    large = _optimize_image_bytes(_png(2000, 1200, color=(240, 240, 240)))
    assert large
    im = _open_webp(large)
    assert max(im.size) == 1000
    assert im.size[0] / im.size[1] == 2000 / 1200 or abs(im.size[0] / im.size[1] - 2000 / 1200) < 0.02

    small = _optimize_image_bytes(_png(400, 300, color=(240, 10, 10)))  # not near-white, no trim
    assert small
    im = _open_webp(small)
    assert im.size == (400, 300)


def test_trims_near_white_margins_but_keeps_padding():
    # 800x800 white canvas, 400x400 dark subject in the center (25% of area)
    data = _png(800, 800, color=(255, 255, 255), box=(200, 200, 600, 600), box_color=(10, 10, 10))
    out = _optimize_image_bytes(data)
    assert out
    im = _open_webp(out)
    # subject 400 + ~5% pad each side, but well under the original 800
    assert im.size[0] < 600 and im.size[1] < 600
    assert im.size[0] >= 400 and im.size[1] >= 400

    # tiny subject stays untrimmed (below min_keep)
    tiny = _png(800, 800, color=(255, 255, 255), box=(380, 380, 420, 420), box_color=(10, 10, 10))
    out = _optimize_image_bytes(tiny)
    im = _open_webp(out)
    assert im.size == (800, 800)


def test_does_not_trim_when_corners_are_not_white():
    data = _png(400, 400, color=(30, 30, 80))
    out = _optimize_image_bytes(data)
    assert out
    im = _open_webp(out)
    assert im.size == (400, 400)


def test_reencode_writes_webp(tmp_path: Path):
    src = _png(1200, 800, color=(250, 250, 250), box=(200, 100, 1000, 700), box_color=(80, 80, 80))
    dest = tmp_path / "out.webp"
    assert reencode_webp_from_original(src, dest)
    assert dest.is_file()
    im = Image.open(dest)
    assert im.format == "WEBP"
    assert max(im.size) <= 1000
