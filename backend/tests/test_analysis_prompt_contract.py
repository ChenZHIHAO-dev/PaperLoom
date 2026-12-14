"""Executable response contracts, rather than assertions about prompt wording."""

import hashlib
from copy import deepcopy

import pytest

from app.analysis import evidence, runtime
from test_analysis_api_pipeline import public_material, rich_content
from test_analysis_runtime import review_for


def scientific_response(*, approximate=False):
    source = "The learning rate is approximately 0.001." if approximate else "The learning rate is 0.001."
    material = public_material("abstract")
    material.update(blocks=[{"id": "abstract-1", "label": "Complete acquired abstract", "text": source}],
                    source_hash=hashlib.sha256(source.encode()).hexdigest())
    part = evidence.prepare_parts(material)[0]
    content = rich_content(runtime.request(part, "generate"))
    source_ids = [part["source_units"][0]["id"]]
    content["sections"]["method"]["claims"] = [{
        "text_zh": "作者报告的学习率约为1e-3。" if approximate else "作者报告的学习率为1e-3。",
        "text_en": "The authors report learning rate approximately 1e-3." if approximate else "The authors report learning rate of 1e-3.",
        "source_ids": source_ids, "facts": [{"quantity": "learning rate", "value": "1e-3", "unit": "",
            "comparison": "~" if approximate else "=", "setting": "reported training setup", "variant": "reported model",
            "source_ids": source_ids}]}]
    return part, review_for(content)


@pytest.mark.parametrize("approximate", [False, True])
def test_numeric_only_scientific_strings_match_source_decimals_without_rewriting_model_or_source(approximate):
    part, response = scientific_response(approximate=approximate)
    before = deepcopy((part, response))
    assert runtime.diagnose(response["analysis"], part) == []
    validated = runtime.finalize(response, part)
    claim = validated["content"]["sections"]["method"]["claims"][0]
    assert claim["facts"][0]["value"] == "1e-3"
    assert claim["facts"][0]["comparison"] == ("~" if approximate else "=")
    assert validated["localized"]["zh"]["sections"]["method"]["evidence"][0]["quote"] == part["blocks"][0]["text"]
    assert (part, response) == before


@pytest.mark.parametrize("value", ["1,000", "1e-3 learning-rate", "10^{-3}", "1 × 10^-3", "0.001..0.002", "approximately 0.001"])
def test_fact_value_never_accepts_ranges_typesetting_units_or_comparison_prose(value):
    part, response = scientific_response()
    response["analysis"]["sections"]["method"]["claims"][0]["facts"][0]["value"] = value
    before = deepcopy(response)
    with pytest.raises(evidence.EvidenceError) as caught:
        runtime.finalize(response, part)
    assert caught.value.detail["reason"] == "invalid_fact_schema"
    assert response == before


@pytest.mark.parametrize("comparison", ["", "approximately", "≈", "≃", "less than", "≤"])
def test_structured_comparison_requires_the_canonical_enum_even_when_prose_or_math_is_equivalent(comparison):
    part, response = scientific_response(approximate=True)
    response["analysis"]["sections"]["method"]["claims"][0]["facts"][0]["comparison"] = comparison
    with pytest.raises(evidence.EvidenceError) as caught:
        runtime.finalize(response, part)
    assert caught.value.detail["reason"] == "invalid_fact_schema"


def test_deleting_a_draft_claim_requires_review_checks_to_use_final_claim_indices():
    part, response = scientific_response()
    source_ids = response["analysis"]["sections"]["method"]["claims"][0]["source_ids"]
    response["review"]["issues"] = [{"group": "sections", "field": "method", "claim_index": 0,
        "category": "unsupported_draft_claim", "resolution": "removed",
        "description_zh": "已删除初稿中的不受来源支持的论断，保留受支持的学习率说明。",
        "description_en": "The unsupported draft claim was removed and the supported learning-rate explanation was retained.",
        "source_ids": source_ids}]
    # After deleting draft claim 0, the surviving former draft claim 1 is final 0.
    assert runtime.finalize(response, part)["review_summary"]["checked_claims"] == 1
    response["review"]["checks"][0]["claim_index"] = 1
    with pytest.raises(evidence.EvidenceError):
        runtime.finalize(response, part)


def test_facts_cover_every_displayed_quantity_in_a_compound_statement():
    part, response = scientific_response()
    part["blocks"][0]["text"] += " The model has 250 units and zero initial bias."
    part["source_hash"] = hashlib.sha256(part["blocks"][0]["text"].encode()).hexdigest()
    part = evidence.prepare_parts(part)[0]
    ids = [part["source_units"][0]["id"]]
    claim = response["analysis"]["sections"]["method"]["claims"][0]
    claim.update(text_zh="作者使用250个单元，初始偏置为0，学习率为0.001。",
                 text_en="The authors use 250 units, initial bias 0, and learning rate 0.001.", source_ids=ids)
    claim["facts"] = [{"quantity": "model width", "value": "250", "unit": "units", "comparison": "=",
                       "setting": "reported setup", "variant": "reported model", "source_ids": ids}]
    response = review_for(response["analysis"])
    errors = runtime.diagnose(response["analysis"], part)
    assert any(error["reason"] == "fact_coverage_missing" and error["field"] == "method" and error["claim_index"] == 0 for error in errors)
    with pytest.raises(evidence.EvidenceError):
        runtime.finalize(response, part)
