"""Unambiguous numeric notation is normalized without editing frozen evidence."""

import hashlib
from copy import deepcopy
from decimal import Decimal

import pytest

from app.analysis import evidence, runtime
from test_analysis_api_pipeline import public_material, rich_content
from test_analysis_runtime import review_for


@pytest.mark.parametrize("text,value", [
    ("25万", "250000"), ("6万", "60000"), ("1万", "10000"), ("2.5万", "25000"),
    ("250k", "250000"), ("60K", "60000"),
    (r"-10^{38}", "-1e38"), (r"10^{-8}", "1e-8"), (r"10^-8", "1e-8"),
    (r"1.5×10^{-3}", "0.0015"), (r"2\times10^{3}", "2000"),
    ("-1e38", "-1e38"), ("1e-8", "1e-8"), ("0.001", "0.001"),
])
def test_explicit_count_scales_and_base_ten_scientific_notation_are_exactly_equivalent(text, value):
    assert evidence.numerical_facts(text) == [(Decimal(value), "", "=")]


@pytest.mark.parametrize("text,expected", [
    ("k=8", [(Decimal(8), "", "=")]),
    ("2kg", [(Decimal(2), "kg", "=")]),
    ("250kHz", [(Decimal(250000), "hz", "=")]),
    ("2 k + T", [(Decimal(2), "", "=")]),
    ("2k+T", [(Decimal(2), "", "=")]),
    ("model250k", []),
    ("ordinary -10 and 38", [(Decimal(-10), "", "="), (Decimal(38), "", "=")]),
])
def test_bare_k_unit_prefixes_identifiers_and_ordinary_numbers_are_not_reinterpreted(text, expected):
    assert evidence.numerical_facts(text) == expected


@pytest.mark.parametrize("text,expected", [
    ("第一个符号", []), ("第2个符号", []), ("第十二个符号", []),
    ("一个模型", [(Decimal(1), "", "=")]),
    ("两个模型", [(Decimal(2), "", "=")]),
    ("1个模型", [(Decimal(1), "", "=")]),
    ("第12个样本有2个指标", [(Decimal(2), "", "=")]),
    ("仅采用一个模型", [(Decimal(1), "", "=")]),
])
def test_only_explicit_ordinal_indices_are_removed_and_true_counts_remain(text, expected):
    assert evidence.numerical_facts(text) == expected


@pytest.mark.parametrize("text,expected", [
    (r"h_0, n_0, h_{i-1}, β₁, β₂", []),
    (r"h_0=0, β₁=0.9, β₂=0.999", [(Decimal(0), "", "="), (Decimal("0.9"), "", "="), (Decimal("0.999"), "", "=")]),
    (r"\sum_{i=1}^{t} h_{i-1}", [(Decimal(1), "", "=")]),
    ("[-1,1]", [(Decimal(-1), "", "="), (Decimal(1), "", "=")]),
    ("2S+T", [(Decimal(2), "", "=")]),
    ("2 s", [(Decimal(2), "s", "=")]),
    ("2s", [(Decimal(2), "s", "=")]),
    ("2S+T and 2 s", [(Decimal(2), "", "="), (Decimal(2), "s", "=")]),
])
def test_math_indices_do_not_hide_initializers_sum_bounds_intervals_or_physical_seconds(text, expected):
    assert evidence.numerical_facts(text) == expected


def final_response(source, zh, en, value, unit="", comparison="="):
    material = public_material("abstract")
    material.update(blocks=[{"id": "abstract-1", "label": "Complete acquired abstract", "text": source}],
                    source_hash=hashlib.sha256(source.encode()).hexdigest())
    part = evidence.prepare_parts(material)[0]
    source_ids = [part["source_units"][0]["id"]]
    content = rich_content(runtime.request(part, "generate"))
    content["sections"]["method"]["claims"] = [{"text_zh": zh, "text_en": en, "source_ids": source_ids,
        "facts": [{"quantity": "source-reported quantity", "value": value, "unit": unit, "comparison": comparison,
            "setting": "reported setup", "variant": "reported method", "source_ids": source_ids}]}]
    return part, review_for(content)


