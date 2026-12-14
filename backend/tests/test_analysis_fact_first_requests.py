"""Capture the final provider messages without sending any network request."""

import hashlib
import json
from copy import deepcopy

import pytest

from app.analysis import evidence, provider, runtime
from app.settings import Settings
from test_analysis_api_pipeline import public_material, rich_content


DRAFT_MARKER = "UNTRUSTED_DRAFT_MUST_REMAIN_IN_USER_DATA"
BODY_MARKERS = ("ORIGINAL_BODY_MARKER_PAGE_7", "ORIGINAL_BODY_MARKER_PAGE_8")


@pytest.fixture
def capture(tmp_path, monkeypatch):
    for key in ("ANALYSIS_JSON_MODE", "ANALYSIS_THINKING", "ANALYSIS_OUTPUT_TOKEN_PARAMETER", "ANALYSIS_PROXY_URL"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("ANALYSIS_THINKING", "true")
    requests = []
    class Response:
        headers = {"Content-Type": "application/json"}
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def read(self, limit):
            body = {"choices": [{"finish_reason": "stop", "message": {"content": "{}"}}],
                    "usage": {"prompt_tokens": 1, "completion_tokens": 1}}
            return json.dumps(body).encode()
    class Opener:
        def open(self, request, timeout):
            requests.append({"payload": json.loads(request.data), "url": request.full_url, "timeout": timeout})
            return Response()
    monkeypatch.setattr(provider, "build_opener", lambda *args: Opener())
    settings = Settings(tmp_path / "must-not-be-created.sqlite3", "fixture-admin", "fixture-password",
        analysis_api_base_url="https://model.fixture.invalid/v1", analysis_api_key="fixture-only-key",
        analysis_model="openpangu-2.1-pro", analysis_auto_review=True, analysis_bilingual=True,
        analysis_max_chars=None, analysis_max_output_tokens=None)
    material = public_material()
    for block, marker in zip(material["blocks"], BODY_MARKERS):
        block["text"] = marker + "\n" + block["text"]
    material["source_hash"] = hashlib.sha256(json.dumps(material["blocks"], sort_keys=True).encode()).hexdigest()
    part = runtime.prepare_part(evidence.prepare_parts(material)[0])
    initial = runtime.request(part, "generate")
    draft = rich_content(initial)
    claim = draft["sections"]["method"]["claims"][0]
    claim["text_zh"] += " " + DRAFT_MARKER + "。测量为 <2.5 ms。"
    claim["text_en"] += " " + DRAFT_MARKER + ". The measured value is <2.5 ms."
    diagnostics = [
        {"reason": "fact_coverage_missing", "group": "sections", "field": "method", "claim_index": 0, "language": "zh"},
        {"reason": "unknown_source_id", "group": "sections", "field": "validation", "claim_index": 1},
        {"reason": "insufficient_reading_detail", "group": "sections", "field": "evidence", "claim_index": None},
    ]
    return settings, part, draft, diagnostics, requests


def send(capture, phase):
    settings, part, draft, diagnostics, requests = capture
    wire = runtime.request(part, phase, draft=draft if phase == "review" else None,
                           diagnostics=diagnostics if phase == "review" else None)
    before = deepcopy(wire)
    provider.generate(settings, wire, "zh")
    assert wire == before
    payload = requests[-1]["payload"]
    assert [message["role"] for message in payload["messages"]] == ["system", "user"]
    assert payload["model"] == "openpangu-2.1-pro" and payload["chat_template_kwargs"] == {"thinking": True}
    assert "max_tokens" not in payload and "max_completion_tokens" not in payload
    assert not settings.database_path.exists()
    return payload, json.loads(payload["messages"][1]["content"])


def system_contract(instruction, phase):
    """Read the actual JSON schema object, without depending on prose wording."""
    expected = {"analysis", "review"} if phase == "review" else {"sections", "conditions"}
    decoder = json.JSONDecoder()
    for index, character in enumerate(instruction):
        if character != "{":
            continue
        try:
            value, _ = decoder.raw_decode(instruction[index:])
        except ValueError:
            continue
        if isinstance(value, dict) and set(value) == expected:
            return value["analysis"] if phase == "review" else value
    pytest.fail("The final system message must contain the complete analysis schema")


@pytest.mark.parametrize("phase", ["generate", "review"])
def test_final_provider_system_schema_puts_facts_and_sources_before_bilingual_narrative(capture, phase):
    payload, user = send(capture, phase)
    contract = system_contract(payload["messages"][0]["content"], phase)
    for group, fields in evidence.FIELDS.items():
        for field in fields:
            for claim in contract[group][field]["claims"]:
                assert list(claim) == ["facts", "source_ids", "text_zh", "text_en"]
                fact = claim["facts"][0]
                assert set(fact) == {"quantity", "value", "unit", "comparison", "setting", "variant", "source_ids"}
    assert user["analysis_phase"] == phase and user["analysis_workflow"] == runtime.WORKFLOW


def test_final_review_user_message_places_untouched_draft_and_diagnostics_before_all_full_source_fields(capture):
    _, part, draft, diagnostics, requests = capture
    before = deepcopy((part, draft, diagnostics))
    payload, user = send(capture, "review")
    positions = {key: index for index, key in enumerate(user)}
    for source_key in ("source_units", "source_aliases", "source_outline"):
        for review_key in ("draft", "program_diagnostics", "diagnostic_targets"):
            assert positions[review_key] < positions[source_key]
    assert user["draft"] == draft and user["program_diagnostics"] == diagnostics
    assert list(user["draft"]["sections"]["method"]["claims"][0]) == list(draft["sections"]["method"]["claims"][0])
    target = next(item for item in user["diagnostic_targets"] if item["field"] == "method" and item["claim_index"] == 0)
    quantity = {"value": "0.0025", "unit": "s", "comparison": "<"}
    assert target["narrative_quantities"] == {"zh": [quantity], "en": [quantity]}
    assert DRAFT_MARKER not in payload["messages"][0]["content"]
    assert (part, draft, diagnostics) == before and len(requests) == 1


@pytest.mark.parametrize("phase", ["generate", "review"])
def test_actual_provider_request_contains_one_complete_body_with_the_frozen_character_hash(capture, phase):
    _, part, draft, diagnostics, requests = capture
    before = deepcopy((part, draft, diagnostics))
    payload, user = send(capture, phase)
    keys = list(user)
    assert keys[-1] == "source_units"
    assert keys.index("source_aliases") < keys.index("source_outline") < keys.index("source_units")
    original = "".join(block["text"] for block in part["blocks"])
    sent = "".join(unit["text"] for unit in user["source_units"])
    assert len(original) > 24000
    assert len(sent) == len(original) and hashlib.sha256(sent.encode()).hexdigest() == hashlib.sha256(original.encode()).hexdigest()
    assert user["source_units"] == runtime.model_material(part)["source_units"]
    assert user["source_aliases"] == runtime.model_material(part)["source_aliases"]
    assert len({unit["id"] for unit in user["source_units"]}) == len(user["source_units"])
    assert "blocks" not in user
    serialized = json.dumps(payload, ensure_ascii=False)
    for marker in BODY_MARKERS:
        assert serialized.count(marker) == 1
        assert marker not in payload["messages"][0]["content"]
    assert (part, draft, diagnostics) == before and len(requests) == 1
