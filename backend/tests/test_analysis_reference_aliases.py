"""Declared reference aliases never rewrite source text or reopen paid failures."""

import hashlib
import json
from copy import deepcopy
from dataclasses import replace

import pytest

from app.analysis import automatic, evidence, materials, provider, runtime, service, smoke, source_references
from app.db import connect
from test_analysis_automatic import PAPER_ID, app, settings, offline, rows
from test_analysis_api_pipeline import api_app, config, dump, public_material, rich_content, reviewed_content, offline_model


@pytest.fixture(autouse=True)
def deny_transport(monkeypatch):
    for key in ("ANALYSIS_THINKING", "ANALYSIS_JSON_MODE", "ANALYSIS_OUTPUT_TOKEN_PARAMETER", "ANALYSIS_PROXY_URL"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(provider, "build_opener", lambda *args: pytest.fail("No real model transport in alias regression"))
    monkeypatch.setattr(materials, "fetch_transport", lambda *args: pytest.fail("No source network in alias regression"))


def seed_terminal(app, status):
    """Represent an already-sent old task whose part never declared aliases."""
    settings = config(app)
    part = evidence.prepare_parts(app.state.fixture_material)[0]
    assert "reference_form" not in part
    old_policy = deepcopy(automatic.policy_for(settings, "zh"))
    old_policy["prompt"] = "fixture-old-prompt-before-reference-registry"
    old_policy["auto_review"]["rules_sha256"] = "fixture-old-rules-hash"
    old_policy["auto_review"].pop("reference_form", None)
    request = runtime.request(part, "generate")
    initial = rich_content(request)
    final = reviewed_content(request)
    data = {"language": "zh", "material_scope": "full_text", "material_metadata": app.state.fixture_material["metadata"],
            "chunk_progress": {"completed": 1 if status == "completed" else 0, "total": 1},
            "api_progress": {"completed": 2, "total": 2}, "analysis_stage": "completed" if status == "completed" else "quality_review_failed"}
    saved = result = None
    if status == "completed":
        validated = runtime.finalize(final, part)
        saved = {"content": validated["localized"]["zh"], "localized_content": validated["localized"],
                 "material": part, "usage": {"input_tokens": 200, "output_tokens": 100}}
        result = service.combine_parts([saved])
        data["review_status"] = "automated_review_passed"
    else:
        initial["sections"]["method"]["claims"][0]["source_ids"] = ["s-8"]
        final["analysis"]["sections"]["method"]["claims"][0]["source_ids"] = ["s-8"]
    job_id = "old-terminal-" + status
    with connect(settings.database_path) as db:
        now = service.stamp()
        db.execute("INSERT INTO paper_analysis_jobs VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                   (job_id, PAPER_ID, "zh", "old-terminal-cache-" + status, status, json.dumps(data),
                    json.dumps(app.state.fixture_material), automatic.encoded(old_policy), now, now,
                    json.dumps(result) if result else None, None if status == "completed" else "quality_review_failed"))
        db.execute("INSERT INTO paper_analysis_parts VALUES(?,?,?,?,?,?,?)",
                   (job_id, 0, status, json.dumps(part), json.dumps(saved) if saved else None,
                    None if status == "completed" else "quality_review_failed", now))
        for index, content in ((0, initial), (1, final)):
            phase_request = request if index == 0 else runtime.request(part, "review", draft=initial, diagnostics=[])
            response = None if status == "interrupted" and index == 1 else json.dumps({"content": content, "usage": {"input_tokens": 100, "output_tokens": 50}})
            attempt_status = "completed" if index == 0 else status
            db.execute("INSERT INTO paper_analysis_attempts VALUES(?,?,?,?,?,?,?,?,?)",
                       (job_id, 0, index, json.dumps(phase_request), response, "[]", attempt_status, now, now))
            assert service.reserve_call(db, settings, "public", job_id, str(index), start=True)
            service.finish_call(db, "public", job_id, str(index), attempt_status)
    return job_id, part, initial


