"""Offline full-text fixtures; no downloaded paper or deployed database is used."""

import json
import socket
import time
from copy import deepcopy
from dataclasses import replace
from io import BytesIO
from types import SimpleNamespace
from urllib.error import HTTPError

import pytest
from fastapi import HTTPException
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.db import connect, initialize as initialize_database
from app.analysis import materials
from app.settings import Settings
from app.sources.adapters import base_paper


TITLE = "Synthetic Full Text Material Fixture"
ABSTRACT = "This complete synthetic abstract reports a fixture method and its evaluation."
PARAGRAPH = "This synthetic paragraph describes the experimental setup, the model implementation, and the author reported evaluation conditions. "


@pytest.fixture
def settings(tmp_path):
    value = Settings(tmp_path / "materials.sqlite3", "fixture-materials-admin", "fixture-materials-password")
    initialize_database(value)
    return value


@pytest.fixture
def paper(settings):
    value = base_paper("2611.82000", TITLE, "2026-11-20", "arXiv", "https://arxiv.org/abs/2611.82000v2")
    value.update(arxiv_id="2611.82000", source_version="2611.82000v2", abstract=ABSTRACT,
                 abstract_is_excerpt=False, authors=["Fixture Author"], author_list_complete=True,
                 pdf_url="https://arxiv.org/pdf/2611.82000v2")
    with connect(settings.database_path) as db:
        db.execute("INSERT INTO papers VALUES(?,?)", (value["id"], json.dumps(value)))
    return value


def html_article(*, title=TITLE, identifier="2611.82000v2", repeats=6):
    return (f'<html><head><meta name="citation_arxiv_id" content="{identifier}"></head><body>'
            '<nav>Private navigation should not become source text.</nav><article class="ltx_document">'
            f'<h1>{title}</h1><section id="S1"><h2>1 Introduction</h2><p>{PARAGRAPH * repeats}</p></section>'
            f'<section id="S2"><h2>2 Methods</h2><p>{PARAGRAPH * repeats}</p>'
            '<script>Private script should not become source text.</script></section>'
            f'<section id="S3"><h2>3 Evaluation</h2><p>{PARAGRAPH * repeats}</p></section>'
            '<section id="S4"><h2>4 Conclusions</h2><p>End of the complete synthetic article.</p></section>'
            '</article></body></html>').encode()


