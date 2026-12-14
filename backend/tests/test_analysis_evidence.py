"""Offline acceptance for server-resolved, claim-scoped bilingual evidence.

These checks establish source coverage and validation boundaries. They do not
establish semantic entailment or replace a scientific review of live outputs.
"""

import hashlib
import json
from copy import deepcopy
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app import db as database
from app.analysis import automatic, evidence, materials, provider, routes, service
from app.db import connect
from app.papers import enrichment, identity
from app.settings import Settings
from app.sources import scheduler, service as source_service
from app.sources.adapters import base_paper


PAPER_ID = "2611.84000"
TITLE = "Synthetic Original Evidence Fixture"
ABSTRACT = ("This complete acquired abstract describes a controller using 2 GPU workers. "
            "The authors report delay of 2.5 ms and preserve the complete original abstract.")
METHOD_ZH = "控制器采用 2 GPU 工作进程。"
METHOD_EN = "The controller uses 2 GPU workers."


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    for module in (scheduler, automatic):
        monkeypatch.setattr(module.Scheduler, "start", lambda self: None)
        monkeypatch.setattr(module.Scheduler, "stop", lambda self: None)
    for key in ("ANALYSIS_OUTPUT_TOKEN_PARAMETER", "ANALYSIS_JSON_MODE", "ANALYSIS_THINKING", "ANALYSIS_PROXY_URL"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(service, "generate", lambda *args: pytest.fail("Install an offline evidence provider"))
    monkeypatch.setattr(provider, "build_opener", lambda *args: pytest.fail("No live model request is allowed"))
    monkeypatch.setattr(materials, "fetch_transport", lambda *args: pytest.fail("No live body acquisition is allowed"))
    monkeypatch.setattr(source_service, "fetch", lambda *args: pytest.fail("No source ingestion network is allowed"))
    monkeypatch.setattr(enrichment, "fetch_json", lambda *args: pytest.fail("No publication network is allowed"))


@pytest.fixture
def settings(tmp_path):
    return Settings(tmp_path / "evidence.sqlite3", "fixture-evidence-admin", "fixture-evidence-password",
        analysis_enabled=True, analysis_api_base_url="https://model.fixture.invalid/v1",
        analysis_api_key="fixture-secret-never-published", analysis_model="fixture-evidence-model",
        analysis_bilingual=True, analysis_workflow='legacy_review',
        analysis_max_chars=None, analysis_max_output_tokens=None,
        analysis_daily_requests=10)


def full_material(blocks=None):
    if blocks is None:
        blocks = [
            {"id": "pdf-page-7", "label": "PDF page 7", "page": 7,
             "url": f"https://arxiv.org/pdf/{PAPER_ID}v1#page=7",
             "text": ("2 Methods\nThe controller uses 2 GPU workers.\n"
                      "The servo updates at 1000\nHz, with delay 2.5\nms and load 0.5 kg.\n"
                      "The error is ≤ 0.02 m, and the signed offset is −0.03 m.\n")},
            {"id": "pdf-page-8", "label": "PDF page 8", "page": 8,
             "url": f"https://arxiv.org/pdf/{PAPER_ID}v1#page=8",
             "text": ("3 Evaluation\nThe reference implementation uses 8 CPU workers and reports 92.3% accuracy.\n"
                      "End of the acquired source.\n")},
        ]
    return {"title": TITLE, "authors": ["Fixture Author"], "scope": "full_text", "blocks": deepcopy(blocks),
        "source_hash": hashlib.sha256(json.dumps(blocks, sort_keys=True).encode()).hexdigest(),
        "paper_version": PAPER_ID + "v1", "abstract_is_excerpt": False,
        "metadata": {"source_url": f"https://arxiv.org/pdf/{PAPER_ID}v1", "format": "pdf",
                     "coverage": "full_text", "fallback_reason": None, "parser_version": "fixture-evidence-parser"}}


def part(material=None):
    parts = evidence.prepare_parts(material or full_material(), max_chars=None)
    assert len(parts) == 1
    return parts[0]


def unit_ids(material, text, block_id=None):
    """Find a claim's source span without relying on a particular splitter."""
    candidates = [block for block in material["blocks"] if not block_id or block["id"] == block_id]
    block = next(block for block in candidates if text in block["text"])
    start, end = block["text"].index(text), block["text"].index(text) + len(text)
    return [unit["id"] for unit in material["source_units"]
            if unit["block_id"] == block["id"] and unit["start"] < end and unit["end"] > start]


def raw_content():
    absent = {"status": "not_reported", "claims": []}
    return {"sections": {field: deepcopy(absent) for field in service.FIELDS},
            "conditions": {field: deepcopy(absent) for field in service.CONDITIONS}}


def claim(zh, en, source_ids):
    return {"text_zh": zh, "text_en": en, "source_ids": source_ids}


def output(material=None):
    material = material or part()
    content = raw_content()
    content["sections"]["method"] = {"status": "supported", "claims": [
        claim(METHOD_ZH, METHOD_EN, unit_ids(material, "The controller uses 2 GPU workers."))]}
    return {"content": content, "usage": {"input_tokens": 90, "output_tokens": 30}}


def assert_failure(generated, material, *, field="method", index=0, group="sections", code="invalid_model_output"):
    with pytest.raises(provider.ProviderError) as caught:
        service.validate_bilingual_output(generated, material)
    error = caught.value
    assert error.code == code
    assert error.detail["group"] == group and error.detail["field"] == field
    assert error.detail["claim_index"] == index and error.detail["reason"]
    assert set(error.detail) <= {"reason", "group", "field", "claim_index", "language"}
    return error


def assert_complete_coverage(material, units):
    assert len({unit["id"] for unit in units}) == len(units)
    for block in material["blocks"]:
        selected = sorted((unit for unit in units if unit["block_id"] == block["id"]), key=lambda item: item["start"])
        cursor = 0
        for unit in selected:
            assert unit["start"] == cursor and unit["end"] > cursor
            assert unit["text"] == block["text"][unit["start"]:unit["end"]]
            assert unit["label"] == block["label"]
            if "page" in block:
                assert unit["page"] == block["page"]
            if "url" in block:
                assert unit["url"] == block["url"]
            cursor = unit["end"]
        assert cursor == len(block["text"])
        assert "".join(unit["text"] for unit in selected) == block["text"]


def test_source_units_cover_every_original_character_and_keep_real_page_locators():
    original = full_material()
    before = deepcopy(original)
    units = evidence.source_units(original, max_unit_chars=55)
    assert_complete_coverage(original, units)
    assert evidence.source_units(original, max_unit_chars=55) == units
    assert original == before
    assert {unit["page"] for unit in units} == {7, 8}
    assert all(unit["url"].endswith("#page=" + str(unit["page"])) for unit in units)
    reconstructed = "".join(unit["text"] for unit in units)
    for original_span in ("1000\nHz", "2.5\nms", "0.5 kg", "92.3%", "≤ 0.02 m", "−0.03 m"):
        assert original_span in reconstructed


@pytest.mark.parametrize("maximum", [None, 0, 1000])
def test_parts_preserve_complete_large_document_and_frozen_offset_coverage(maximum):
    original = full_material([{"id": f"pdf-page-{page}", "label": f"PDF page {page}", "page": page,
        "url": f"https://arxiv.org/pdf/{PAPER_ID}v1#page={page}",
        "text": ("Exact source including 2.5\nms and 1000\nHz. \n" * 900) + "End of this actual page.\n"}
        for page in (7, 8)])
    before = deepcopy(original)
    parts = evidence.prepare_parts(original, max_chars=maximum)
    assert len(parts) == 1 if maximum in (None, 0) else len(parts) > 1
    units = [unit for item in parts for unit in item["source_units"]]
    assert_complete_coverage(original, units)
    assert original == before
    for item in parts:
        request = evidence.request_material(item)
        assert request["source_units"] == item["source_units"]
        assert request["evidence_protocol"] == "source-ids-v1" and request["output_languages"] == ["zh", "en"]
        assert "blocks" not in request
        assert request["paper_version"] == original["paper_version"]
        if maximum:
            assert sum(len(unit["text"]) for unit in request["source_units"]) <= maximum


def test_server_resolves_raw_source_ids_to_exact_quotes_and_claim_fragments():
    material = part()
    generated = output(material)
    generated_before, material_before = deepcopy(generated), deepcopy(material)
    validated = service.validate_bilingual_output(generated, material)
    units = {unit["id"]: unit for unit in material["source_units"]}
    for language, text in (("zh", METHOD_ZH), ("en", METHOD_EN)):
        field = validated[language]["sections"]["method"]
        assert field["status"] == "supported" and field["text"] == text
        assert len(field["fragments"]) == 1
        fragment = field["fragments"][0]
        assert fragment["text"] == text and fragment["claim_index"] == 0
        assert fragment["source_ids"] == generated["content"]["sections"]["method"]["claims"][0]["source_ids"]
        assert fragment["evidence"] == field["evidence"]
        for citation in field["evidence"]:
            source = units[citation["source_id"]]
            assert citation["quote"] == source["text"]
            assert citation["block_id"] == source["block_id"] and citation["page"] == 7
            assert citation["start"] == source["start"] and citation["end"] == source["end"]
            assert citation["url"] == source["url"]
    assert validated["zh"]["sections"]["method"]["evidence"] == validated["en"]["sections"]["method"]["evidence"]
    assert generated == generated_before and material == material_before
    for group in ("sections", "conditions"):
        for field in validated["zh"][group]:
            if validated["zh"][group][field]["status"] == "not_reported":
                for language in ("zh", "en"):
                    assert validated[language][group][field]["text"] == ""
                    assert validated[language][group][field]["evidence"] == []
                    assert validated[language][group][field]["fragments"] == []


@pytest.mark.parametrize("property", ["text", "start", "page", "url"])
def test_frozen_source_units_reject_changed_text_offsets_and_locators(property):
    material = part()
    generated = output(material)
    altered = material["source_units"][0]
    altered[property] = {"text": "Altered source words.", "start": 1, "page": 99,
                         "url": "https://arxiv.org/pdf/another-paper#page=99"}[property]
    with pytest.raises(provider.ProviderError) as caught:
        service.validate_bilingual_output(generated, material)
    assert caught.value.code == "invalid_model_output"
    assert caught.value.detail["reason"] == "invalid_source_unit"


def test_cross_line_decimal_and_unit_claims_keep_source_quotes_byte_for_byte():
    material = part()
    generated = output(material)
    generated["content"]["sections"]["validation"] = {"status": "supported", "claims": [claim(
        "伺服更新频率为 1000 Hz，延迟为 2.5 ms，负载为 0.5 kg。",
        "The servo update frequency is 1000 Hz, with delay of 2.5 ms and load of 0.5 kg.",
        unit_ids(material, "The servo updates at 1000\nHz, with delay 2.5\nms and load 0.5 kg."))]}
    generated["content"]["conditions"]["metrics"] = {"status": "supported", "claims": [claim(
        "作者报告准确率为 92.3%。", "The authors report accuracy of 92.3%.",
        unit_ids(material, "92.3% accuracy."))]}
    validated = service.validate_bilingual_output(generated, material)
    quotes = "".join(item["quote"] for item in validated["zh"]["sections"]["validation"]["evidence"])
    assert "1000\nHz" in quotes and "2.5\nms" in quotes and "0.5 kg" in quotes
    assert "92.3%" in "".join(item["quote"] for item in validated["en"]["conditions"]["metrics"]["evidence"])


def test_adjacent_source_units_cannot_split_a_decimal_into_different_numeric_facts():
    # A long extracted line can reach a unit boundary inside a number. Frozen
    # offsets establish adjacency; adding a separator here would alter evidence.
    prefix = ("Source context " * 60)[:698] + " "
    material = part(full_material([{"id": "pdf-page-7", "label": "PDF page 7", "page": 7,
        "url": f"https://arxiv.org/pdf/{PAPER_ID}v1#page=7", "text": prefix + "2.5\nms measured delay."}]))
    source_ids = unit_ids(material, "2.5\nms")
    assert len(source_ids) == 2
    generated = {"content": raw_content(), "usage": {}}
    generated["content"]["sections"]["validation"] = {"status": "supported", "claims": [
        claim("测得延迟为 2.5 ms。", "The measured delay is 2.5 ms.", source_ids)]}
    validated = service.validate_bilingual_output(generated, material)
    quotes = validated["zh"]["sections"]["validation"]["evidence"]
    assert "2.5\nms" in "".join(item["quote"] for item in quotes)


@pytest.mark.parametrize("invalid", ["unknown", "other_version", "other_source_hash"])
def test_unknown_or_cross_version_source_ids_are_rejected(invalid):
    old = part()
    material = deepcopy(full_material())
    if invalid == "other_version":
        material["paper_version"] = PAPER_ID + "v2"
    elif invalid == "other_source_hash":
        material["source_hash"] = "different-source-fingerprint"
    current = part(material)
    generated = output(old)
    if invalid == "unknown":
        generated["content"]["sections"]["method"]["claims"][0]["source_ids"] = ["not-a-current-source-unit"]
    else:
        assert {unit["id"] for unit in old["source_units"]}.isdisjoint({unit["id"] for unit in current["source_units"]})
    assert_failure(generated, current)


def test_each_claim_must_have_its_own_numeric_support_without_borrowing_from_another_claim():
    material = part()
    generated = output(material)
    generated["content"]["sections"]["method"]["claims"] += [claim(
        "参考实现使用 8 CPU 工作进程。", "The reference implementation uses 8 CPU workers.",
        unit_ids(material, "The reference implementation uses 8 CPU workers"))]
    # A correct neighboring claim does not authorize changing this claim's 2 to 8.
    first = generated["content"]["sections"]["method"]["claims"][0]
    first.update(text_zh="控制器采用 8 GPU 工作进程。", text_en="The controller uses 8 GPU workers.")
    assert_failure(generated, material, index=0)


def test_simulation_claim_cannot_borrow_hardware_conditions_from_another_source():
    material = part(full_material([
        {"id": "simulation", "label": "Simulation", "text": "A simulation reports an error bound ≤ 0.02 m."},
        {"id": "hardware", "label": "Physical implementation", "text": "The physical robot uses 8 CPU workers."},
    ]))
    generated = {"content": raw_content(), "usage": {}}
    generated["content"]["sections"]["validation"] = {"status": "supported", "claims": [claim(
        "实机实验报告误差界为 ≤ 0.02 m。", "The physical robot reports an error bound of ≤ 0.02 m.",
        unit_ids(material, "A simulation reports an error bound ≤ 0.02 m."))]}
    assert_failure(generated, material, field="validation")


@pytest.mark.parametrize("zh,en,span", [
    ("延迟为 2.5 Hz。", "The delay is 2.5 Hz.", "delay 2.5\nms"),
    ("误差为 ≥ 0.02 m。", "The error is ≥ 0.02 m.", "The error is ≤ 0.02 m"),
    ("有符号偏移为 +0.03 m。", "The signed offset is +0.03 m.", "the signed offset is −0.03 m"),
    ("负载为 0.5 ms。", "The load is 0.5 ms.", "load 0.5 kg"),
    ("负载为 0.5 g。", "The load is 0.5 g.", "load 0.5 kg"),
    ("延迟为 25 ms。", "The delay is 25 ms.", "delay 2.5\nms"),
])
def test_claim_cannot_change_source_units_inequality_sign_or_decimal(zh, en, span):
    material = part()
    generated = output(material)
    generated["content"]["sections"]["validation"] = {"status": "supported", "claims": [
        claim(zh, en, unit_ids(material, span))]}
    assert_failure(generated, material, field="validation")


@pytest.mark.parametrize("zh,en", [
    ("控制器采用 2 GPU 工作进程。", "The controller uses 8 GPU workers."),
    ("控制器采用 8 GPU 工作进程。", "The controller uses 2 GPU workers."),
    ("控制器采用 2 GPU 工作进程。", "The reference implementation uses 8 CPU workers."),
    ("参考实现使用 8 CPU 工作进程。", "The controller uses 2 GPU workers."),
])
def test_bilingual_claims_cannot_disagree_even_if_another_source_has_the_number(zh, en):
    material = part()
    generated = output(material)
    generated["content"]["sections"]["method"]["claims"][0] = claim(
        zh, en, [unit["id"] for unit in material["source_units"]])
    assert_failure(generated, material)


@pytest.mark.parametrize("language", ["zh", "en"])
def test_wrong_language_error_identifies_specific_field_and_claim(language):
    material = part()
    generated = output(material)
    generated["content"]["sections"]["method"]["claims"] *= 2
    generated["content"]["sections"]["method"]["claims"][1] = deepcopy(generated["content"]["sections"]["method"]["claims"][1])
    generated["content"]["sections"]["method"]["claims"][1]["text_" + language] = METHOD_EN if language == "zh" else METHOD_ZH
    error = assert_failure(generated, material, index=1, code="invalid_output_language")
    assert error.detail["language"] == language


def test_diagnose_lists_independent_claim_failures_without_mutation_or_source_leakage(monkeypatch):
    material = part()
    generated = output(material)
    good_ids = unit_ids(material, "The controller uses 2 GPU workers.")
    generated["content"]["sections"]["method"]["claims"] += [
        claim("控制器采用 2 GPU 工作进程。", METHOD_EN, ["unknown-source-id"]),
        claim("控制器采用 99 GPU 工作进程。", "The controller uses 99 GPU workers.", good_ids),
    ]
    generated["content"]["conditions"]["hardware"] = {"status": "supported", "claims": [
        claim(METHOD_EN, METHOD_EN, good_ids)]}
    before = deepcopy((generated, material))
    monkeypatch.setattr(service, "generate", lambda *args: pytest.fail("Diagnostics must never call a model"))
    failures = evidence.diagnose(generated["content"], material)
    assert {(item["group"], item["field"], item["claim_index"]) for item in failures} == {
        ("sections", "method", 1), ("sections", "method", 2), ("conditions", "hardware", 0)}
    assert all(item["reason"] for item in failures)
    assert all(set(item) <= {"reason", "group", "field", "claim_index", "language"} for item in failures)
    assert METHOD_EN not in json.dumps(failures) and good_ids[0] not in json.dumps(failures)
    assert (generated, material) == before


def test_compound_degree_of_freedom_is_supported_without_becoming_an_angle():
    material = part(full_material([{"id": "mechanism", "label": "Mechanism",
        "text": "The mechanism has three-degree-of-freedom actuation."}]))
    generated = {"content": raw_content(), "usage": {}}
    generated["content"]["sections"]["method"] = {"status": "supported", "claims": [claim(
        "该机构具有 3 自由度。", "The mechanism has 3 degrees of freedom.",
        [unit["id"] for unit in material["source_units"]])]}
    validated = service.validate_bilingual_output(generated, material)
    assert "three-degree-of-freedom" in validated["zh"]["sections"]["method"]["evidence"][0]["quote"]
    generated["content"]["sections"]["method"]["claims"][0].update(
        text_zh="该机构的角度为 3°。", text_en="The mechanism has an angle of 3°.")
    assert_failure(generated, material)


@pytest.mark.parametrize("ambiguous", [False, True])
def test_only_an_unambiguous_cited_table_header_can_supply_a_missing_row_unit(ambiguous):
    source = ("Latency (ms)    Frequency (Hz)\nMethod A    2.5    1000\n" if ambiguous else
              "Latency (ms)\nMethod A    2.5\nMethod B    4.0\n")
    material = part(full_material([{"id": "table-latency", "label": "Extracted text table", "text": source}]))
    generated = {"content": raw_content(), "usage": {}}
    generated["content"]["sections"]["validation"] = {"status": "supported", "claims": [claim(
        "方法 A 的延迟为 2.5 ms。", "Method A has latency of 2.5 ms.",
        [unit["id"] for unit in material["source_units"]])]}
    if ambiguous:
        assert_failure(generated, material, field="validation")
    else:
        validated = service.validate_bilingual_output(generated, material)
        assert validated["en"]["sections"]["validation"]["evidence"][0]["quote"] == source


@pytest.mark.parametrize("invalid", ["invented_quote", "populated_unknown", "unsupported_claim_without_ids"])
def test_raw_protocol_cannot_reintroduce_model_quotes_or_populate_unknown_fields(invalid):
    material = part()
    generated = output(material)
    field, index = "method", 0
    if invalid == "invented_quote":
        generated["content"]["sections"]["method"]["claims"][0]["quote"] = "A model-authored citation must never become source text."
    elif invalid == "populated_unknown":
        generated["content"]["sections"]["method"]["status"] = "not_reported"
        index = None  # The contradiction belongs to the whole field schema.
    else:
        generated["content"]["sections"]["method"]["claims"][0]["source_ids"] = []
    assert_failure(generated, material, field=field, index=index)


class Response:
    headers = {"Content-Type": "application/json"}
    def __init__(self, content, finish_reason="stop"):
        self.content, self.finish_reason = content, finish_reason
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def read(self, maximum):
        return json.dumps({"choices": [{"finish_reason": self.finish_reason,
            "message": {"content": json.dumps(self.content, ensure_ascii=False)}}],
            "usage": {"prompt_tokens": 90, "completion_tokens": 30}}).encode()


@pytest.mark.parametrize("token_parameter", ["max_tokens", "max_completion_tokens"])
def test_uncapped_protocol_payload_sends_source_units_once_without_requested_quotations(settings, monkeypatch, token_parameter):
    material = part()
    request_material = evidence.request_material(material)
    requests = []
    class Opener:
        def open(self, request, timeout):
            requests.append(json.loads(request.data))
            return Response(output(material)["content"])
    monkeypatch.setenv("ANALYSIS_OUTPUT_TOKEN_PARAMETER", token_parameter)
    monkeypatch.setattr(provider, "build_opener", lambda *args: Opener())
    result = provider.generate(settings, request_material, "zh")
    assert len(requests) == 1
    payload = requests[0]
    assert "max_tokens" not in payload and "max_completion_tokens" not in payload
    sent = json.loads(payload["messages"][1]["content"])
    assert {key: value for key, value in sent.items() if key not in {"source_navigation_version", "source_outline"}} == request_material
    assert sent["source_navigation_version"] == "source-navigation-v1"
    assert all(set(entry) == {"label", "first_source_id", "last_source_id"} for entry in sent["source_outline"])
    assert all(unit["text"] not in json.dumps(sent["source_outline"]) for unit in sent["source_units"])
    assert "blocks" not in request_material and request_material["source_units"] == material["source_units"]
    assert result["content"] == output(material)["content"]
    assert set(service.validate_bilingual_output(result, material)) == {"zh", "en"}


def install_paper(settings):
    database.initialize(settings)
    identity.initialize(settings.database_path)
    source_service.initialize(settings.database_path)
    scheduler.initialize(settings.database_path)
    enrichment.initialize(settings.database_path)
    service.initialize(settings.database_path)
    materials.initialize(settings.database_path)
    automatic.initialize(settings.database_path)
    paper = base_paper(PAPER_ID, TITLE, "2026-11-20", "arXiv", f"https://arxiv.org/abs/{PAPER_ID}")
    paper.update(arxiv_id=PAPER_ID, source_version=PAPER_ID + "v1", abstract=ABSTRACT,
                 abstract_is_excerpt=False, authors=["Fixture Author"], author_list_complete=True,
                 pdf_url=f"https://arxiv.org/pdf/{PAPER_ID}v1", bibliography_only=False)
    with connect(settings.database_path) as db:
        db.execute("UPDATE papers SET data=json_set(data,'$.abstract','')")
        db.execute("INSERT INTO papers VALUES(?,?)", (PAPER_ID, json.dumps(paper)))
    return paper


def dump(path):
    with connect(path) as db:
        return "\n".join(db.iterdump())


def rows(path, table):
    with connect(path) as db:
        return [dict(row) for row in db.execute("SELECT * FROM " + table + " ORDER BY rowid")]


def test_insufficient_full_text_falls_back_to_complete_abstract_with_full_source_coverage(settings):
    paper = install_paper(settings)
    def transport(config, url, kind):
        if kind == "html":
            return {"body": f"<article><h1>{TITLE}</h1><h2>Abstract</h2><p>{ABSTRACT}</p></article>".encode(),
                    "content_type": "text/html"}
        raise materials.MaterialError("not_full_text")
    selected = materials.prepare(settings, paper, fetch_transport=transport)
    assert selected["scope"] == selected["metadata"]["coverage"] == "abstract"
    assert selected["metadata"]["format"] == "abstract" and selected["metadata"]["fallback_reason"]
    assert selected["metadata"]["source_url"] == paper["url"]
    assert selected["blocks"][0]["text"] == ABSTRACT and selected["abstract_is_excerpt"] is False
    prepared = part(selected)
    assert_complete_coverage(selected, prepared["source_units"])
    assert "".join(unit["text"] for unit in prepared["source_units"]) == ABSTRACT
    assert all("page" not in unit for unit in prepared["source_units"])
    before = dump(settings.database_path)
    assert materials.select(settings, paper) == selected and dump(settings.database_path) == before


@pytest.mark.parametrize("invalid", ["missing", "excerpt"])
def test_failed_body_with_missing_or_excerpt_abstract_cannot_be_presented_as_complete_material(settings, invalid):
    paper = install_paper(settings)
    paper.update(abstract="" if invalid == "missing" else ABSTRACT, abstract_is_excerpt=invalid == "excerpt")
    def transport(*args):
        raise materials.MaterialError("not_full_text")
    with pytest.raises(HTTPException) as caught:
        materials.prepare(settings, paper, fetch_transport=transport)
    assert caught.value.status_code == 422 and caught.value.detail["code"] == "material_unavailable"
    with pytest.raises(HTTPException):
        materials.select(settings, paper)
    assert rows(settings.database_path, "paper_analysis_jobs") == []
    assert rows(settings.database_path, "analysis_call_reservations") == []


def public_fixture(settings, monkeypatch):
    install_paper(settings)
    frozen = full_material()
    def select(config, paper):
        if paper["id"] != PAPER_ID:
            raise HTTPException(422, detail={"code": "material_unavailable"})
        return deepcopy(frozen)
    monkeypatch.setattr(materials, "select", select)
    monkeypatch.setattr(materials, "preparation_due", lambda *args: False)
    monkeypatch.setattr(materials, "prepare", lambda *args: pytest.fail("No acquisition in cache tests"))
    return frozen


def test_guest_reading_handler_projects_one_bilingual_generation_without_calls_or_database_writes(settings, monkeypatch):
    original = public_fixture(settings, monkeypatch)
    calls = []
    def generate(config, material, language):
        calls.append((deepcopy(material), language))
        assert "blocks" not in material and material["evidence_protocol"] == "source-ids-v1"
        # Build the offline answer from the request IDs, not hidden source copies.
        content = raw_content()
        source_ids = [unit["id"] for unit in material["source_units"] if "2 GPU workers" in unit["text"]]
        content["sections"]["method"] = {"status": "supported", "claims": [claim(METHOD_ZH, METHOD_EN, source_ids)]}
        return {"content": content, "usage": {"input_tokens": 90, "output_tokens": 30}}
    monkeypatch.setattr(service, "generate", generate)
    processed = automatic.process_batch(settings)
    jobs = rows(settings.database_path, "paper_analysis_jobs")
    assert len(processed) == len(calls) == len(jobs) == 1 and jobs[0]["status"] == "completed"
    assert calls[0][1] == jobs[0]["language"] == "zh"
    assert_complete_coverage(original, calls[0][0]["source_units"])
    assert len(rows(settings.database_path, "analysis_call_reservations")) == 1
    before = dump(settings.database_path)
    monkeypatch.setattr(service, "generate", lambda *args: pytest.fail("GET must never call the model"))
    monkeypatch.setattr(automatic, "enqueue_due", lambda *args: pytest.fail("GET must never enqueue analysis"))
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(settings=settings)))
    for language, text in (("zh", METHOD_ZH), ("en", METHOD_EN), ("zh", METHOD_ZH), ("en", METHOD_EN)):
        value = routes.reading(PAPER_ID, request, language=language)
        assert value["status"] == "completed" and value["analysis"]["id"] == jobs[0]["id"]
        assert value["analysis"]["language"] == language
        result = value["analysis"]["result"]
        assert result["sections"]["method"]["text"] == text
        assert result["sections"]["method"]["fragments"][0]["text"] == text
        assert result["material_blocks"] == original["blocks"]
    assert dump(settings.database_path) == before and len(calls) == 1


