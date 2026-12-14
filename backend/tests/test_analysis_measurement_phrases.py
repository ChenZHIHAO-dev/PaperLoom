"""Explicit measurement comparisons keep their meaning beside variable names."""

from copy import deepcopy
from decimal import Decimal
import hashlib

import pytest

from app.analysis import evidence, runtime
from test_analysis_api_pipeline import public_material, rich_content
from test_analysis_runtime import review_for


@pytest.mark.parametrize('source,matching,wrong', [
    ('The model uses over 25% fewer parameters.', '参数减少比例大于25%。', '参数减少比例为25%。'),
    ('After a quarter million training steps.', '训练步数为250000。', '训练步数为25000。'),
    ('After half million training steps.', '训练步数为500000。', '训练步数为250000。'),
    ('The method needs fewer than 1000 steps.', '训练步数少于1000。', '训练步数最多1000。'),
    ('The method needs around 3000 steps.', '训练步数约3000。', '训练步数为3000。'),
    ('The method reaches near 100% accuracy.', '准确率接近100%。', '准确率为100%。'),
])
def test_literal_natural_quantities_preserve_value_and_comparison(source, matching, wrong):
    evidence._check_facts(matching, source, {})
    with pytest.raises(evidence.EvidenceError):
        evidence._check_facts(wrong, source, {})


@pytest.mark.parametrize("text,operator", [
    ("MSE约为0.167", "~"), ("MSE~0.167", "~"), ("MSE接近0.167", "~"),
    ("MSE approximately 0.167", "~"), ("MSE approaches 0.167", "~"),
    ("MSE≈0.167", "~"), ("MSE≃0.167", "~"),
    ("MSE<0.167", "<"), ("MSE<=0.167", "<="),
    ("MSE>0.167", ">"), ("MSE>=0.167", ">="), ("MSE=0.167", "="),
])
def test_explicit_comparison_next_to_a_variable_has_the_same_operator_as_spaced_prose(text, operator):
    assert evidence.numerical_facts(text) == [(Decimal("0.167"), "", operator)]


@pytest.mark.parametrize("source", ["The reported MSE≈0.167.", "The reported MSE≃0.167.",
    "The reported MSE~0.167.", "The reported MSE approaches 0.167."])
def test_approximate_source_and_bilingual_fact_are_consistent_without_editing_the_source(source):
    part, response = measurement(source, "~", "作者报告MSE约为0.167。", "The authors report MSE approximately 0.167.")
    before = deepcopy((part, response))
    assert runtime.diagnose(response["analysis"], part) == []
    result = runtime.finalize(response, part)
    zh, en = (result["localized"][language]["sections"]["method"] for language in ("zh", "en"))
    assert zh["evidence"] == en["evidence"] and zh["evidence"][0]["quote"] == source
    assert result["content"]["sections"]["method"]["claims"][0]["facts"][0]["comparison"] == "~"
    assert (part, response) == before


def measurement(source, comparison, zh, en):
    material = public_material("abstract")
    material.update(blocks=[{"id": "abstract-1", "label": "Complete acquired abstract", "text": source}],
                    source_hash=hashlib.sha256(source.encode()).hexdigest())
    part = evidence.prepare_parts(material)[0]
    content = rich_content(runtime.request(part, "generate"))
    source_ids = [part["source_units"][0]["id"]]
    content["sections"]["method"]["claims"] = [{"text_zh": zh, "text_en": en, "source_ids": source_ids,
        "facts": [{"quantity": "reported MSE", "value": "0.167", "unit": "", "comparison": comparison,
                   "setting": "reported task", "variant": "reported baseline", "source_ids": source_ids}]}]
    return part, review_for(content)


@pytest.mark.parametrize("source,comparison,zh,en", [
    ("The reported MSE=0.167.", "~", "作者报告MSE约为0.167。", "The authors report MSE approximately 0.167."),
    ("The reported MSE≈0.167.", "=", "作者报告MSE为0.167。", "The authors report MSE equal to 0.167."),
    ("The reported MSE<0.167.", "<=", "作者报告MSE不超过0.167。", "The authors report MSE at most 0.167."),
    ("The reported MSE<=0.167.", "<", "作者报告MSE低于0.167。", "The authors report MSE below 0.167."),
    ("The reported MSE<0.167.", ">=", "作者报告MSE至少0.167。", "The authors report MSE at least 0.167."),
])
def test_exact_approximate_open_and_closed_bounds_remain_distinct(source, comparison, zh, en):
    part, response = measurement(source, comparison, zh, en)
    before = deepcopy(response)
    with pytest.raises(evidence.EvidenceError) as caught:
        runtime.finalize(response, part)
    assert caught.value.detail["reason"] == "unsupported_comparison"
    assert response == before


def test_comparison_fix_does_not_hide_real_numbers_or_reclassify_model_names_and_indices():
    assert evidence.numerical_facts("RWA250") == []
    assert evidence.numerical_facts("The delay is -0.03 ms.") == [(Decimal("-0.00003"), "s", "=")]
    assert evidence.numerical_facts("There are two submodels.") == [(Decimal(2), "", "=")]
    # Explicit mathematical subscripts are now excluded; the equation locator
    # remains numeric because its handling was not changed by the new grammar.
    assert evidence.numerical_facts("s_0 and h_{i-1}, equation (7)") == [
        (Decimal(7), "", "=")]
