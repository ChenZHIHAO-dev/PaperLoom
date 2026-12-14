"""Strict bilingual reading and uncapped per-call options use offline fixtures.

Passing these tests establishes language/evidence/cache boundaries, not live-model
scientific quality. Source quotes and original bibliography stay untranslated.
"""

import hashlib
import json
from concurrent.futures import Future
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import db as database
from app.analysis import automatic, materials, provider, service
from app.db import connect
from app.main import create_app
from app.papers import enrichment, identity
from app.settings import Settings, get_settings
from app.sources import scheduler, service as source_service
from app.sources.adapters import base_paper


PAPER_ID = "2611.83000"
SOURCE = "FlashAttention-2 uses 2 GPU workers to reduce cache memory. Evaluation reports 4 ms latency."
ZH_METHOD = "该方法采用 FlashAttention-2，并使用 2 个 GPU 工作进程减少缓存显存占用。"
EN_METHOD = "The method uses FlashAttention-2 with 2 GPU workers to reduce cache memory."


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    for module in (scheduler, automatic):
        monkeypatch.setattr(module.Scheduler, "start", lambda self: None)
        monkeypatch.setattr(module.Scheduler, "stop", lambda self: None)
    for key in ("ANALYSIS_OUTPUT_TOKEN_PARAMETER", "ANALYSIS_JSON_MODE", "ANALYSIS_THINKING", "ANALYSIS_PROXY_URL"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(service, "generate", lambda *args: pytest.fail("Use an offline bilingual model"))
    monkeypatch.setattr(provider, "build_opener", lambda *args: pytest.fail("No real model transport is allowed"))
    monkeypatch.setattr(source_service, "fetch", lambda *args: pytest.fail("No metadata network in language acceptance"))
    monkeypatch.setattr(enrichment, "fetch_json", lambda *args: pytest.fail("No publication provider in language acceptance"))


@pytest.fixture
def settings(tmp_path):
    return Settings(tmp_path / "bilingual.sqlite3", "fixture-bilingual-admin", "fixture-bilingual-password",
        analysis_enabled=True, analysis_api_base_url="https://model.fixture.invalid/v1",
        analysis_api_key="fixture-private-provider-key", analysis_model="fixture-bilingual-model",
        analysis_bilingual=True, analysis_workflow='legacy_review',
        analysis_max_chars=None, analysis_max_output_tokens=None)


def source_material(blocks=None):
    blocks = blocks or [{"id": "pdf-page-1", "label": "PDF page 1", "page": 1,
        "url": "https://arxiv.org/pdf/" + PAPER_ID + "v1#page=1", "text": SOURCE}]
    return {"title": "Synthetic original English paper title", "authors": ["Fixture Author"],
        "scope": "full_text", "blocks": deepcopy(blocks), "source_hash": hashlib.sha256(json.dumps(blocks, sort_keys=True).encode()).hexdigest(),
        "paper_version": PAPER_ID + "v1", "abstract_is_excerpt": False,
        "metadata": {"format": "pdf", "coverage": "full_text", "source_url": "https://arxiv.org/pdf/" + PAPER_ID + "v1",
                     "parser_version": "fixture-bilingual-parser", "fallback_reason": None}}


def localized_contents(material=None):
    material = material or source_material()
    block = material["blocks"][0]
    quote = SOURCE if SOURCE in block["text"] else block["text"][:200]
    absent = {"status": "not_reported", "text": "", "evidence": []}
    output = {}
    for language in ("zh", "en"):
        content = {"sections": {key: deepcopy(absent) for key in service.FIELDS},
                   "conditions": {key: deepcopy(absent) for key in service.CONDITIONS}}
        content["sections"]["method"] = {"status": "supported", "text": ZH_METHOD if language == "zh" else EN_METHOD,
            "evidence": [{"block_id": block["id"], "quote": quote}]}
        content["sections"]["validation"] = {"status": "supported", "text": "作者报告的延迟为 4 ms。" if language == "zh" else "Reported latency is 4 ms.",
            "evidence": [{"block_id": block["id"], "quote": quote}]}
        output[language] = content
    return output


def generated(material=None):
    localizations = localized_contents(material)
    return {"content": deepcopy(localizations["zh"]), "localized_content": localizations,
            "usage": {"input_tokens": 80, "output_tokens": 40}}


def wire_content(material=None):
    localized = localized_contents(material)
    return {group: {field: {"status": localized["zh"][group][field]["status"],
                           "text_zh": localized["zh"][group][field]["text"],
                           "text_en": localized["en"][group][field]["text"],
                           "evidence": deepcopy(localized["zh"][group][field]["evidence"])}
                    for field in localized["zh"][group]} for group in ("sections", "conditions")}


class HeldExecutor:
    def __init__(self):
        self.pending = []
    def submit(self, function, *args, **kwargs):
        future = Future()
        self.pending.append((function, args, kwargs, future))
        return future
    def run_all(self):
        while self.pending:
            function, args, kwargs, future = self.pending.pop(0)
            if future.set_running_or_notify_cancel():
                future.set_result(function(*args, **kwargs))


def install_paper(path):
    with connect(path) as db:
        db.execute("UPDATE papers SET data=json_set(data,'$.abstract','')")
        paper = base_paper(PAPER_ID, "Synthetic original English paper title", "2026-11-20", "arXiv", "https://arxiv.org/abs/" + PAPER_ID)
        paper.update(arxiv_id=PAPER_ID, source_version=PAPER_ID + "v1", abstract=SOURCE,
                     authors=["Fixture Author"], author_list_complete=True, bibliography_only=False)
        db.execute("INSERT INTO papers VALUES(?,?)", (PAPER_ID, json.dumps(paper)))


def cached_material(monkeypatch, value):
    def select(settings, paper):
        if paper["id"] != PAPER_ID:
            raise HTTPException(422, detail={"code": "material_unavailable"})
        return deepcopy(value)
    monkeypatch.setattr(materials, "select", select)
    monkeypatch.setattr(materials, "preparation_due", lambda *args: False)
    monkeypatch.setattr(materials, "prepare", lambda *args: pytest.fail("Language tests must not acquire documents"))


@pytest.fixture
def app(settings, monkeypatch):
    database.initialize(settings)
    source_service.initialize(settings.database_path)
    scheduler.initialize(settings.database_path)
    enrichment.initialize(settings.database_path)
    identity.initialize(settings.database_path)
    materials.initialize(settings.database_path)
    service.initialize(settings.database_path)
    automatic.initialize(settings.database_path)
    install_paper(settings.database_path)
    material = source_material()
    cached_material(monkeypatch, material)
    return SimpleNamespace(state=SimpleNamespace(settings=settings, analysis_executor=HeldExecutor(), fixture_material=material))


def model(monkeypatch, mutate=None):
    calls = []
    def generate(settings, material, language):
        calls.append({"material": deepcopy(material), "language": language})
        source_ids = material.get('source_units')
        legacy_material = {**material, 'blocks': [{'id': unit['block_id'], 'text': unit['text']} for unit in source_ids]} if source_ids else material
        result = generated(legacy_material)
        if mutate:
            mutate(result)
        if source_ids:
            localized = result.get('localized_content') or {}
            if set(localized) != {'zh', 'en'}:
                return {'content': {}, 'usage': result['usage']}
            wire = {}
            for group, fields in (('sections', service.FIELDS), ('conditions', service.CONDITIONS)):
                wire[group] = {}
                for field in fields:
                    zh, en = localized['zh'][group][field], localized['en'][group][field]
                    if zh['status'] != en['status'] or zh['evidence'] != en['evidence']:
                        return {'content': {}, 'usage': result['usage']}
                    clean_unknown = zh['status'] == 'not_reported' and not any((zh['text'], en['text'], zh['evidence'], en['evidence']))
                    wire[group][field] = {'status': zh['status'], 'claims': [] if clean_unknown else [{
                        'text_zh': zh['text'], 'text_en': en['text'], 'source_ids': [source_ids[0]['id']]}]}
            return {'content': wire, 'usage': result['usage']}
        if not material.get("output_languages"):
            return {"content": result["localized_content"][language], "usage": result["usage"]}
        return result
    monkeypatch.setattr(service, "generate", generate)
    return calls


def drive(app):
    future = automatic.tick(app)
    app.state.analysis_executor.run_all()
    return future.result(timeout=1) if future else []


def rows(path, table):
    with connect(path) as db:
        return [dict(row) for row in db.execute("SELECT * FROM " + table + " ORDER BY rowid")]


def test_both_languages_share_one_model_call_one_job_and_one_daily_reservation(app, monkeypatch):
    calls = model(monkeypatch)
    processed = drive(app)
    path = app.state.settings.database_path
    assert len(processed) == len(calls) == 1
    assert calls[0]["language"] == "zh" and calls[0]["material"]["output_languages"] == ["zh", "en"]
    jobs = rows(path, "paper_analysis_jobs")
    assert len(jobs) == 1 and jobs[0]["language"] == "zh" and jobs[0]["status"] == "completed"
    assert len(rows(path, "analysis_call_reservations")) == 1
    part = json.loads(rows(path, "paper_analysis_parts")[0]["result"])
    assert set(part["localized_content"]) == {"zh", "en"}
    zh = automatic.reading_status(app.state.settings, PAPER_ID, "zh")
    en = automatic.reading_status(app.state.settings, PAPER_ID, "en")
    assert zh["status"] == en["status"] == "completed"
    assert zh["analysis"]["id"] == en["analysis"]["id"] == jobs[0]["id"]
    assert zh["analysis"]["language"] == "zh" and en["analysis"]["language"] == "en"
    assert zh["analysis"]["result"]["sections"]["method"]["text"] == ZH_METHOD
    assert en["analysis"]["result"]["sections"]["method"]["text"] == EN_METHOD
    assert drive(app) == [] and len(calls) == 1


def test_bilingual_schema_keeps_common_evidence_numbers_and_unknown_status():
    material = source_material()
    validated = service.validate_bilingual_output(generated(material), material)
    for group in ("sections", "conditions"):
        for field in validated["zh"][group]:
            zh, en = validated["zh"][group][field], validated["en"][group][field]
            assert zh["status"] == en["status"] and zh["evidence"] == en["evidence"]
            if zh["status"] == "not_reported":
                assert zh["text"] == en["text"] == "" and zh["evidence"] == []
    assert validated["zh"]["sections"]["method"]["evidence"][0]["quote"] == SOURCE
    assert "FlashAttention-2" in validated["zh"]["sections"]["method"]["text"]


@pytest.mark.parametrize("violation", ["zh_english", "en_chinese", "zh_english_paragraph", "en_chinese_paragraph", "zh_one_character_padding", "different_status", "different_evidence", "zh_number", "en_number", "populated_unknown", "missing_language"])
def test_wrong_language_or_inconsistent_translation_cannot_be_a_completed_result(app, monkeypatch, violation):
    def corrupt(result):
        localized = result["localized_content"]
        zh, en = localized["zh"]["sections"]["method"], localized["en"]["sections"]["method"]
        if violation == "zh_english":
            zh["text"] = EN_METHOD
        elif violation == "en_chinese":
            en["text"] = ZH_METHOD
        elif violation == "zh_english_paragraph":
            zh["text"] = ZH_METHOD + "\n\n" + EN_METHOD
        elif violation == "en_chinese_paragraph":
            en["text"] = EN_METHOD + "\n\n" + ZH_METHOD
        elif violation == "zh_one_character_padding":
            zh["text"] = "中 " + ("The proposed method describes memory management and experimental evaluation with a detailed comparison to prior approaches. " * 4)
        elif violation == "different_status":
            en.update(status="not_reported", text="", evidence=[])
        elif violation == "different_evidence":
            en["evidence"] = [{"block_id": "pdf-page-1", "quote": "Evaluation reports 4 ms latency."}]
        elif violation == "zh_number":
            zh["text"] = ZH_METHOD.replace("2 个", "9 个")
        elif violation == "en_number":
            en["text"] = EN_METHOD.replace("2 GPU", "9 GPU")
        elif violation == "populated_unknown":
            localized["zh"]["conditions"]["hardware"]["text"] = "未报告"
        else:
            del localized["en"]
        result["content"] = deepcopy(localized["zh"])
    calls = model(monkeypatch, corrupt)
    drive(app)
    saved = rows(app.state.settings.database_path, "paper_analysis_jobs")
    assert len(saved) == len(calls) == 1 and saved[0]["status"] == "failed" and saved[0]["result"] is None
    for language in ("zh", "en"):
        assert automatic.reading_status(app.state.settings, PAPER_ID, language)["status"] != "completed"


def test_bilingual_mode_change_invalidates_old_single_language_policy_cache(app, monkeypatch):
    calls = model(monkeypatch)
    app.state.settings = replace(app.state.settings, analysis_bilingual=False)
    drive(app)
    old = rows(app.state.settings.database_path, "paper_analysis_jobs")
    assert len(old) == 2 and len(calls) == 2
    app.state.settings = replace(app.state.settings, analysis_bilingual=True)
    assert automatic.reading_status(app.state.settings, PAPER_ID, "zh")["status"] in {"stale", "language_review_required"}
    assert len(drive(app)) == 1 and len(calls) == 3
    after = rows(app.state.settings.database_path, "paper_analysis_jobs")
    assert after[:2] == old and len(after) == 3
    assert automatic.reading_status(app.state.settings, PAPER_ID, "en")["analysis"]["id"] == after[-1]["id"]


@pytest.mark.parametrize("budget", [None, 0])
def test_uncapped_input_sends_whole_large_document_once_without_truncating(app, monkeypatch, budget):
    blocks = [{"id": f"pdf-page-{page}", "page": page, "label": f"PDF page {page}",
        "url": "https://arxiv.org/pdf/" + PAPER_ID + f"v1#page={page}",
        "text": SOURCE + " Source context preserved in order. " * 1000} for page in (1, 2, 3)]
    material = source_material(blocks)
    cached_material(monkeypatch, material)
    app.state.settings = replace(app.state.settings, analysis_max_chars=budget)
    calls = model(monkeypatch)
    assert len(drive(app)) == len(calls) == 1
    assert 'blocks' not in calls[0]['material']
    for block in material['blocks']:
        assert ''.join(unit['text'] for unit in calls[0]['material']['source_units'] if unit['block_id'] == block['id']) == block['text']
    assert sum(len(block["text"]) for block in material["blocks"]) > 50000
    assert automatic.reading_status(app.state.settings, PAPER_ID, "en")["analysis"]["chunk_progress"] == {"completed": 1, "total": 1}


def test_explicit_finite_input_budget_still_covers_all_text_in_order():
    block = {"id": "fixture-long-block", "text": SOURCE * 200, "url": "https://arxiv.org/html/" + PAPER_ID + "v1#S2", "label": "Methods"}
    material = source_material([block])
    chunks = service.split_material(material, 1000)
    assert len(chunks) > 1
    assert "".join(item["text"] for chunk in chunks for item in chunk["blocks"]) == block["text"]
    assert all(sum(len(item["text"]) for item in chunk["blocks"]) <= 1000 for chunk in chunks)


class Response:
    headers = {"Content-Type": "application/json"}
    def __init__(self, content, finish_reason="stop"):
        self.content, self.finish_reason = content, finish_reason
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def read(self, maximum):
        return json.dumps({"choices": [{"finish_reason": self.finish_reason,
            "message": {"content": json.dumps(self.content, ensure_ascii=False)}}],
            "usage": {"prompt_tokens": 80, "completion_tokens": 40}}).encode()


def captured_transport(monkeypatch, *, finish_reason="stop"):
    requests = []
    class Opener:
        def open(self, request, timeout):
            payload = json.loads(request.data)
            material = json.loads(payload["messages"][1]["content"])
            requests.append(payload)
            return Response(wire_content(material), finish_reason)
    monkeypatch.setattr(provider, "build_opener", lambda *args: Opener())
    return requests


@pytest.mark.parametrize("parameter", ["max_tokens", "max_completion_tokens"])
def test_none_output_cap_omits_both_token_limit_parameters_and_one_response_has_two_languages(settings, monkeypatch, parameter):
    monkeypatch.setenv("ANALYSIS_OUTPUT_TOKEN_PARAMETER", parameter)
    requests = captured_transport(monkeypatch)
    material = {**source_material(), "output_languages": ["zh", "en"]}
    result = provider.generate(settings, material, "zh")
    assert len(requests) == 1
    assert "max_tokens" not in requests[0] and "max_completion_tokens" not in requests[0]
    assert json.loads(requests[0]["messages"][1]["content"]) == material
    assert result["content"]["sections"]["method"]["text"] == ZH_METHOD
    assert result["localized_content"]["en"]["sections"]["method"]["text"] == EN_METHOD
    assert set(service.validate_bilingual_output(result, material)) == {"zh", "en"}


def test_explicit_finite_output_cap_remains_compatible(settings, monkeypatch):
    monkeypatch.setenv("ANALYSIS_OUTPUT_TOKEN_PARAMETER", "max_tokens")
    requests = captured_transport(monkeypatch)
    provider.generate(replace(settings, analysis_max_output_tokens=512), {**source_material(), "output_languages": ["zh", "en"]}, "zh")
    assert requests[0]["max_tokens"] == 512 and "max_completion_tokens" not in requests[0]


def test_truncated_bilingual_model_output_is_rejected_even_when_its_json_parses(settings, monkeypatch):
    requests = captured_transport(monkeypatch, finish_reason="length")
    with pytest.raises(provider.ProviderError) as caught:
        provider.generate(settings, {**source_material(), "output_languages": ["zh", "en"]}, "zh")
    assert caught.value.code == "incomplete_model_output" and len(requests) == 1


def test_default_environment_uses_bilingual_and_no_artificial_call_caps(monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "fixture-settings-password")
    for key in ("ANALYSIS_MAX_OUTPUT_TOKENS", "ANALYSIS_MAX_CHARS", "ANALYSIS_BILINGUAL"):
        monkeypatch.delenv(key, raising=False)
    configured = get_settings()
    assert configured.analysis_bilingual is True
    assert configured.analysis_max_chars is None and configured.analysis_max_output_tokens is None


def test_guest_language_switch_only_projects_cached_localization_without_new_charge(settings, monkeypatch):
    calls = model(monkeypatch)
    material = source_material()
    cached_material(monkeypatch, material)
    with TestClient(create_app(settings)) as client:
        install_paper(settings.database_path)
        original = client.app.state.analysis_executor
        client.app.state.analysis_executor = HeldExecutor()
        try:
            drive(client.app)
            tables = ("paper_analysis_jobs", "paper_analysis_parts", "analysis_call_reservations")
            before = {table: rows(settings.database_path, table) for table in tables}
            for language, text in (("zh", ZH_METHOD), ("en", EN_METHOD), ("zh", ZH_METHOD), ("en", EN_METHOD)):
                response = client.get("/api/v1/analysis/reading/" + PAPER_ID, params={"language": language})
                assert response.status_code == 200
                value = response.json()
                assert value["status"] == "completed" and value["analysis"]["language"] == language
                assert value["analysis"]["result"]["sections"]["method"]["text"] == text
                assert value["analysis"]["result"]["sections"]["method"]["evidence"][0]["quote"] == SOURCE
            assert {table: rows(settings.database_path, table) for table in tables} == before
            assert len(calls) == 1
        finally:
            client.app.state.analysis_executor = original