@pytest.mark.parametrize("status", ["failed", "interrupted", "completed"])
def test_runtime_policy_changes_cannot_reset_terminal_attempts_or_charge_a_third_call(api_app, monkeypatch, status):
    job_id, part, initial = seed_terminal(api_app, status)
    settings = config(api_app)
    before = dump(settings.database_path)
    monkeypatch.setattr(service, "generate", lambda *args: pytest.fail("A terminal task cannot be charged again"))
    assert automatic.process_batch(settings) == []
    report = smoke.run(replace(settings, analysis_enabled=False), PAPER_ID)
    assert report["cache_job"]["id"] == job_id and report["cache_job"]["status"] == status
    assert report["calls_this_run"] == 0
    assert dump(settings.database_path) == before
    stored = json.loads(rows(settings.database_path, "paper_analysis_parts")[0]["material"])
    assert "reference_form" not in stored
    if status != "completed":
        assert any(error["reason"] == "unknown_source_id" for error in runtime.diagnose(initial, part))


@pytest.mark.parametrize("change", ["model", "provider_profile", "material"])
def test_terminal_reuse_still_requires_the_same_model_profile_and_material(api_app, monkeypatch, change):
    seed_terminal(api_app, "failed")
    settings, material = config(api_app), deepcopy(api_app.state.fixture_material)
    if change == "model": settings = replace(settings, analysis_model="a-different-model")
    elif change == "provider_profile": monkeypatch.setenv("ANALYSIS_THINKING", "true")
    else: material["source_hash"] = "different-acquired-material"
    policy = automatic.policy_for(settings, "zh")
    with connect(settings.database_path) as db:
        assert automatic.current_job(db, PAPER_ID, "zh", material, policy) is None


def test_only_a_new_unsent_job_receives_the_frozen_reference_registry(api_app, monkeypatch):
    monkeypatch.setattr(service, "generate", lambda *args: pytest.fail("Enqueue must not issue a model call"))
    settings = config(api_app)
    baseline = deepcopy(api_app.state.fixture_material)
    ids = automatic.enqueue_due(settings)
    assert len(ids) == 1
    part = json.loads(rows(settings.database_path, "paper_analysis_parts")[0]["material"])
    expected = runtime.prepare_part(evidence.prepare_parts(baseline)[0])
    assert part == expected and part["reference_form"] == "block-alias-v1"
    assert rows(settings.database_path, "paper_analysis_attempts") == []
    assert [row["status"] for row in rows(settings.database_path, "analysis_call_reservations")] == ["reserved"]
    assert api_app.state.fixture_material == baseline and "reference_form" not in baseline


def test_rules_upgrade_after_a_paid_draft_cannot_reset_the_two_call_budget(api_app, monkeypatch):
    api_app.state.settings = replace(config(api_app), analysis_daily_requests=1)
    calls = offline_model(monkeypatch)
    settings = config(api_app)
    automatic.process_batch(settings)
    path = settings.database_path
    job = rows(path)[0]
    assert job["status"] == "budget_wait" and [item["phase"] for item in calls] == ["generate"]
    attempts, ledger = rows(path, "paper_analysis_attempts"), rows(path, "analysis_call_reservations")
    upgraded = deepcopy(runtime.policy())
    upgraded["rules_sha256"] = "fixture-upgraded-rules-after-a-paid-draft"
    monkeypatch.setattr(runtime, "policy", lambda: deepcopy(upgraded))
    monkeypatch.setattr(service, "stamp", lambda: "2099-07-01T00:00:01+00:00")
    assert automatic.process_batch(settings) == []
    assert len(rows(path)) == 1 and rows(path)[0]["id"] == job["id"]
    assert rows(path)[0]["status"] == "interrupted"
    assert json.loads(rows(path)[0]["data"])["api_progress"] == {"completed": 1, "total": 2}
    assert rows(path, "paper_analysis_attempts") == attempts and rows(path, "analysis_call_reservations") == ledger
    stopped = dump(path)
    assert automatic.process_batch(settings) == []
    report = smoke.run(replace(settings, analysis_enabled=False), PAPER_ID, max_calls=1)
    assert report["cache_job"]["id"] == job["id"] and report["cache_job"]["status"] == "interrupted"
    assert report["calls_this_run"] == 0 and [item["phase"] for item in calls] == ["generate"]
    assert dump(path) == stopped


