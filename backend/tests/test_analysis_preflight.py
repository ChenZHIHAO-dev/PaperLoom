"""Read-only diagnosis uses frozen public text and never calls a provider."""

import hashlib
import json
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.analysis import automatic, evidence, materials, preflight, provider, service
from app.db import connect
from test_analysis_automatic import PAPER_ID, app, settings, offline, rows
from test_analysis_fulltext import cached


PRIVATE_NOTE = "PRIVATE-LIBRARY-AND-REVIEW-NOTE"
PRIVATE_THINKING = "PRIVATE-PROVIDER-THINKING-MUST-NOT-BE-EXPORTED"


@pytest.fixture(autouse=True)
def no_network_or_model(monkeypatch):
    monkeypatch.setattr(provider, "build_opener", lambda *args: pytest.fail("Preflight cannot open model transport"))
    monkeypatch.setattr(materials, "fetch_transport", lambda *args: pytest.fail("Preflight cannot download"))
    monkeypatch.setattr(service, "generate", lambda *args: pytest.fail("Preflight cannot generate"))


def dump(path):
    with connect(path) as db:
        return "\n".join(db.iterdump())


def source_material(scope="full_text"):
    if scope == "full_text":
        blocks = [{"id": f"pdf-page-{page}", "label": f"PDF page {page}", "page": page,
            "url": f"https://arxiv.org/pdf/{PAPER_ID}v1#page={page}",
            "text": text + " Exact original context, including whitespace.\n" * 45}
            for page, text in ((7, "2 Methods\nThe controller uses 2 GPU workers.\nUpdates occur at 1000\nHz.\n"),
                               (8, "3 Evaluation\nThe reported delay is 4 ms, with load 0.5 kg.\n"))]
    else:
        blocks = [{"id": "abstract-1", "label": "Complete acquired abstract",
                   "text": "The controller uses 2 GPU workers. The reported delay is 4 ms."}]
    return {"title": "Synthetic preflight fixture", "authors": ["Fixture Author"], "scope": scope,
        "blocks": blocks, "paper_version": PAPER_ID + "v1", "abstract_is_excerpt": scope == "excerpt",
        "source_hash": hashlib.sha256(json.dumps(blocks, sort_keys=True).encode()).hexdigest(),
        "metadata": {"coverage": scope, "format": "pdf" if scope == "full_text" else "abstract",
                     "source_url": f"https://arxiv.org/pdf/{PAPER_ID}v1" if scope == "full_text" else f"https://arxiv.org/abs/{PAPER_ID}",
                     "parser_version": "fixture-preflight-v1",
                     "fallback_reason": None if scope == "full_text" else "access_denied"}}


def install(app, monkeypatch, *, scope="full_text", with_job=True):
    config = replace(app.state.settings, analysis_enabled=False, analysis_bilingual=True,
                     analysis_max_chars=None, analysis_max_output_tokens=None)
    frozen = cached(monkeypatch, source_material(scope))
    monkeypatch.setattr(materials, "prepare", lambda *args: pytest.fail("Preflight cannot prepare sources"))
    job_id = "fixture-preflight-public-job" if with_job else None
    content = {group: {field: {"status": "not_reported", "claims": []} for field in fields}
               for group, fields in evidence.FIELDS.items()}
    part = evidence.prepare_parts(frozen)[0]
    content["sections"]["method"] = {"status": "supported", "claims": [{
        "text_zh": "控制器采用 2 GPU 工作进程。", "text_en": "The controller uses 2 GPU workers.",
        "source_ids": ["unknown-source-id"]}]}
    if with_job:
        data = {"language": "zh", "material_scope": scope, "material_metadata": frozen["metadata"],
                "chunk_progress": {"completed": 0, "total": 1}}
        request = evidence.request_material(part)
        request["review_note"] = PRIVATE_NOTE
        response = {"content": content, "usage": {"input_tokens": 70, "output_tokens": 30},
                    "raw_response": {"content": json.dumps(content), "finish_reason": "stop",
                                     "reasoning_content": PRIVATE_THINKING}}
        with connect(config.database_path) as db:
            now = service.stamp()
            db.execute("INSERT INTO paper_analysis_jobs VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                       (job_id, PAPER_ID, "zh", "fixture-preflight-cache", "failed", json.dumps(data),
                        json.dumps(frozen), automatic.encoded(automatic.policy_for(config, "zh")), now, now, None, "invalid_model_output"))
            db.execute("INSERT INTO paper_analysis_parts VALUES(?,?,?,?,?,?,?)",
                       (job_id, 0, "failed", json.dumps(part), None, "invalid_model_output", now))
            db.execute("INSERT INTO paper_analysis_attempts VALUES(?,?,?,?,?,?,?,?,?)",
                       (job_id, 0, 0, json.dumps(request), json.dumps(response), "[]", "failed", now, now))
            assert service.reserve_call(db, config, "public", job_id, start=True)
            service.finish_call(db, "public", job_id, "0", "failed")
    with connect(config.database_path) as db:
        user_id = db.execute("SELECT id FROM users ORDER BY id LIMIT 1").fetchone()[0]
        db.execute("INSERT INTO library VALUES(?,?,?,?,?)", (user_id, PAPER_ID, 1, PRIVATE_NOTE, 12345))
        db.execute("INSERT INTO analysis_jobs VALUES(?,?,?,?,?,?,?,?,?,?)",
                   ("private-preflight-excerpt", user_id, PAPER_ID, "private-cache", "completed",
                    json.dumps({"scope": "excerpt", "excerpt": PRIVATE_NOTE}), service.stamp(), service.stamp(),
                    json.dumps({"private_result": PRIVATE_NOTE}), None))
    # A read-only diagnostic must not even attempt a new reservation.
    monkeypatch.setattr(service, "reserve_call", lambda *args, **kwargs: pytest.fail("Preflight cannot reserve budget"))
    return SimpleNamespace(config=config, material=frozen, part=part, content=content, job_id=job_id)


