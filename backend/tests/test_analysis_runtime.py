"""Pure offline checks for rich claims, frozen evidence and the API review report."""

import hashlib
from copy import deepcopy

import pytest

from app.analysis import evidence, runtime
from test_analysis_api_pipeline import public_material, rich_content, reviewed_content


def review_for(content):
    return {"analysis": content, "review": {"checks": [
        {"group": group, "field": field, "claim_index": index, "verdict": "supported", "source_ids": deepcopy(claim["source_ids"])}
        for group in evidence.FIELDS for field, item in content[group].items()
        for index, claim in enumerate(item["claims"])], "issues": []}}


def numeric_fixture(blocks=None):
    blocks = blocks or [{"id": "abstract-1", "label": "Complete acquired abstract",
        "text": "The measured delay is 2.5 ms under the reported workload, using the stated controller variant."},
        {"id": "abstract-2", "label": "Complete acquired abstract",
         "text": "The comparison baseline has delay of 8 ms."}]
    material = public_material("abstract")
    material.update(blocks=blocks, source_hash=hashlib.sha256(str(blocks).encode()).hexdigest())
    part = evidence.prepare_parts(material)[0]
    units = [unit["id"] for unit in part["source_units"] if unit["block_id"] == blocks[0]["id"]]
    content = rich_content(runtime.request(part, "generate"))
    content["sections"]["method"]["claims"] = [{
        "text_zh": "作者报告所测延迟为 2.5 ms。", "text_en": "The authors report measured delay of 2.5 ms.",
        "source_ids": units, "facts": [{"quantity": "reported delay", "value": "2.5", "unit": "ms",
            "comparison": "=", "setting": "not_reported", "variant": "not_reported", "source_ids": units}]}]
    return part, review_for(content)


def test_rich_numeric_claim_uses_one_shared_fact_record_and_server_supplied_exact_quotes():
    part, wire = numeric_fixture()
    before = deepcopy((part, wire))
    assert runtime.diagnose(wire["analysis"], part) == []
    result = runtime.finalize(wire, part)
    assert set(result["localized"]) == {"zh", "en"}
    assert result["content"] == wire["analysis"]
    assert result["review_summary"] == {"checked_claims": 1, "issues_found": 0, "issues_resolved": 0, "issues_unresolved": 0}
    zh = result["localized"]["zh"]["sections"]["method"]
    en = result["localized"]["en"]["sections"]["method"]
    assert zh["evidence"] == en["evidence"]
    assert zh["evidence"][0]["quote"] == part["blocks"][0]["text"]
    assert (part, wire) == before


@pytest.mark.parametrize("invalid", ["missing_fact", "wrong_value", "non_decimal", "wrong_unit", "wrong_comparison",
    "unknown_id", "other_claim_id", "empty_quantity", "empty_variant", "non_string_setting", "bilingual_number", "uncounted_number"])
def test_numeric_facts_cannot_omit_or_change_the_claims_values_units_context_schema_or_source_ids(invalid):
    part, wire = numeric_fixture()
    claim = wire["analysis"]["sections"]["method"]["claims"][0]
    fact = claim["facts"][0]
    if invalid == "missing_fact": claim["facts"] = []
    elif invalid == "wrong_value": fact["value"] = "99"
    elif invalid == "non_decimal": fact["value"] = "2.5 ms"
    elif invalid == "wrong_unit": fact["unit"] = "s"
    elif invalid == "wrong_comparison": fact["comparison"] = "<"
    elif invalid == "unknown_id": fact["source_ids"] = ["unknown-source-id"]
    elif invalid == "other_claim_id": fact["source_ids"] = [part["source_units"][-1]["id"]]
    elif invalid == "empty_quantity": fact["quantity"] = ""
    elif invalid == "empty_variant": fact["variant"] = ""
    elif invalid == "non_string_setting": fact["setting"] = None
    elif invalid == "bilingual_number": claim["text_en"] = "The authors report measured delay of 99 ms."
    else:
        claim["text_zh"] += "另一个数值为 4 ms。"
        claim["text_en"] += " Another value is 4 ms."
    diagnostics = runtime.diagnose(wire["analysis"], part)
    assert any(item["field"] == "method" and item["claim_index"] == 0 for item in diagnostics)
    with pytest.raises(evidence.EvidenceError):
        runtime.finalize(wire, part)


@pytest.mark.parametrize("invalid", ["missing", "duplicate", "extra", "unsupported", "uncertain", "different_sources"])
def test_every_final_claim_needs_exactly_one_supported_review_with_the_same_sources(invalid):
    part, wire = numeric_fixture()
    checks = wire["review"]["checks"]
    if invalid == "missing": checks.clear()
    elif invalid == "duplicate": checks.append(deepcopy(checks[0]))
    elif invalid == "extra": checks.append({**checks[0], "field": "validation"})
    elif invalid in {"unsupported", "uncertain"}: checks[0]["verdict"] = invalid
    else: checks[0]["source_ids"] = [part["source_units"][-1]["id"]]
    with pytest.raises(evidence.EvidenceError):
        runtime.finalize(wire, part)


@pytest.mark.parametrize("resolution", ["corrected", "removed", "unresolved"])
def test_unresolved_review_issues_cannot_be_published_as_passed(resolution):
    part, wire = numeric_fixture()
    wire["review"]["issues"] = [{"group": "sections", "field": "method", "claim_index": 0,
        "category": "quantity_context", "resolution": resolution,
        "description_zh": "已按所引原文核对数值和适用条件。", "description_en": "The quantity and its conditions were checked against the cited source.",
        "source_ids": wire["analysis"]["sections"]["method"]["claims"][0]["source_ids"]}]
    if resolution == "unresolved":
        with pytest.raises(evidence.EvidenceError) as caught:
            runtime.finalize(wire, part)
        assert caught.value.detail["reason"] == "review_unresolved"
    else:
        assert runtime.finalize(wire, part)["review_summary"]["issues_resolved"] == 1


def test_full_body_requires_substantial_reading_but_complete_abstract_does_not_invent_missing_sections():
    full_part = evidence.prepare_parts(public_material())[0]
    request = runtime.request(full_part, "generate")
    wire = reviewed_content(request)
    assert runtime.diagnose(wire["analysis"], full_part) == []
    wire["analysis"]["sections"]["method"]["claims"] = wire["analysis"]["sections"]["method"]["claims"][:1]
    errors = runtime.diagnose(wire["analysis"], full_part)
    assert any(item["field"] == "method" and item["reason"] == "insufficient_reading_detail" for item in errors)
    abstract_part, abstract_wire = numeric_fixture()
    assert runtime.finalize(abstract_wire, abstract_part)["localized"]["zh"]["sections"]["validation"]["status"] == "not_reported"


def test_a_fact_crossing_adjacent_source_offsets_preserves_its_decimal_value():
    prefix = ("Original context " * 50)[:698] + " "
    part, wire = numeric_fixture([{"id": "abstract-1", "label": "Complete acquired abstract",
        "text": prefix + "2.5\nms measured delay."}])
    assert len(part["source_units"]) == 2
    assert runtime.diagnose(wire["analysis"], part) == []
    result = runtime.finalize(wire, part)
    quote = "".join(item["quote"] for item in result["localized"]["zh"]["sections"]["method"]["evidence"])
    assert "2.5\nms" in quote