def alias_fixture():
    material = public_material()
    material["blocks"] = [{"id": "pdf-page-7", "label": "PDF page 7", "page": 7,
        "url": f"https://arxiv.org/pdf/{PAPER_ID}v1#page=7",
        "text": "The measured delay is 2.5 ms.\n" + "Original source context is retained verbatim. " * 24},
        {"id": "pdf-page-8", "label": "PDF page 8", "page": 8,
         "url": f"https://arxiv.org/pdf/{PAPER_ID}v1#page=8", "text": "The comparison baseline has delay of 8 ms."}]
    material["source_hash"] = hashlib.sha256(json.dumps(material["blocks"], sort_keys=True).encode()).hexdigest()
    legacy = evidence.prepare_parts(material)[0]
    part = runtime.prepare_part(legacy)
    request = runtime.request(part, "generate")
    wire = reviewed_content(request)
    claim = wire["analysis"]["sections"]["method"]["claims"][0]
    claim["text_zh"] += "作者报告的延迟为 2.5 ms。"
    claim["text_en"] += " The authors report delay of 2.5 ms."
    claim["source_ids"] = ["s-1"]
    claim["facts"] = [{"quantity": "reported delay", "value": "2.5", "unit": "ms", "comparison": "=",
        "setting": "not_reported", "variant": "not_reported", "source_ids": ["s-1.1"]}]
    check = next(item for item in wire["review"]["checks"] if item["field"] == "method" and item["claim_index"] == 0)
    check["source_ids"] = ["s-1"]
    return legacy, part, wire


def test_predeclared_short_keys_cover_the_body_once_and_resolve_to_exact_frozen_offsets():
    legacy, part, response = alias_fixture()
    before = deepcopy((legacy, part, response))
    assert part["reference_form"] == "block-alias-v1" and "reference_form" not in legacy
    assert runtime.prepare_part(part) == part
    assert part["source_units"] == legacy["source_units"] and part["blocks"] == legacy["blocks"]
    assert part["source_hash"] == legacy["source_hash"] and part["paper_version"] == legacy["paper_version"]
    for phase in ("generate", "review"):
        wire = runtime.request(part, phase, draft=response["analysis"] if phase == "review" else None)
        expected = runtime.model_material(part)
        assert wire["source_units"] == expected["source_units"] and wire["source_aliases"] == expected["source_aliases"]
        assert "blocks" not in wire and "source_reference_registry" not in wire
        assert "".join(unit["text"] for unit in wire["source_units"]) == "".join(block["text"] for block in part["blocks"])
        assert all(not {"block_id", "start", "end", "canonical_id"} & set(unit) for unit in wire["source_units"])
        assert all(unit["id"].startswith("s-") and "." in unit["id"] for unit in wire["source_units"])
        assert {alias["id"] for alias in wire["source_aliases"]} == {"s-1", "s-2"}
    assert runtime.diagnose(response["analysis"], part) == []
    result = runtime.finalize(response, part)
    canonical = part["source_reference_registry"]["s-1"]
    claim = result["content"]["sections"]["method"]["claims"][0]
    raw_claim = response["analysis"]["sections"]["method"]["claims"][0]
    assert claim["source_ids"] == canonical
    assert claim["facts"][0]["source_ids"] == part["source_reference_registry"]["s-1.1"]
    assert claim["text_zh"] == raw_claim["text_zh"] and claim["text_en"] == raw_claim["text_en"]
    assert {key: value for key, value in claim["facts"][0].items() if key != "source_ids"} == {
        key: value for key, value in raw_claim["facts"][0].items() if key != "source_ids"}
    frozen_units = {unit["id"]: unit for unit in part["source_units"]}
    citations = result["localized"]["zh"]["sections"]["method"]["fragments"][0]["evidence"]
    assert len(citations) == len(canonical) == 2
    for citation in citations:
        unit = frozen_units[citation["source_id"]]
        assert citation["quote"] == unit["text"] and citation["block_id"] == unit["block_id"]
        assert citation["start"] == unit["start"] and citation["end"] == unit["end"]
        assert citation["url"] == unit["url"] and citation["page"] == 7
    assert (legacy, part, response) == before


@pytest.mark.parametrize("invalid", ["missing_marker", "wrong_marker", "missing_alias", "redirected_alias",
    "unknown_canonical", "injected_alias", "duplicated_registry_value", "non_list_registry_value"])
