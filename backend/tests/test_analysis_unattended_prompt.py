"""真实HTTP消息的提示词契约回归；离线通过不等于新论文科学质量合格。"""

import json
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace

import pytest

from app.analysis import automatic, evidence, materials, provider, runtime, service, smoke
from test_analysis_automatic import PAPER_ID, app, settings, offline, rows
from test_analysis_api_pipeline import api_app, config, dump, public_material, rich_content, reviewed_content, assert_full_source
from test_analysis_provider_options import capture
from test_analysis_reference_aliases import seed_terminal


@pytest.fixture(autouse=True)
def no_live_network(monkeypatch):
    for key in ("ANALYSIS_JSON_MODE", "ANALYSIS_THINKING", "ANALYSIS_OUTPUT_TOKEN_PARAMETER", "ANALYSIS_PROXY_URL"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(provider, "build_opener", lambda *args: pytest.fail("Use the offline HTTP capture"))
    monkeypatch.setattr(materials, "fetch_transport", lambda *args: pytest.fail("No paper downloads in prompt tests"))


@pytest.fixture
def messages(capture, monkeypatch):
    """走provider真正的消息构造，以两个本地响应替代模型服务。"""
    monkeypatch.setenv("ANALYSIS_THINKING", "true")
    settings = replace(capture.settings, analysis_max_chars=None, analysis_max_output_tokens=None, analysis_stream=False)
    material = public_material()
    part = runtime.prepare_part(evidence.prepare_parts(material)[0])
    initial_request = runtime.request(part, "generate")
    capture.response_type.content = json.dumps(rich_content(initial_request), ensure_ascii=False)
    initial = provider.generate(settings, initial_request, "zh")["content"]
    review_request = runtime.request(part, "review", draft=initial, diagnostics=runtime.diagnose(initial, part))
    final = reviewed_content(review_request)
    capture.response_type.content = json.dumps(final, ensure_ascii=False)
    provider.generate(settings, review_request, "zh")
    assert len(capture.requests) == 2
    return SimpleNamespace(payloads=[row["payload"] for row in capture.requests], material=material, part=part,
                           initial=initial, final=final)


def system_contract(payload):
    system = payload["messages"][0]["content"]
    marker = "Return ONLY this complete JSON contract:\n"
    assert marker in system
    contract, _ = json.JSONDecoder().raw_decode(system.split(marker, 1)[1])
    return contract


@pytest.mark.parametrize("phase,index", [("generate", 0), ("review", 1)])
def test_http_system_contract_has_exact_sibling_roots_and_four_plus_four_fields(messages, phase, index):
    payload = messages.payloads[index]
    contract = system_contract(payload)
    if phase == "review":
        assert set(contract) == {"analysis", "review"}
        assert set(contract["review"]) == {"checks", "issues"}
        analysis = contract["analysis"]
    else:
        analysis = contract
    assert set(analysis) == {"sections", "conditions"}
    assert set(analysis["sections"]) == {"problem", "evidence", "method", "validation"}
    assert set(analysis["conditions"]) == {"models", "hardware", "workloads", "metrics"}
    assert "review" not in analysis
    for group in analysis.values():
        for item in group.values():
            claim = item["claims"][0]
            assert list(claim) == ["facts", "source_ids", "text_zh", "text_en"]
    sent = json.loads(payload["messages"][1]["content"])
    assert sent["analysis_phase"] == phase


def test_both_http_requests_keep_the_whole_source_last_and_do_not_add_caps(messages):
    wires = [json.loads(payload["messages"][1]["content"]) for payload in messages.payloads]
    for payload, wire in zip(messages.payloads, wires):
        assert list(wire)[-1] == "source_units"
        assert_full_source(messages.material, wire)
        assert "blocks" not in wire
        assert payload["chat_template_kwargs"] == {"thinking": True}
        assert "max_tokens" not in payload and "max_completion_tokens" not in payload
        assert payload["temperature"] == runtime.SAMPLING_TEMPERATURE
        assert wire["runtime_policy"] == runtime.policy()
    assert wires[0]["source_units"] == wires[1]["source_units"]
    assert wires[0]["source_aliases"] == wires[1]["source_aliases"]
    assert list(wires[1])[:3] == ["draft", "program_diagnostics", "diagnostic_targets"]
    assert wires[1]["draft"] == messages.initial


def test_updated_topology_and_scientific_qualifier_rules_reach_actual_system_messages(messages):
    """少量语义锚点只锁新规则是否送达，不能证明模型遵守或结论正确。"""
    for payload in messages.payloads:
        system = payload["messages"][0]["content"].lower()
        assert "sibling" in system  # JSON对象层级必须被明确说明。
        assert all(word in system for word in ("symbol", "component", "composite"))
        assert all(word in system for word in ("appears", "suggests"))
        assert all(word in system for word in ("scaling", "absolute", "cost"))
        assert all(word in system for word in ("threshold", "majority", "baseline", "metric", "unit"))
        assert "arabic digits" in system and "both narrative languages" in system


@pytest.mark.parametrize("count", [1, 3])
def test_source_supported_field_depth_does_not_impose_a_fixed_claim_count(messages, count):
    final = deepcopy(messages.final)
    templates = {(check["group"], check["field"]): check for check in final["review"]["checks"]}
    for item in final["analysis"]["sections"].values():
        claims = item["claims"]
        if count == 1:
            combined = deepcopy(claims[0])
            for language in ("zh", "en"):
                combined["text_" + language] = "\n\n".join(claim["text_" + language] for claim in claims)
            item["claims"] = [combined]
        else:
            item["claims"] = claims + [deepcopy(claims[0])]
    final["review"]["checks"] = [
        {**deepcopy(templates[(group, field)]), "claim_index": index, "source_ids": deepcopy(claim["source_ids"])}
        for group, fields in final["analysis"].items() for field, item in fields.items()
        for index, claim in enumerate(item["claims"])]
    validated = runtime.finalize(final, messages.part)
    for field in evidence.FIELDS["sections"]:
        assert len(validated["localized"]["zh"]["sections"][field]["fragments"]) == count


@pytest.mark.parametrize("status", ["failed", "interrupted"])
def test_policy_text_revision_changes_hash_without_resetting_an_already_paid_failure(api_app, monkeypatch, status):
    job_id, _, _ = seed_terminal(api_app, status)
    old_policy = runtime.policy()
    rules = runtime._rules()
    revised = {**rules, "common": rules["common"] + "\nOffline policy-revision regression marker.\n"}
    monkeypatch.setattr(runtime, "_rules", lambda: deepcopy(revised))
    new_policy = runtime.policy()
    assert new_policy["rules_sha256"] != old_policy["rules_sha256"]
    assert {key: value for key, value in new_policy.items() if key != "rules_sha256"} == {
        key: value for key, value in old_policy.items() if key != "rules_sha256"}
    monkeypatch.setattr(service, "generate", lambda *args: pytest.fail("A policy edit cannot reopen a paid failed task"))
    path = config(api_app).database_path
    before = dump(path)
    assert automatic.process_batch(config(api_app)) == []
    report = smoke.run(replace(config(api_app), analysis_enabled=False), PAPER_ID, max_calls=2)
    assert report["cache_job"]["id"] == job_id and report["cache_job"]["status"] == status
    assert report["calls_this_run"] == 0 and report["cache_job"]["model_calls"] == 2
    assert dump(path) == before and len(rows(path)) == 1
