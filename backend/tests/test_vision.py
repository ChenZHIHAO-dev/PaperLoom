"""私有图片上传与规范化的离线验收；只使用合成像素和tmp数据库。"""

import base64
import hashlib
import io
import json
import random
import struct
import zlib
from urllib.parse import quote

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image, PngImagePlugin

from app.analysis import control_settings as controls
from app.db import connect
from app.vision import images, storage
from test_analysis_management import config, dump, harness


BASE = "/api/v1/vision"
PRIVATE_METADATA = "PRIVATE-ORIGINAL-EXIF-LOCATION-NEVER-PERSIST"


def image_bytes(format="PNG", *, size=(12, 8), color=(220, 30, 80), mode="RGB"):
    output = io.BytesIO()
    with Image.new(mode, size, color) as image:
        image.save(output, format=format)
    return output.getvalue()


def upload(harness, user="alice", *, raw=None, filename="合成图表.png"):
    response = harness.clients[user].post(BASE + "/uploads", content=raw or image_bytes(),
        headers={"Content-Type": "application/octet-stream", "X-Filename": quote(filename, safe="")})
    assert response.status_code == 201, response.text
    return response.json()


def asset_count(harness):
    with connect(harness.settings.database_path) as db:
        return db.execute("SELECT COUNT(*) FROM vision_assets").fetchone()[0]


@pytest.mark.parametrize("format", ["PNG", "JPEG", "WEBP"])
def test_normalize_uses_actual_static_pixels_instead_of_claimed_filename_or_mime(format):
    normalized = images.normalize_image(image_bytes(format), filename="untrusted.svg", content_type="text/html")
    assert normalized["mime"] in {"image/png", "image/jpeg"}
    assert normalized["width"] == 12 and normalized["height"] == 8
    assert normalized["sha256"] == hashlib.sha256(normalized["data"]).hexdigest()
    assert len(normalized["data"]) <= 2 * 1024 * 1024
    with Image.open(io.BytesIO(normalized["data"])) as decoded:
        assert decoded.size == (12, 8) and decoded.mode == "RGB"


def test_normalize_rotates_exif_and_discards_private_metadata():
    output = io.BytesIO()
    with Image.new("RGB", (3, 5), "red") as original:
        exif = Image.Exif()
        exif[274] = 6
        exif[315] = PRIVATE_METADATA
        original.save(output, format="JPEG", exif=exif)
    normalized = images.normalize_image(output.getvalue())
    assert (normalized["width"], normalized["height"]) == (5, 3)
    assert PRIVATE_METADATA.encode() not in normalized["data"]
    with Image.open(io.BytesIO(normalized["data"])) as decoded:
        assert not decoded.getexif() and not decoded.info.get("icc_profile")


def test_transparency_is_composited_on_white_and_large_frame_is_resized_without_cropping():
    transparent = images.normalize_image(image_bytes(size=(2, 2), color=(255, 0, 0, 0), mode="RGBA"))
    with Image.open(io.BytesIO(transparent["data"])) as decoded:
        assert decoded.mode == "RGB" and decoded.getpixel((0, 0)) == (255, 255, 255)
    resized = images.normalize_image(image_bytes(size=(4096, 32)))
    assert (resized["width"], resized["height"]) == (2048, 16)


def test_noisy_image_uses_bounded_jpeg_fallback_instead_of_storing_an_oversized_png():
    output = io.BytesIO()
    random_pixels = random.Random(42).randbytes(900 * 900 * 3)
    with Image.frombytes("RGB", (900, 900), random_pixels) as original:
        original.save(output, format="PNG")
    assert len(output.getvalue()) > 2 * 1024 * 1024
    normalized = images.normalize_image(output.getvalue())
    assert normalized["mime"] == "image/jpeg"
    assert len(normalized["data"]) <= 2 * 1024 * 1024
    assert (normalized["width"], normalized["height"]) == (900, 900)


@pytest.mark.parametrize("format", ["PNG", "WEBP"])
def test_animated_image_is_not_silently_reduced_to_the_first_frame(format):
    output = io.BytesIO()
    with Image.new("RGB", (3, 3), "red") as first, Image.new("RGB", (3, 3), "blue") as second:
        first.save(output, format=format, save_all=True, append_images=[second], duration=100, loop=0)
    with pytest.raises(images.ImageError) as caught:
        images.normalize_image(output.getvalue())
    assert caught.value.code == "image_animated"


@pytest.mark.parametrize("raw", [
    b"", b"not-an-image", b'<svg xmlns="http://www.w3.org/2000/svg"><image href="http://169.254.169.254/"/></svg>',
    b"%PDF-1.7\n", b"https://fixture.invalid/remote.png", b"data:image/png;base64,YWJj",
])
def test_nonpixel_data_urls_svg_pdf_and_broken_inputs_are_rejected(raw):
    with pytest.raises(images.ImageError) as caught:
        images.normalize_image(raw)
    assert caught.value.code in images.ERROR_CODES
    assert "169.254" not in str(caught.value) and "fixture.invalid" not in str(caught.value)


@pytest.mark.parametrize("size", [(8193, 1), (5000, 4000)])
def test_pixel_and_side_limits_reject_headers_before_loading_unbounded_pixels(monkeypatch, size):
    def chunk(kind, value):
        return len(value).to_bytes(4, "big") + kind + value + (zlib.crc32(kind + value) & 0xFFFFFFFF).to_bytes(4, "big")

    raw = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", *size, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(b"\x00\x00\x00\x00")) + chunk(b"IEND", b""))
    monkeypatch.setattr(PngImagePlugin.PngImageFile, "load", lambda *args, **kwargs: pytest.fail("Oversized image must fail before pixel load"))
    with pytest.raises(images.ImageError) as caught:
        images.normalize_image(raw)
    assert caught.value.code == "image_too_large"