def test_unmarked_or_changed_registries_cannot_authorize_short_references(invalid):
    _, part, response = alias_fixture()
    registry = part["source_reference_registry"]
    if invalid == "missing_marker": part.pop("reference_form")
    elif invalid == "wrong_marker": part["reference_form"] = "unknown-reference-form"
    elif invalid == "missing_alias": registry.pop("s-1.1")
    elif invalid == "redirected_alias": registry["s-1.1"] = registry["s-2.1"]
    elif invalid == "unknown_canonical": registry["s-1.1"] = ["not-in-the-frozen-material"]
    elif invalid == "injected_alias": registry["s-8"] = list(registry["s-1.1"])
    elif invalid == "duplicated_registry_value": registry["s-1"] = registry["s-1.1"] * 2
    else: registry["s-1"] = registry["s-1.1"][0]
    before = deepcopy(response)
    assert runtime.diagnose(response["analysis"], part)
    with pytest.raises(evidence.EvidenceError):
        runtime.finalize(response, part)
    assert response == before


def test_a_genuinely_legacy_unmarked_part_still_rejects_short_keys_without_retrofit():
    legacy, _, response = alias_fixture()
    before = deepcopy((legacy, response))
    assert any(error["reason"] == "unknown_source_id" for error in runtime.diagnose(response["analysis"], legacy))
    with pytest.raises(evidence.EvidenceError):
        runtime.finalize(response, legacy)
    assert (legacy, response) == before


@pytest.mark.parametrize("unknown", ["s-8", "s-1.99", "s-0123456789abcdef"])
def test_reference_names_are_never_guessed_from_a_number_or_another_version(unknown):
    _, part, response = alias_fixture()
    response["analysis"]["sections"]["method"]["claims"][0]["source_ids"] = [unknown]
    before = deepcopy(response)
    assert any(error["reason"] == "unknown_source_id" for error in runtime.diagnose(response["analysis"], part))
    with pytest.raises(evidence.EvidenceError):
        runtime.finalize(response, part)
    assert response == before


def test_alias_resolution_cannot_fix_or_change_an_unsupported_numeric_fact():
    _, part, response = alias_fixture()
    response["analysis"]["sections"]["method"]["claims"][0]["facts"][0]["value"] = "99"
    before = deepcopy(response)
    assert runtime.diagnose(response["analysis"], part)
    with pytest.raises(evidence.EvidenceError):
        runtime.finalize(response, part)
    assert response == before


@pytest.mark.parametrize("repeated", [False, True])
def test_more_than_sixteen_distinct_units_are_rejected_without_truncation(repeated):
    part = runtime.prepare_part(evidence.prepare_parts(public_material())[0])
    request = runtime.request(part, "generate")
    response = reviewed_content(request)
    assert "s-1" not in part["source_reference_registry"]
    aliases = [unit["id"] for unit in request["source_units"]]
    assert len(aliases) > 16
    response["analysis"]["sections"]["method"]["claims"][0]["source_ids"] = aliases[:17] * (2 if repeated else 1)
    before = deepcopy((part, response))
    assert runtime.diagnose(response["analysis"], part)
    with pytest.raises(evidence.EvidenceError) as caught:
        runtime.finalize(response, part)
    assert caught.value.detail["reason"] == "invalid_claim_schema"
    assert (part, response) == before


@pytest.mark.parametrize("count", [10, 16])
def test_ten_or_sixteen_real_source_ids_preserve_all_exact_citations(count):
    part = runtime.prepare_part(evidence.prepare_parts(public_material())[0])
    response = reviewed_content(runtime.request(part, "generate"))
    selected = [unit["id"] for unit in part["source_units"][:count]]
    claim = response["analysis"]["sections"]["method"]["claims"][0]
    claim["source_ids"] = selected[::-1]
    check = next(value for value in response["review"]["checks"] if value["field"] == "method" and value["claim_index"] == 0)
    check["source_ids"] = selected[::-1]
    before = deepcopy((part, response))
    assert runtime.diagnose(response["analysis"], part) == []
    result = runtime.finalize(response, part)
    final = result["content"]["sections"]["method"]["claims"][0]
    assert final == {**claim, "source_ids": selected}
    known = {unit["id"]: unit for unit in part["source_units"]}
    for language in ("zh", "en"):
        fragment = result["localized"][language]["sections"]["method"]["fragments"][0]
        assert fragment["text"] == claim["text_" + language]
        assert fragment["source_ids"] == selected
        assert [quote["source_id"] for quote in fragment["evidence"]] == selected
        for quote in fragment["evidence"]:
            unit = known[quote["source_id"]]
            assert quote["quote"] == unit["text"]
            assert {key: quote[key] for key in ("block_id", "start", "end", "url", "page")} == {
                key: unit[key] for key in ("block_id", "start", "end", "url", "page")}
    assert (part, response) == before