@pytest.fixture
def probe(app, monkeypatch):
    return install(app, monkeypatch)


def assert_private_values_absent(package, config):
    serialized = json.dumps(package, ensure_ascii=False)
    for value in (PRIVATE_NOTE, PRIVATE_THINKING, config.analysis_api_key, config.analysis_api_base_url):
        assert value not in serialized


def assert_all_characters_covered(material, units):
    assert len({unit["id"] for unit in units}) == len(units)
    for block in material["blocks"]:
        selected = sorted((unit for unit in units if unit["block_id"] == block["id"]), key=lambda unit: unit["start"])
        cursor = 0
        for unit in selected:
            assert unit["start"] == cursor and unit["end"] > cursor
            assert unit["text"] == block["text"][unit["start"]:unit["end"]]
            if "page" in block:
                assert unit["page"] == block["page"] and unit["url"] == block["url"]
            cursor = unit["end"]
        assert cursor == len(block["text"])
        assert "".join(unit["text"] for unit in selected) == block["text"]


def test_inspect_is_read_only_and_contains_every_frozen_source_character_without_private_data(probe):
    before = dump(probe.config.database_path)
    package = preflight.inspect(probe.config, PAPER_ID, probe.job_id)
    assert dump(probe.config.database_path) == before
    assert package["draft"] == probe.content and package["job_id"] == probe.job_id
    assert package["summary"]["model_calls"] == 0
    assert package["material"]["classification"] == "full_text"
    assert package["material"]["complete_coverage"] and package["material"]["single_part"]
    assert package["material"]["characters"] == sum(len(block["text"]) for block in probe.material["blocks"])
    assert_all_characters_covered(probe.material, package["source_units"])
    assert_private_values_absent(package, probe.config)
    assert package["policy"]["initial_calls_max"] == package["policy"]["repair_calls_max"] == 1
    assert package["policy"]["semantic_verification"] is False
    assert package["policy"]["max_calls_semantics"] == "shared_utc_day_limit"
    claim = package["claims"][0]
    original = probe.content["sections"]["method"]["claims"][0]
    assert claim["text_zh"] == original["text_zh"] and claim["text_en"] == original["text_en"]
    assert claim["unknown_source_ids"] == ["unknown-source-id"]
    assert not any(key in claim for key in ("semantic_verified", "scientifically_correct", "review_note", "conclusion"))


def test_not_sent_guard_is_reported_without_being_counted_or_changing_repair_allowance(probe):
    with connect(probe.config.database_path) as db:
        db.execute("INSERT INTO paper_analysis_attempts VALUES(?,?,?,?,?,?,?,?,?)",
                   (probe.job_id, 0, -1, "{}", None, "[]", "not_sent", service.stamp(), service.stamp()))
    before = dump(probe.config.database_path)
    report = preflight.inspect(probe.config, PAPER_ID, probe.job_id)
    assert report["summary"]["charged_attempts"] == 1
    assert report["policy"]["repair_calls_used"] == 0 and report["policy"]["repair_calls_remaining"] == 1
    assert any(attempt["status"] == "not_sent" for attempt in report["attempts"])
    assert dump(probe.config.database_path) == before