def pdf_document(*, title=TITLE, blank_second=False, pages=None):
    if pages is None:
        pages = [title + "\n1 Introduction\n" + "\n".join([PARAGRAPH] * 10),
                 "2 Methods\n" + "\n".join([PARAGRAPH] * 10) + "\n3 Evaluation\n4 Conclusions"]
        if blank_second:
            pages[1] = ""
    writer = PdfWriter()
    font = writer._add_object(DictionaryObject({NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"), NameObject("/BaseFont"): NameObject("/Helvetica")}))
    for text in pages:
        page = writer.add_blank_page(width=612, height=792)
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"):
            DictionaryObject({NameObject("/F1"): font})})
        if text:
            lines = [line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") for line in text.splitlines()]
            stream = DecodedStreamObject()
            stream.set_data(("BT /F1 10 Tf 12 TL 40 740 Td " + " ".join("(" + line + ") Tj T*" for line in lines) + " ET").encode())
            page[NameObject("/Contents")] = writer._add_object(stream)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def response(body, kind, url=None):
    value = {"body": body, "content_type": "text/html" if kind == "html" else "application/pdf"}
    if url:
        value["url"] = url
    return value


def cached_rows(path):
    with connect(path) as db:
        return [dict(row) for row in db.execute("SELECT * FROM paper_fulltexts ORDER BY rowid")]


def test_select_is_read_only_before_cache_initialization_and_uses_only_complete_abstract(settings, paper, monkeypatch):
    monkeypatch.setattr(materials, "fetch_transport", lambda *args: pytest.fail("A reading GET must never download"))
    with connect(settings.database_path) as db:
        before = [row[0] for row in db.execute("SELECT name FROM sqlite_master ORDER BY name")]
    selected = materials.select(settings, paper)
    assert selected["scope"] == selected["metadata"]["coverage"] == "abstract"
    assert selected["metadata"]["fallback_reason"] == "full_text_not_prepared"
    assert selected["metadata"]["source_url"] == paper["url"]
    assert selected["blocks"][0]["text"] == ABSTRACT
    with connect(settings.database_path) as db:
        assert [row[0] for row in db.execute("SELECT name FROM sqlite_master ORDER BY name")] == before
    for invalid in ({**paper, "abstract_is_excerpt": True}, {**paper, "abstract": ""}):
        with pytest.raises(HTTPException) as caught:
            materials.select(settings, invalid)
        assert caught.value.status_code == 422 and caught.value.detail["code"] == "material_unavailable"


def test_arxiv_article_is_preferred_cached_and_has_only_real_html_locators(settings, paper):
    calls = []
    def transport(config, url, kind):
        calls.append((url, kind))
        return response(html_article(), kind)
    prepared = materials.prepare(settings, paper, fetch_transport=transport)
    assert calls == [("https://arxiv.org/html/2611.82000v2", "html")]
    assert prepared["scope"] == prepared["metadata"]["coverage"] == "full_text"
    assert prepared["metadata"]["format"] == "html" and prepared["metadata"]["fallback_reason"] is None
    assert any(block["url"].endswith("#S2") for block in prepared["blocks"])
    assert all("page" not in block for block in prepared["blocks"])
    assert "Private navigation" not in json.dumps(prepared) and "Private script" not in json.dumps(prepared)
    before = cached_rows(settings.database_path)
    assert materials.select(settings, paper) == prepared
    assert materials.prepare(settings, paper, fetch_transport=transport) == prepared
    assert cached_rows(settings.database_path) == before and len(calls) == 1
    assert not materials.preparation_due(settings, paper)


def test_html_unavailable_falls_back_to_real_pdf_and_preserves_each_page(settings, paper):
    calls = []
    def transport(config, url, kind):
        calls.append((url, kind))
        if kind == "html":
            raise HTTPError(url, 404, "Synthetic missing HTML", None, None)
        return response(pdf_document(), kind)
    result = materials.prepare(settings, paper, fetch_transport=transport)
    assert [kind for _, kind in calls] == ["html", "pdf"]
    assert result["scope"] == "full_text" and result["metadata"]["format"] == "pdf"
    assert [block["page"] for block in result["blocks"]] == [1, 2]
    assert [block["id"] for block in result["blocks"]] == ["pdf-page-1", "pdf-page-2"]
    assert all(block["url"].endswith(f"#page={block['page']}") for block in result["blocks"])


def test_registered_nonarxiv_oa_pdf_is_supported_without_guessing_html(settings, paper):
    changed = {**paper, "arxiv_id": "", "source_version": "pmlr-v267",
               "pdf_url": "https://raw.githubusercontent.com/mlresearch/v267/main/assets/fixture25a/fixture25a.pdf"}
    calls = []
    def transport(config, url, kind):
        calls.append((url, kind))
        return response(pdf_document(), kind)
    result = materials.prepare(settings, changed, fetch_transport=transport)
    assert result["scope"] == "full_text" and calls == [(changed["pdf_url"], "pdf")]


def test_failure_cache_cools_without_repeated_downloads_and_never_changes_abstract_hash(settings, paper, monkeypatch):
    calls = []
    initial = materials.select(settings, paper)
    def unavailable(config, url, kind):
        calls.append(url)
        raise materials.MaterialError("access_denied")
    result = materials.prepare(settings, paper, fetch_transport=unavailable)
    assert len(calls) == 2 and result["metadata"]["fallback_reason"] == "access_denied"
    assert result["metadata"]["coverage"] == "abstract" and result["metadata"]["source_url"] == paper["url"]
    assert result["source_hash"] == initial["source_hash"] and result["blocks"] == initial["blocks"]
    assert result["metadata"]["retry_after"] and not materials.preparation_due(settings, paper)
    before = cached_rows(settings.database_path)
    assert materials.prepare(settings, paper, fetch_transport=unavailable) == result
    assert materials.select(settings, paper) == result
    assert cached_rows(settings.database_path) == before and len(calls) == 2
    future = time.time() + materials.COOLDOWN_SECONDS + 1
    monkeypatch.setattr(materials.time, "time", lambda: future)
    assert materials.preparation_due(settings, paper)
    materials.prepare(settings, paper, fetch_transport=unavailable)
    assert len(calls) == 4 and len(cached_rows(settings.database_path)) == 1


def test_failed_acquisition_is_cached_even_when_no_abstract_fallback_is_usable(settings, paper):
    missing = {**paper, "abstract": "", "abstract_is_excerpt": True}
    calls = []
    def unavailable(*args):
        calls.append(args)
        raise materials.MaterialError("network_error")
    for _ in range(2):
        with pytest.raises(HTTPException) as caught:
            materials.prepare(settings, missing, fetch_transport=unavailable)
        assert caught.value.detail["code"] == "material_unavailable"
    assert len(calls) == 2 and len(cached_rows(settings.database_path)) == 1
    assert not materials.preparation_due(settings, missing)


@pytest.mark.parametrize("url", [
    "http://arxiv.org/pdf/2611.82000v2", "https://127.0.0.1/private.pdf", "https://[::1]/private.pdf",
    "https://user:private@arxiv.org/pdf/2611.82000v2", "https://arxiv.org:8443/pdf/2611.82000v2",
    "https://arxiv.org.evil.example/pdf/2611.82000v2", "https://arxiv.org/pdf/2611.82000v2?token=private",
    "https://raw.githubusercontent.com/attacker/papers/main/private.pdf",
    "https://proceedings.mlr.press/v267/fixture25a/other25a.pdf", "file:///etc/passwd",
])
def test_unregistered_urls_are_rejected_before_injected_transport(settings, paper, url):
    changed = {**paper, "arxiv_id": "", "pdf_url": url}
    def forbidden(*args):
        pytest.fail("Unsafe URLs must be rejected before any request")
    result = materials.prepare(settings, changed, fetch_transport=forbidden)
    assert result["scope"] == "abstract" and result["metadata"]["fallback_reason"] == "unsafe_url"
    assert "private" not in json.dumps(result)


@pytest.mark.parametrize("reason,body", [
    ("not_full_text", b"<html><article><h1>Abstract only</h1><h2>Abstract</h2><p>" + b"Abstract text. " * 300 + b"</p></article></html>"),
    ("not_full_text", html_article().replace(b"</article>", b"")),
    ("identity_mismatch", html_article(identifier="2611.99999v2")),
    ("identity_mismatch", html_article(title="An Unrelated Molecular Biology Study")),
])
def test_html_requires_actual_complete_article_structure_and_compatible_identity(paper, reason, body):
    with pytest.raises(materials.MaterialError) as caught:
        materials._html(body, "https://arxiv.org/html/2611.82000v2", paper)
    assert caught.value.code == reason


def test_html_family_only_metadata_does_not_invent_a_conflicting_version(paper):
    blocks = materials._html(html_article(identifier="2611.82000"), "https://arxiv.org/html/2611.82000v2", paper)
    assert blocks
    with pytest.raises(materials.MaterialError) as caught:
        materials._html(html_article(identifier="2611.82000v1"), "https://arxiv.org/html/2611.82000v2", paper)
    assert caught.value.code == "identity_mismatch"


@pytest.mark.parametrize("kind", ["scanned", "partial", "truncated", "wrong_title", "too_many_pages"])
def test_pdf_quality_failures_never_masquerade_as_full_text(paper, kind):
    body = (pdf_document(pages=[""]) if kind == "scanned" else
            pdf_document(blank_second=True) if kind == "partial" else
            pdf_document()[:-15] if kind == "truncated" else
            pdf_document(title="Unrelated Molecular Biology Study") if kind == "wrong_title" else
            pdf_document(pages=[""] * 101))
    expected = {"scanned": "scanned_pdf", "partial": "partial_extraction", "truncated": "pdf_unreadable",
                "wrong_title": "identity_mismatch", "too_many_pages": "too_many_pages"}[kind]
    with pytest.raises(materials.MaterialError) as caught:
        materials._pdf(body, paper["pdf_url"], paper)
    assert caught.value.code == expected


def test_long_document_is_not_silently_truncated_to_the_model_call_limit(settings, paper):
    settings = replace(settings, analysis_max_chars=24000)
    result = materials.prepare(settings, paper, fetch_transport=lambda config, url, kind: response(html_article(repeats=100), kind))
    assert result["scope"] == "full_text"
    assert sum(len(block["text"]) for block in result["blocks"]) > settings.analysis_max_chars
    assert result["blocks"][-1]["text"] == "End of the complete synthetic article."
    with pytest.raises(materials.MaterialError) as caught:
        materials._html(html_article(repeats=800), "https://arxiv.org/html/2611.82000v2", paper)
    assert caught.value.code == "document_too_large"


def test_html_challenge_and_redirected_or_html_pdf_responses_fall_back_safely(settings, paper):
    def challenge(config, url, kind):
        return {"body": b"<html><title>Please sign in or verify access</title></html>", "content_type": "text/html"}
    result = materials.prepare(settings, paper, fetch_transport=challenge)
    assert result["scope"] == "abstract" and result["metadata"]["fallback_reason"] == "invalid_content_type"
    other = {**paper, "source_version": "2611.82000v3"}
    result = materials.prepare(settings, other, fetch_transport=lambda config, url, kind: response(
        html_article() if kind == "html" else pdf_document(), kind, "https://evil.example/login"))
    assert result["scope"] == "abstract" and result["metadata"]["fallback_reason"] in {"unsafe_url", "redirect_blocked"}


def test_material_cache_is_version_abstract_and_parser_specific_and_never_stores_notes(settings, paper, monkeypatch):
    calls = []
    def transport(config, url, kind):
        calls.append(url)
        return response(html_article(identifier=""), kind)
    private = {**paper, "note": "Private note must never become public material."}
    first = materials.prepare(settings, private, fetch_transport=transport)
    changed = {**paper, "source_version": "2611.82000v3"}
    assert materials.select(settings, changed)["scope"] == "abstract"
    second = materials.prepare(settings, changed, fetch_transport=transport)
    changed = {**changed, "abstract": ABSTRACT + " New complete source abstract."}
    assert materials.select(settings, changed)["scope"] == "abstract"
    materials.prepare(settings, changed, fetch_transport=transport)
    monkeypatch.setattr(materials, "PARSER_VERSION", "fixture-next-parser")
    assert materials.select(settings, changed)["scope"] == "abstract"
    materials.prepare(settings, changed, fetch_transport=transport)
    assert len(cached_rows(settings.database_path)) == len(calls) == 4
    assert first["paper_version"] != second["paper_version"]
    assert "Private note" not in json.dumps(cached_rows(settings.database_path))


def test_dns_private_addresses_are_rejected_before_connect(monkeypatch):
    monkeypatch.setattr(materials.socket, "getaddrinfo", lambda *args, **kwargs: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))])
    monkeypatch.setattr(materials.socket, "socket", lambda *args: pytest.fail("Private DNS must not be connected"))
    with pytest.raises(materials.MaterialError) as caught:
        materials._public_connection(("arxiv.org", 443), timeout=1)
    assert caught.value.code == "unsafe_url"