def test_raw_image_limit_is_enforced_before_decoding():
    with pytest.raises(images.ImageError) as caught:
        images.normalize_image(b"x" * (8 * 1024 * 1024 + 1))
    assert caught.value.code == "image_too_large"


def test_upload_and_private_preview_need_no_model_configuration_or_quota(harness):
    raw = image_bytes() + PRIVATE_METADATA.encode()
    first = upload(harness, raw=raw, filename="../../folder\\私有图表.png")
    assert first["filename"] == "私有图表.png" and first["kind"] == "upload"
    assert first["mime"] == "image/png" and first["byte_size"] > 0
    assert first["url"] == BASE + "/assets/" + first["id"]
    assert "data" not in first and "owner_id" not in first and "sha256" not in first
    before = dump(harness.settings.database_path)
    response = harness.clients["alice"].get(first["url"])
    assert response.status_code == 200 and response.headers["content-type"].startswith(first["mime"])
    assert response.headers["cache-control"] == "no-store" and response.headers["x-content-type-options"] == "nosniff"
    assert "sandbox" in response.headers["content-security-policy"]
    assert len(response.content) == first["byte_size"] and PRIVATE_METADATA.encode() not in response.content
    assert dump(harness.settings.database_path) == before
    assert config(harness)["budget"]["used"] == 0 and not config(harness)["config"]["has_api_key"]
    assert not harness.calls and not harness.executor.pending


def test_assets_and_unused_deletion_are_owner_only_including_other_admins(harness):
    own = upload(harness)
    with TestClient(harness.app) as guest:
        assert guest.get(own["url"]).status_code == 401
        assert guest.post(BASE + "/uploads", content=image_bytes()).status_code == 401
    for user in ("bob", "other-admin", "fixture-maintainer"):
        assert harness.clients[user].get(own["url"]).status_code == 404
        assert harness.clients[user].delete(BASE + "/uploads/" + own["id"]).status_code == 404
    assert harness.clients["alice"].delete(BASE + "/uploads/" + own["id"]).status_code == 204
    assert harness.clients["alice"].get(own["url"]).status_code == 404 and asset_count(harness) == 0
    assert not harness.calls


@pytest.mark.parametrize("raw,content_type", [
    (b"https://fixture.invalid/image.png", "image/png"),
    (b'<svg xmlns="http://www.w3.org/2000/svg"/>', "image/png"),
    (b"%PDF-1.7\n", "image/jpeg"),
    (b"not actual pixels", "image/webp"),
])
def test_upload_rejects_claimed_types_without_saving_or_fetching_urls(harness, raw, content_type):
    before = dump(harness.settings.database_path)
    response = harness.clients["alice"].post(BASE + "/uploads", content=raw,
        headers={"Content-Type": content_type, "X-Filename": "image.png"})
    assert response.status_code in (413, 415, 422)
    assert isinstance(response.json()["detail"]["code"], str)
    assert dump(harness.settings.database_path) == before and not harness.calls


def test_body_limit_does_not_trust_a_false_content_length(harness):
    before = dump(harness.settings.database_path)
    response = harness.clients["alice"].post(BASE + "/uploads", content=b"x" * (8 * 1024 * 1024 + 1),
        headers={"Content-Length": "1", "X-Filename": "image.png"})
    assert response.status_code == 413 and response.json()["detail"]["code"] == "image_too_large"
    assert dump(harness.settings.database_path) == before and not harness.calls


@pytest.mark.parametrize("bound", ["MAX_UNUSED_IMAGES", "MAX_UNUSED_BYTES", "MAX_USER_BYTES"])
def test_private_storage_limits_are_released_by_unused_deletion(harness, monkeypatch, bound):
    first = upload(harness)
    monkeypatch.setattr(storage, bound, 1 if bound == "MAX_UNUSED_IMAGES" else first["byte_size"])
    before = asset_count(harness)
    rejected = harness.clients["alice"].post(BASE + "/uploads", content=image_bytes())
    assert rejected.status_code == 413 and rejected.json()["detail"]["code"] == "image_storage_limit"
    assert asset_count(harness) == before
    assert harness.clients["alice"].delete(BASE + "/uploads/" + first["id"]).status_code == 204
    assert upload(harness)["id"] != first["id"]
    assert config(harness)["budget"]["used"] == 0


def test_model_parts_are_actual_normalized_bytes_and_corruption_is_not_sent(harness):
    first = upload(harness)
    settings = controls.effective(harness.settings, harness.users["alice"]["id"])
    parts = storage.image_parts(settings, [first])
    pixels = next(item["image_url"]["url"] for item in parts if item["type"] == "image_url")
    assert pixels.startswith("data:" + first["mime"] + ";base64,")
    assert base64.b64decode(pixels.split(",", 1)[1]) == harness.clients["alice"].get(first["url"]).content
    with connect(harness.settings.database_path) as db:
        db.execute("UPDATE vision_assets SET data=? WHERE id=?", (b"corrupted normalized pixels", first["id"]))
    with pytest.raises(HTTPException) as caught:
        storage.image_parts(settings, [first])
    assert caught.value.status_code == 422 and caught.value.detail["code"] == "image_unavailable"
    assert not harness.calls and config(harness)["budget"]["used"] == 0