def test_public_failure_preserves_safe_field_and_claim_diagnostics_without_response_text(settings, monkeypatch):
    public_fixture(settings, monkeypatch)
    calls = []
    secret_marker = "MODEL-RAW-RESPONSE-MUST-STAY-PRIVATE"
    def generate(config, material, language):
        calls.append(1)
        content = raw_content()
        ids = [unit["id"] for unit in material["source_units"] if "2 GPU workers" in unit["text"]]
        content["sections"]["method"] = {"status": "supported", "claims": [
            claim(METHOD_ZH, METHOD_EN, ids),
            claim("这段诊断不应泄漏。", secret_marker, ["unknown-source-id"])]}
        return {"content": content, "usage": {}}
    monkeypatch.setattr(service, "generate", generate)
    automatic.process_batch(settings)
    value = automatic.reading_status(settings, PAPER_ID, "zh")
    assert value["status"] == "failed" and len(calls) == 1
    job = value["analysis"]
    assert job["result"] is None and job["error_code"] == "invalid_model_output"
    assert job["failure_detail"]["group"] == "sections" and job["failure_detail"]["field"] == "method"
    assert job["failure_detail"]["claim_index"] == 1 and job["failure_reason"]
    assert secret_marker not in json.dumps(value) and settings.analysis_api_key not in json.dumps(value)
    assert automatic.process_batch(settings) == [] and len(calls) == 1