@pytest.mark.parametrize("source,zh,en,value,unit", [
    ("The training run uses 250000 steps.", "作者使用25万训练步。", "The authors use 250k training steps.", "250000", "steps"),
    ("The training set has 60000 samples.", "作者使用6万训练样本。", "The authors use 60k training samples.", "60000", "samples"),
    ("The test set has 10000 samples.", "作者使用1万测试样本。", "The authors use 10k test samples.", "10000", "samples"),
    (r"The initial maximum is -10^{38}.", "作者将初始最大值设为-1e38。", "The authors set the initial maximum to -1e38.", "-1e38", ""),
    (r"The learning rate is 10^{-8}.", "作者使用学习率1e-8。", "The authors use learning rate 1e-8.", "1e-8", ""),
    (r"The measured delay is 10^{-3} s.", "作者报告延迟为1e-3 s。", "The authors report delay of 0.001 s.", "0.001", "s"),
    (r"The first symbol is processed with initial hidden state h_0=0.", "处理第一个符号时，初始隐状态h_0=0。", "The first symbol is processed with initial hidden state h_0=0.", "0", ""),
    (r"The denominator is 2\cdot S+T.", "该分母写作2S+T，系数为2。", "The denominator is 2S+T with coefficient 2.", "2", ""),
    ("The measured duration is 2 s.", "作者报告时长为2 s。", "The authors report duration of 2 s.", "2", "s"),
])
def test_normalized_quantities_pass_the_unchanged_full_validator_without_rewriting_response_or_quotes(source, zh, en, value, unit):
    part, response = final_response(source, zh, en, value, unit)
    before = deepcopy((part, response))
    assert runtime.diagnose(response["analysis"], part) == []
    result = runtime.finalize(response, part)
    assert result["content"] == response["analysis"]
    assert result["localized"]["zh"]["sections"]["method"]["evidence"][0]["quote"] == source
    assert (part, response) == before


@pytest.mark.parametrize("source,wrong,unit", [
    ("The training run uses 25万 steps.", "25000", "steps"),
    ("The training set has 6万 samples.", "6000", "samples"),
    ("The test set has 1万 samples.", "1000", "samples"),
    (r"The initial maximum is -10^{38}.", "1e38", ""),
    (r"The learning rate is 10^{-8}.", "1e8", ""),
    ("The denominator is 2S+T.", "3", ""),
    ("The measured duration is 2 s.", "2", "ms"),
])
def test_wrong_values_signs_exponents_coefficients_and_physical_units_still_fail(source, wrong, unit):
    part, response = final_response(source, f"作者报告的该量为{wrong} {unit}。", f"The authors report this quantity as {wrong} {unit}.", wrong, unit)
    before = deepcopy(response)
    with pytest.raises(evidence.EvidenceError):
        runtime.finalize(response, part)
    assert response == before


@pytest.mark.parametrize("source,zh,en,value,unit,comparison", [
    ("The training run requires over 250k steps.", "所需训练步数为250000。", "The training step count is 250000.", "250000", "steps", "="),
    (r"The duration is approximately 10^{-3} s.", "作者报告时长为0.001 s。", "The authors report duration of 0.001 s.", "0.001", "s", "="),
    ("The duration is <2 s.", "作者报告时长不超过2 s。", "The authors report duration at most 2 s.", "2", "s", "<="),
])
def test_scale_and_notation_equivalence_never_relaxes_exact_approximate_or_open_bounds(source, zh, en, value, unit, comparison):
    part, response = final_response(source, zh, en, value, unit, comparison)
    with pytest.raises(evidence.EvidenceError) as caught:
        runtime.finalize(response, part)
    assert caught.value.detail["reason"] == "unsupported_comparison"