def test_transport_uses_explicit_empty_proxy_map_and_bounded_unsigned_request(settings, monkeypatch):
    captured = {}
    class Response:
        headers = {"Content-Type": "application/pdf"}
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def read(self, maximum):
            captured["read_limit"] = maximum
            return b"%PDF-fixture"
    class Opener:
        def open(self, request, timeout):
            captured.update(request=request, timeout=timeout)
            return Response()
    def build(*handlers):
        captured["handlers"] = handlers
        return Opener()
    monkeypatch.setenv("HTTPS_PROXY", "http://private-proxy.invalid:99")
    monkeypatch.setattr(materials, "build_opener", build)
    monkeypatch.setattr(materials, "reserve_request", lambda path: None)
    materials.fetch_transport(settings, "https://arxiv.org/pdf/2611.82000v2", "pdf")
    assert captured["handlers"][0].proxies == {}
    assert captured["timeout"] == 25 and captured["read_limit"] == materials.MAX_BYTES["pdf"] + 1
    assert captured["request"].get_header("Authorization") is None and captured["request"].get_header("Cookie") is None
    with pytest.raises(materials.MaterialError) as caught:
        materials.NoRedirects().redirect_request(None, None, 302, "redirect", {}, "https://evil.example")
    assert caught.value.code == "redirect_blocked"