@pytest.mark.parametrize("status", ["failed", "interrupted", "completed"])
def test_a_used_repair_has_no_remaining_allowance_even_on_a_later_day(probe, status):
    source_id = probe.part["source_units"][0]["id"]
    corrected = deepcopy(probe.content["sections"]["method"]["claims"][0])
    corrected["source_ids"] = [source_id]
    target = {"group": "sections", "field": "method", "claim_index": 0}
    request = evidence.request_material(probe.part)
    request["repair_targets"] = [target]
    response = {"content": {"repairs": [{**target, "claim": corrected}]}, "usage": {"input_tokens": 10, "output_tokens": 10}}
    with connect(probe.config.database_path) as db:
        db.execute("INSERT INTO paper_analysis_attempts VALUES(?,?,?,?,?,?,?,?,?)",
                   (probe.job_id, 0, 1, json.dumps(request), json.dumps(response), "[]", status,
                    "2000-01-01T00:00:00+00:00", "2000-01-01T00:00:00+00:00"))
    before = dump(probe.config.database_path)
    package = preflight.inspect(probe.config, PAPER_ID, probe.job_id)
    assert package["policy"]["repair_calls_used"] == 1 and package["policy"]["repair_calls_remaining"] == 0
    assert package["summary"]["charged_attempts"] == 2
    assert package["draft"]["sections"]["method"]["claims"][0] == corrected
    assert dump(probe.config.database_path) == before


def test_complete_abstract_diagnostics_never_claim_full_body_or_invent_pdf_pages(app, monkeypatch):
    probe = install(app, monkeypatch, scope="abstract", with_job=False)
    before = dump(probe.config.database_path)
    package = preflight.inspect(probe.config, PAPER_ID)
    assert package["material"]["classification"] == "complete_abstract"
    assert package["material"]["scope"] == package["material"]["metadata"]["coverage"] == "abstract"
    assert package["draft"] is None and package["claims"] == package["diagnostics"] == []
    assert_all_characters_covered(probe.material, package["source_units"])
    assert all("page" not in unit for unit in package["source_units"])
    assert dump(probe.config.database_path) == before


@pytest.mark.parametrize("invalid", ["excerpt", "missing"])
def test_unreliable_or_missing_material_is_classified_and_refused_without_creating_a_job(app, monkeypatch, invalid):
    probe = install(app, monkeypatch, scope="excerpt" if invalid == "excerpt" else "abstract", with_job=False)
    if invalid == "missing":
        def missing(*args):
            raise HTTPException(422, detail={"code": "material_unavailable"})
        monkeypatch.setattr(materials, "select", missing)
    before = dump(probe.config.database_path)
    package = preflight.inspect(probe.config, PAPER_ID)
    assert package["material"]["classification"] == ("excerpt" if invalid == "excerpt" else "unavailable")
    assert package["summary"]["ready_for_initial_call"] is False
    assert package["summary"]["blocked_reason"] == ("excerpt_not_allowed" if invalid == "excerpt" else "material_unavailable")
    assert package["source_units"] == [] and package["draft"] is None
    assert rows(probe.config.database_path) == [] and dump(probe.config.database_path) == before


@pytest.mark.parametrize("invalid", ["missing", "invalid_json", "unfinished_json", "finish_length"])
def test_missing_or_incomplete_provider_response_cannot_be_presented_as_a_repairable_draft(probe, invalid):
    with connect(probe.config.database_path) as db:
        if invalid == "missing":
            response = None
        elif invalid == "invalid_json":
            response = "{invalid-json"
        elif invalid == "unfinished_json":
            response = json.dumps({"raw_response": {"content": '{"sections":', "finish_reason": "stop"}})
        else:
            response = json.dumps({"content": probe.content, "raw_response": {"content": json.dumps(probe.content), "finish_reason": "length"}})
        db.execute("UPDATE paper_analysis_attempts SET response=? WHERE job_id=?", (response, probe.job_id))
    before = dump(probe.config.database_path)
    with pytest.raises(preflight.PreflightError) as caught:
        preflight.inspect(probe.config, PAPER_ID, probe.job_id)
    assert isinstance(caught.value.code, str) and caught.value.code
    assert PRIVATE_THINKING not in str(caught.value) and probe.config.analysis_api_key not in str(caught.value)
    assert dump(probe.config.database_path) == before


