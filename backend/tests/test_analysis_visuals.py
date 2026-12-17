"""真实合成PDF矢量页、图表范围与缓存验收；不下载论文或调用模型。"""

import base64
import hashlib
import io
import json
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace

import pytest
from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.analysis import materials, provider, service, visuals
from app.chat import service as chat_service
from app.db import connect
from app.vision import images, storage
from test_analysis_management import (
    BODY_MARKER, PAPER_ID, config, detail, drive, dump, full_material, generated_content,
    harness, save, setup_user, submit, usage,
)
from test_vision import image_bytes


TITLE = "Synthetic Vector Chart Evidence"


def synthetic_pdf(pages=1, *, title=TITLE, paper_id=PAPER_ID, body=True, captions=True, vectors=True, extra_text=""):
    """只有文字与路径绘图，没有内嵌位图；可验证不是提取现成缩略图。"""
    writer = PdfWriter()
    font = writer._add_object(DictionaryObject({NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"), NameObject("/BaseFont"): NameObject("/Helvetica")}))

    def literal(text):
        return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    for number in range(1, pages + 1):
        page = writer.add_blank_page(width=612, height=792)
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
        commands = []
        lines = []
        if body:
            lines = [title, "arXiv " + paper_id + "v1", "1 Introduction"]
            lines += ["The complete synthetic source explains a reproducible research mechanism and its assumptions."] * 20
            lines += ["2 Method"] + ["The algorithm processes the full input and reports a controlled evaluation with explicit limits."] * 20
            lines += ["3 Evaluation"] + ["The comparison uses fixed synthetic workloads and the source keeps all reported conditions."] * 20
        if captions:
            lines.append(f"Figure {number}: a synthetic vector result")
        if extra_text:
            lines.append(extra_text)
        if lines:
            commands.append("BT /F1 6 Tf 24 768 Td")
            for index, line in enumerate(lines):
                if index:
                    commands.append("0 -9 Td")
                commands.append("(" + literal(line) + ") Tj")
            commands.append("ET")
        if vectors:
            commands.append("q 0 0 0.9 RG 1 w")
            commands.extend(f"{40 + index * 30} 45 20 {20 + index * 8} re S" for index in range(7))
            commands.append("Q")
        stream = DecodedStreamObject()
        stream.set_data("\n".join(commands).encode("ascii"))
        page[NameObject("/Contents")] = writer._add_object(stream)
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def paper(harness):
    with connect(harness.settings.database_path) as db:
        return {**json.loads(db.execute("SELECT data FROM papers WHERE id=?", (PAPER_ID,)).fetchone()[0]), "id": PAPER_ID}


def test_vector_paths_without_embedded_bitmaps_are_rendered_into_real_page_pixels():
    raw = synthetic_pdf(body=False, captions=False)
    assert len(PdfReader(io.BytesIO(raw)).pages[0].images) == 0
    rendered = images.render_pdf(raw)
    assert rendered["status"] == "ready" and rendered["candidate_pages"] == rendered["selected_pages"] == [1]
    assert len(rendered["images"]) == 1 and rendered["failed_pages"] == rendered["omitted_pages"] == []
    image = rendered["images"][0]
    assert image["page"] == 1 and max(image["width"], image["height"]) <= 2048
    with Image.open(io.BytesIO(image["data"])) as decoded:
        assert any(low < high for low, high in decoded.convert("RGB").getextrema())


def test_nine_candidate_pages_report_eight_selected_and_one_omitted_without_complete_claim():
    rendered = images.render_pdf(synthetic_pdf(pages=9))
    assert rendered["status"] == "partial" and rendered["reason"] == "page_limit"
    assert rendered["total_pages"] == 9 and rendered["candidate_pages"] == list(range(1, 10))
    assert rendered["selected_pages"] == list(range(1, 9)) and rendered["omitted_pages"] == [9]
    assert rendered["failed_pages"] == [] and len(rendered["images"]) == 8
    assert sum(len(item["data"]) for item in rendered["images"]) <= 16 * 1024 * 1024
    assert all("Figure" in item["label"] for item in rendered["images"])


def test_rendering_does_not_invent_images_on_a_text_only_page():
    rendered = images.render_pdf(synthetic_pdf(captions=False, vectors=False))
    assert rendered["images"] == rendered["candidate_pages"] == rendered["selected_pages"] == []
    assert rendered["reason"] == "no_figure_candidates" and rendered["total_pages"] == 1


def test_pdf_page_limit_and_nonbyte_inputs_fail_with_static_reasons():
    with pytest.raises(images.ImageError) as caught:
        images.render_pdf(synthetic_pdf(pages=2), max_pages=1)
    assert caught.value.code == "too_many_pages"
    for value in ("https://arxiv.org/pdf/fixture", b"https://arxiv.org/pdf/fixture", None):
        with pytest.raises(images.ImageError) as invalid:
            images.render_pdf(value)
        assert invalid.value.code == "pdf_unreadable"


def test_disabled_visuals_do_not_probe_fetch_or_mutate_complete_material(monkeypatch):
    material = full_material()
    original = deepcopy(material)
    monkeypatch.setattr(images, "renderer_available", lambda: pytest.fail("Disabled figures must not probe a renderer"))
    manifest = visuals.prepare(SimpleNamespace(analysis_read_paper_figures=False), {"id": PAPER_ID}, material,
        fetch_transport=lambda *args: pytest.fail("Disabled figures must not fetch a PDF"))
    assert manifest["status"] == "disabled" and manifest["images"] == []
    assert material == original


@pytest.mark.parametrize("url", [
    "http://169.254.169.254/paper.pdf", "file:///private/paper.pdf",
    "https://fixture.invalid/paper.pdf", "https://user:private@arxiv.org/pdf/2611.81000",
])
def test_visuals_only_accept_registered_safe_pdf_targets(harness, url):
    material = full_material()
    material["metadata"]["source_url"] = url
    result = visuals.prepare(replace(harness.settings, analysis_read_paper_figures=True),
        {"id": "fixture-unsafe", "title": TITLE, "arxiv_id": "", "pdf_url": url}, material,
        fetch_transport=lambda *args: pytest.fail("Unsafe PDF URL must fail before network access"))
    assert result["status"] == "unavailable" and result["reason"] == "unsafe_url"
    assert result["images"] == [] and "private@" not in json.dumps(result)


def test_missing_renderer_is_cached_without_downloading_or_claiming_read_figures(harness, monkeypatch):
    settings = replace(harness.settings, analysis_read_paper_figures=True)
    monkeypatch.setattr(images, "renderer_available", lambda: False)
    material = full_material()
    original = deepcopy(material)
    fetch = lambda *args: pytest.fail("Missing renderer must be detected before public PDF download")
    first = visuals.prepare(settings, paper(harness), material, fetch_transport=fetch)
    assert first["status"] == "unavailable" and first["reason"] == "renderer_unavailable"
    assert visuals.prepare(settings, paper(harness), material, fetch_transport=fetch) == first
    assert first["images"] == [] and material == original and not harness.calls


def test_registered_pdf_partial_cache_is_immutable_and_only_bound_owners_can_preview(harness):
    settings = replace(harness.settings, analysis_read_paper_figures=True)
    selected = paper(harness)
    raw = synthetic_pdf(pages=9, title=selected["title"])
    calls = []

    def fetch(config, url, format):
        calls.append((url, format))
        assert url == "https://arxiv.org/pdf/" + PAPER_ID + "v1" and format == "pdf"
        return {"body": raw, "content_type": "application/pdf", "url": url}

    material = full_material()
    original = deepcopy(material)
    first = visuals.prepare(settings, selected, material, fetch_transport=fetch)
    assert first["status"] == "partial" and first["selected_pages"] == list(range(1, 9))
    assert first["omitted_pages"] == [9] and len(first["images"]) == 8
    assert all("data" not in item and item["url"].startswith("/api/v1/vision/assets/") for item in first["images"])
    second = visuals.prepare(settings, selected, material, fetch_transport=lambda *args: pytest.fail("A frozen cache must not be downloaded again"))
    assert second == first and len(calls) == 1 and material == original
    url = first["images"][0]["url"]
    assert harness.clients["alice"].get(url).status_code == 404
    own = chat_service.create(harness.settings, harness.users["alice"]["id"], PAPER_ID)
    with connect(harness.settings.database_path) as db:
        storage.bind_conversation(db, own["id"], first["images"])
    assert harness.clients["alice"].get(url).status_code == 200
    assert harness.clients["bob"].get(url).status_code == 404
    assert not harness.calls


@pytest.mark.parametrize("scanned", [True, False])
def test_pdf_pixels_do_not_bypass_missing_text_or_paper_identity_checks(harness, monkeypatch, scanned):
    settings = replace(harness.settings, analysis_read_paper_figures=True)
    selected = paper(harness)
    raw = synthetic_pdf(body=False, captions=False) if scanned else synthetic_pdf(
        title="Completely Different Molecular Plant Work", paper_id="2611.99999")
    monkeypatch.setattr(images, "render_pdf", lambda *args, **kwargs: pytest.fail("Unverified PDF must never enter the renderer"))
    material = full_material()
    result = visuals.prepare(settings, selected, material,
        fetch_transport=lambda config, url, format: {"body": raw, "content_type": "application/pdf", "url": url})
    assert result["status"] == "unavailable" and result["images"] == []
    assert result["reason"] == ("scanned_pdf" if scanned else "identity_mismatch")
    assert material["scope"] == "full_text" and not harness.calls


def stored_pages(harness):
    pixels = images.normalize_image(image_bytes())
    rendered = {"status": "partial", "images": [dict(pixels, page=2, label="Synthetic Figure 1")],
                "total_pages": 3, "candidate_pages": [2, 3], "selected_pages": [2],
                "omitted_pages": [3], "failed_pages": [], "reason": "page_limit"}
    return storage.save_paper_cache(harness.settings, PAPER_ID, "analysis-synthetic-page-cache", rendered,
                                   "https://arxiv.org/pdf/" + PAPER_ID + "v1", "synthetic-pixels-hash")


@pytest.mark.parametrize("suffix", ["", "v1"])
def test_legacy_frozen_html_context_derives_only_the_same_version_pdf(harness, suffix):
    selected = paper(harness)
    legacy = {key: selected[key] for key in ("id", "title", "authors")}
    material = full_material()
    material["metadata"].update(format="html", source_url="https://arxiv.org/html/" + PAPER_ID + suffix)
    original, calls = deepcopy(material), []
    raw = synthetic_pdf(title=selected["title"])

    def fetch(settings, url, format):
        calls.append(url)
        assert url == "https://arxiv.org/pdf/" + PAPER_ID + "v1" and format == "pdf"
        return {"body": raw, "content_type": "application/pdf", "url": url}

    result = visuals.prepare(replace(harness.settings, analysis_read_paper_figures=True), legacy, material, fetch_transport=fetch)
    assert result["status"] == "ready" and result["selected_pages"] == [1] and len(calls) == 1
    assert material == original and not harness.calls


def test_native_pdf_text_hash_change_prevents_new_pixels_from_entering_frozen_material(harness, monkeypatch):
    selected = paper(harness)
    url = "https://arxiv.org/pdf/" + PAPER_ID + "v1"
    initial = synthetic_pdf(title=selected["title"])
    changed = synthetic_pdf(title=selected["title"], extra_text="New evaluation conditions replace the previous source snapshot.")
    blocks = materials._extract({"body": initial, "content_type": "application/pdf", "url": url}, "pdf", url, selected)
    material = full_material()
    material.update(blocks=blocks, source_hash=hashlib.sha256(materials.encoded(["full_text", blocks]).encode()).hexdigest())
    material["metadata"].update(format="pdf", source_url=url, parser_version=materials.PARSER_VERSION)
    original = deepcopy(material)
    monkeypatch.setattr(images, "render_pdf", lambda *args: pytest.fail("Changed native text must not be rasterized under an old frozen hash"))
    result = visuals.prepare(replace(harness.settings, analysis_read_paper_figures=True), selected, material,
        fetch_transport=lambda *args: {"body": changed, "content_type": "application/pdf", "url": url})
    assert result["status"] == "unavailable" and result["reason"] == "identity_mismatch"
    assert result["images"] == [] and material == original and not harness.calls


@pytest.mark.parametrize("scope", ["full_text", "abstract"])
def test_one_narrative_call_carries_complete_material_and_available_pixels_with_persisted_bilingual_reading(harness, monkeypatch, scope):
    setup_user(harness, read_paper_figures=True)
    harness.material[PAPER_ID] = full_material(scope=scope)
    manifest = stored_pages(harness) if scope == "full_text" else visuals.empty("unavailable", "access_denied")
    calls = []
    monkeypatch.setattr(visuals, "prepare", lambda *args: deepcopy(manifest))

    def complete(settings, messages, **options):
        calls.append({"settings": settings, "messages": deepcopy(messages), "options": options})
        parts = messages[1]["content"]
        supplied = json.loads(parts[0]["text"] if isinstance(parts, list) else parts)
        return {"content": json.dumps(generated_content(supplied), ensure_ascii=False),
                "usage": {"input_tokens": 60, "output_tokens": 30}, "finish_reason": "stop"}

    # Run the real narrative -> provider.generate assembly, stopping only at
    # the transport boundary. This checks that asset metadata becomes pixels.
    monkeypatch.setattr(service, "generate", provider.generate)
    monkeypatch.setattr(provider, "complete", complete)
    task = submit(harness)
    drive(harness)
    assert len(calls) == 1 and detail(harness, task["id"])["status"] == "completed"
    messages = calls[0]["messages"]
    assert messages[0]["role"] == "system" and isinstance(messages[0]["content"], str)
    parts = messages[1]["content"]
    request = json.loads(parts[0]["text"] if isinstance(parts, list) else parts)
    assert request["analysis_workflow"] == "narrative-v1" and request["scope"] == scope
    original = "".join(block["text"] for block in harness.material[PAPER_ID]["blocks"])
    assert "".join(unit["text"] for unit in request["source_units"]) == original
    if manifest["images"]:
        data_url = next(part["image_url"]["url"] for part in parts if part["type"] == "image_url")
        assert base64.b64decode(data_url.split(",", 1)[1]) == harness.clients["alice"].get(manifest["images"][0]["url"]).content
        assert harness.clients["bob"].get(manifest["images"][0]["url"]).status_code == 404
    else:
        assert isinstance(parts, str) and request["metadata"]["fallback_reason"] == "access_denied"
    before = dump(harness.settings.database_path)
    for language in ("zh", "en", "zh"):
        response = harness.clients["alice"].get(f"/api/v1/analysis/reading/{PAPER_ID}?language={language}")
        assert response.status_code == 200 and response.json()["status"] == "completed"
        reading = response.json()["analysis"]
        assert reading["material_scope"] == scope and reading["visuals"] == manifest
        assert reading["result"]["visuals"] == manifest and reading["result"]["validation"] == "format_checked"
        assert set(reading["result"]["sections"]) == set(service.FIELDS)
        for field in service.FIELDS:
            expected = generated_content(request)["sections"][field]["text_" + language]
            assert reading["result"]["sections"][field]["text"] == expected
    assert dump(harness.settings.database_path) == before and len(calls) == 1
    assert config(harness)["budget"]["used"] == usage(harness)["requests"] == 1


def test_enabling_figures_does_not_relabel_or_regenerate_an_existing_text_success(harness, monkeypatch):
    setup_user(harness, read_paper_figures=False)
    first = submit(harness)
    drive(harness)
    original = harness.clients["alice"].get(f"/api/v1/analysis/reading/{PAPER_ID}").json()["analysis"]
    save(harness, read_paper_figures=True)
    monkeypatch.setattr(visuals, "prepare", lambda *args: pytest.fail("A saved reading must not acquire figures on GET"))
    monkeypatch.setattr(service, "generate", lambda *args: pytest.fail("Changing a preference must not regenerate a paid reading"))
    before = dump(harness.settings.database_path)
    for language in ("zh", "en", "zh"):
        saved = harness.clients["alice"].get(f"/api/v1/analysis/reading/{PAPER_ID}?language={language}").json()["analysis"]
        assert saved["id"] == first["id"] and saved["visuals"] == original["visuals"]
        assert saved["result"]["visuals"] == original["result"]["visuals"]
    assert dump(harness.settings.database_path) == before and len(harness.calls) == 1
    assert config(harness)["budget"]["used"] == 1


def test_failed_explicit_image_regeneration_keeps_old_success_and_actual_charge(harness, monkeypatch):
    setup_user(harness, read_paper_figures=False)
    first = submit(harness)
    drive(harness)
    original = harness.clients["alice"].get(f"/api/v1/analysis/reading/{PAPER_ID}").json()["analysis"]
    with connect(harness.settings.database_path) as db:
        old = dict(db.execute("SELECT * FROM paper_analysis_jobs WHERE id=?", (first["id"],)).fetchone())
        attempts = [dict(row) for row in db.execute("SELECT * FROM paper_analysis_attempts WHERE job_id=?", (first["id"],))]
    manifest = stored_pages(harness)
    save(harness, read_paper_figures=True)
    monkeypatch.setattr(visuals, "prepare", lambda *args: deepcopy(manifest))

    def rejected(settings, request, language):
        assert request["visuals"] == manifest and BODY_MARKER in str(request)
        raise provider.ProviderError("provider_image_not_supported")

    harness.response_factory = rejected
    second = submit(harness, job_id=first["id"])
    drive(harness)
    failed = detail(harness, second["id"])
    assert failed["status"] == "failed" and failed["error_code"] == "provider_image_not_supported"
    for language in ("zh", "en"):
        saved = harness.clients["alice"].get(f"/api/v1/analysis/reading/{PAPER_ID}?language={language}").json()["analysis"]
        assert saved["id"] == first["id"] and saved["visuals"] == original["visuals"]
    with connect(harness.settings.database_path) as db:
        assert dict(db.execute("SELECT * FROM paper_analysis_jobs WHERE id=?", (first["id"],)).fetchone()) == old
        assert [dict(row) for row in db.execute("SELECT * FROM paper_analysis_attempts WHERE job_id=?", (first["id"],))] == attempts
    assert len(harness.calls) == config(harness)["budget"]["used"] == usage(harness)["requests"] == 2