@pytest.mark.parametrize("source,zh,en", [
    ("The measured delay is approximately 2.5 ms.", "作者报告测得的延迟约 2.5 ms。",
     "The measured delay is about 2.5 ms."),
    ("The measured delay is approximately 2.5 ms.", "作者报告测得的延迟约为 2.5 ms。",
     "The measured delay is roughly 2.5 ms."),
    ("The measured delay is about 2.5 ms.", "作者报告测得的延迟大约 2.5 ms。",
     "The measured delay is approximately 2.5 ms."),
    ("The measured delay is below 4 ms.", "作者报告测得的延迟低于 4 ms。",
     "The measured delay is under 4 ms."),
    ("The measured delay is under 4 ms.", "作者报告测得的延迟小于 4 ms。",
     "The measured delay is below 4 ms."),
    ("The measured delay is <= 4 ms.", "作者报告测得的延迟不超过 4 ms。",
     "The measured delay is no more than 4 ms."),
    ("The measured delay is no more than 4 ms.", "作者报告测得的延迟至多 4 ms。",
     "The measured delay is at most 4 ms."),
])
def test_equivalent_bilingual_comparison_words_preserve_original_claim_and_quote(source, zh, en):
    material = part(full_material([{"id": "reported-delay", "label": "Reported measurements", "text": source}]))
    generated = {"content": raw_content(), "usage": {}}
    generated["content"]["sections"]["validation"] = {"status": "supported", "claims": [
        claim(zh, en, [unit["id"] for unit in material["source_units"]])]}
    before = deepcopy((generated, material))
    validated = service.validate_bilingual_output(generated, material)
    for language, text in (("zh", zh), ("en", en)):
        field = validated[language]["sections"]["validation"]
        assert field["text"] == text and field["fragments"][0]["text"] == text
        assert field["evidence"][0]["quote"] == source
    assert (generated, material) == before