def test_default_cli_prints_only_the_safe_summary_without_exporting_source_or_claims(probe, monkeypatch, capsys):
    before = dump(probe.config.database_path)
    expected = preflight.inspect(probe.config, PAPER_ID, probe.job_id)["summary"]
    monkeypatch.setattr(preflight, "get_settings", lambda: probe.config)
    monkeypatch.setattr("sys.argv", ["preflight", "--paper", PAPER_ID, "--job", probe.job_id])
    assert preflight.main() == 0
    output = json.loads(capsys.readouterr().out)
    assert output == expected
    assert "source_units" not in output and "draft" not in output and "claims" not in output
    assert_private_values_absent(output, probe.config)
    assert dump(probe.config.database_path) == before


def test_full_diagnostic_export_requires_explicit_new_path_and_never_overwrites_it(probe, monkeypatch, tmp_path, capsys):
    target = tmp_path / "explicit-preflight.json"
    monkeypatch.setattr(preflight, "get_settings", lambda: probe.config)
    monkeypatch.setattr("sys.argv", ["preflight", "--paper", PAPER_ID, "--job", probe.job_id, "--output", str(target)])
    before = dump(probe.config.database_path)
    assert preflight.main() == 0
    capsys.readouterr()
    original = target.read_bytes()
    package = json.loads(original)
    assert_all_characters_covered(probe.material, package["source_units"])
    assert_private_values_absent(package, probe.config)
    assert preflight.main() != 0
    capsys.readouterr()
    assert target.read_bytes() == original and dump(probe.config.database_path) == before


def test_completed_unreviewed_reading_requires_explicit_targets_before_its_single_repair(probe):
    corrected = deepcopy(probe.content)
    corrected["sections"]["method"]["claims"][0]["source_ids"] = [probe.part["source_units"][0]["id"]]
    localized = evidence.resolve_claims(corrected, probe.part)
    saved = {"content": localized["zh"], "localized_content": localized, "material": probe.part,
             "usage": {"input_tokens": 70, "output_tokens": 30}}
    result = service.combine_parts([saved])
    with connect(probe.config.database_path) as db:
        response = json.loads(db.execute("SELECT response FROM paper_analysis_attempts WHERE job_id=?", (probe.job_id,)).fetchone()[0])
        response["content"] = corrected
        response["raw_response"]["content"] = json.dumps(corrected)
        db.execute("UPDATE paper_analysis_attempts SET status='completed',response=? WHERE job_id=?",
                   (json.dumps(response), probe.job_id))
        db.execute("UPDATE paper_analysis_parts SET status='completed',result=?,error_code=NULL WHERE job_id=?",
                   (json.dumps(saved), probe.job_id))
        db.execute("UPDATE paper_analysis_jobs SET status='completed',result=?,error_code=NULL WHERE id=?",
                   (json.dumps(result), probe.job_id))
    before = dump(probe.config.database_path)
    package = preflight.inspect(probe.config, PAPER_ID, probe.job_id)
    summary, policy = package["summary"], package["policy"]
    assert summary["blocked_reason"] == "explicit_review_targets_required" and summary["ready_for_repair"] is False
    assert summary["repair_requires_explicit_review_targets"] is True
    assert summary["repair_available_with_review_targets"] is True
    assert policy["repair_requires_explicit_review_targets"] is True
    assert policy["repair_calls_used"] == 0 and policy["repair_calls_remaining"] == 1
    assert dump(probe.config.database_path) == before


def test_published_source_review_is_never_advertised_as_available_for_another_repair(probe):
    from app.analysis import review
    draft = review.draft(probe.config, PAPER_ID, probe.job_id)
    document = {"expected_digest": draft["digest"], "paper_version": draft["paper_version"],
        "source_hash": draft["source_hash"], "summary": "Explicit offline source correction.", "changes": [{
            "group": "sections", "field": "method", "claim_index": 0, "note": PRIVATE_NOTE,
            "source_ids": [probe.part["source_units"][0]["id"]]}]}
    review.publish(probe.config, PAPER_ID, probe.job_id, document, apply=True)
    before = dump(probe.config.database_path)
    package = preflight.inspect(probe.config, PAPER_ID, probe.job_id)
    summary, policy = package["summary"], package["policy"]
    assert summary["blocked_reason"] == "source_reviewed_result" and summary["ready_for_repair"] is False
    assert summary["repair_requires_explicit_review_targets"] is False
    assert summary["repair_available_with_review_targets"] is False
    assert policy["repair_requires_explicit_review_targets"] is False
    assert policy["repair_calls_used"] == 0  # Unspent allowance does not permit replacing a source review.
    assert dump(probe.config.database_path) == before
    assert_private_values_absent(package, probe.config)