@pytest.mark.parametrize("form", ["canonical", "registered_alias", "mixed"])
def test_registered_duplicate_references_are_deduplicated_in_frozen_order_without_content_changes(form):
    _, part, response = alias_fixture()
    expected = part["source_reference_registry"]["s-1"]
    if form == "canonical":
        references = [expected[1]] * 12 + [expected[0]] * 12
    elif form == "registered_alias":
        references = ["s-1.2"] * 12 + ["s-1.1"] * 12 + ["s-1"]
    else:
        references = [expected[1], "s-1.1", expected[0], "s-1", expected[1], "s-1.2"]
    claim = response["analysis"]["sections"]["method"]["claims"][0]
    claim["source_ids"] = references
    check = next(value for value in response["review"]["checks"] if value["field"] == "method" and value["claim_index"] == 0)
    check["source_ids"] = list(references)
    before = deepcopy((part, response))
    normalized = source_references.normalize(response, part)
    normalized_claim = normalized["analysis"]["sections"]["method"]["claims"][0]
    assert normalized_claim["source_ids"] == expected
    original = before[1]["analysis"]["sections"]["method"]["claims"][0]
    assert normalized_claim["text_zh"] == original["text_zh"] and normalized_claim["text_en"] == original["text_en"]
    assert normalized_claim["facts"][0]["source_ids"] == part["source_reference_registry"]["s-1.1"]
    assert {key: value for key, value in normalized_claim["facts"][0].items() if key != "source_ids"} == {
        key: value for key, value in original["facts"][0].items() if key != "source_ids"}
    assert source_references.normalize(normalized, part) == normalized
    assert runtime.diagnose(response["analysis"], part) == []
    result = runtime.finalize(response, part)
    for language in ("zh", "en"):
        fragment = result["localized"][language]["sections"]["method"]["fragments"][0]
        assert fragment["text"] == claim["text_" + language]
        assert [quote["source_id"] for quote in fragment["evidence"]] == expected
    assert (part, response) == before


@pytest.mark.parametrize("unknown", ["s-8", "s-not-in-frozen-material"])
def test_deduplication_does_not_discard_or_guess_an_unknown_reference(unknown):
    _, part, response = alias_fixture()
    response["analysis"]["sections"]["method"]["claims"][0]["source_ids"] = ["s-1.1", "s-1.1", unknown, unknown]
    before = deepcopy((part, response))
    with pytest.raises(evidence.EvidenceError) as caught:
        source_references.normalize(response, part)
    assert caught.value.detail["reason"] == "unknown_source_id"
    with pytest.raises(evidence.EvidenceError) as caught:
        runtime.finalize(response, part)
    assert caught.value.detail["reason"] == "unknown_source_id"
    assert (part, response) == before


@pytest.mark.parametrize("count", [8, 9, 16])
def test_whole_block_alias_registry_keeps_its_original_eight_unit_bound(count):
    material = public_material()
    material["blocks"] = [{"id": "one-original-block", "label": "Original block", "text": "x" * (700 * count)}]
    material["source_hash"] = hashlib.sha256(json.dumps(material["blocks"], sort_keys=True).encode()).hexdigest()
    legacy = evidence.prepare_parts(material)[0]
    part = runtime.prepare_part(legacy)
    expected = {"s-1." + str(index): [unit["id"]] for index, unit in enumerate(legacy["source_units"], 1)}
    if count <= 8:
        expected["s-1"] = [unit["id"] for unit in legacy["source_units"]]
    assert len(legacy["source_units"]) == count
    assert source_references.FORM == "block-alias-v1"
    assert part["source_reference_registry"] == expected
    assert runtime.prepare_part(part) == part
    assert part["source_units"] == legacy["source_units"] and part["blocks"] == legacy["blocks"]
    assert "source_reference_registry" not in legacy
    if count > 8:
        # Raising per-claim citation capacity must not retroactively declare a larger whole-block alias.
        invalid = deepcopy(part)
        invalid["source_reference_registry"]["s-1"] = [unit["id"] for unit in legacy["source_units"]]
        with pytest.raises(evidence.EvidenceError) as caught:
            source_references.model_material(invalid)
        assert caught.value.detail["reason"] == "invalid_source_unit"