@pytest.mark.parametrize("source,zh,en,language", [
    ("The measured delay is approximately 2.5 ms.", "作者报告测得的延迟为 2.5 ms。",
     "The measured delay is 2.5 ms.", "zh"),
    ("The measured delay is approximately 2.5 ms.", "作者报告测得的延迟约 2.5 ms。",
     "The measured delay is 2.5 ms.", "en"),
    ("The measured delay is 2.5 ms.", "作者报告测得的延迟约为 2.5 ms。",
     "The measured delay is 2.5 ms.", "zh"),
    ("The measured delay is below 4 ms.", "作者报告测得的延迟大于等于 4 ms。",
     "The measured delay is at least 4 ms.", "zh"),
    ("The measured delay is under 4 ms.", "作者报告测得的延迟低于 4 ms。",
     "The measured delay is greater than or equal to 4 ms.", "en"),
    ("The measured delay is < 4 ms.", "作者报告测得的延迟不超过 4 ms。",
     "The measured delay is no more than 4 ms.", "zh"),
    ("The measured delay is no more than 4 ms.", "作者报告测得的延迟为 4 ms。",
     "The measured delay is 4 ms.", "zh"),
])
def test_comparison_rewording_cannot_remove_approximation_or_change_the_bound(source, zh, en, language):
    material = part(full_material([{"id": "reported-bound", "label": "Reported measurements", "text": source}]))
    generated = {"content": raw_content(), "usage": {}}
    generated["content"]["sections"]["validation"] = {"status": "supported", "claims": [
        claim(zh, en, [unit["id"] for unit in material["source_units"]])]}
    error = assert_failure(generated, material, field="validation")
    assert error.detail["reason"] == "unsupported_comparison" and error.detail["language"] == language


@pytest.mark.parametrize("source,zh,en", [
    ("The evaluation covers six workloads.", "作者评估了六种工作负载。",
     "The evaluation covers 6 workloads."),
    ("The evaluation repeats each experiment nineteen times.", "作者将每项实验重复十九次。",
     "The evaluation repeats each experiment 19 times."),
    ("The evaluation compares six methods over nineteen runs.", "作者比较六种方法并进行了十九次运行。",
     "The evaluation compares 6 methods over 19 runs."),
])
def test_common_chinese_quantity_words_match_the_sources_english_counts(source, zh, en):
    material = part(full_material([{"id": "evaluation-counts", "label": "Evaluation", "text": source}]))
    generated = {"content": raw_content(), "usage": {}}
    generated["content"]["sections"]["validation"] = {"status": "supported", "claims": [
        claim(zh, en, [unit["id"] for unit in material["source_units"]])]}
    validated = service.validate_bilingual_output(generated, material)
    assert validated["zh"]["sections"]["validation"]["text"] == zh
    assert validated["en"]["sections"]["validation"]["text"] == en
    assert validated["zh"]["sections"]["validation"]["evidence"][0]["quote"] == source


@pytest.mark.parametrize("zh,en", [
    ("作者评估了七种工作负载并进行了十九次运行。", "The evaluation covers 7 workloads over 19 runs."),
    ("作者评估了六种工作负载并进行了九次运行。", "The evaluation covers 6 workloads over 9 runs."),
])
def test_chinese_quantity_words_cannot_hide_changed_counts(zh, en):
    material = part(full_material([{"id": "evaluation-counts", "label": "Evaluation",
        "text": "The evaluation covers six workloads over nineteen runs."}]))
    generated = {"content": raw_content(), "usage": {}}
    generated["content"]["sections"]["validation"] = {"status": "supported", "claims": [
        claim(zh, en, [unit["id"] for unit in material["source_units"]])]}
    error = assert_failure(generated, material, field="validation")
    assert error.detail["reason"] == "unsupported_number" and error.detail["language"] == "zh"


def test_latex_percent_has_the_same_value_unit_and_bound_without_changing_source():
    source = r"Orientation less than 20^{\circ}; displacement less than 10\%; error less than 5\%."
    assert evidence.numerical_facts(source) == evidence.numerical_facts("Orientation <20°; displacement <10%; error <5%.")
    evidence._check_facts("误差小于5%。", source, {})
    assert r"10\%" in source
    with pytest.raises(evidence.EvidenceError, match="invalid_model_output"):
        evidence._check_facts("误差不超过5%。", source, {})
    with pytest.raises(evidence.EvidenceError, match="invalid_model_output"):
        evidence._check_facts("误差小于5 ms。", source, {})
