"""Training steps are discrete units, distinct from runs, samples and time."""

import hashlib
from copy import deepcopy
from decimal import Decimal

import pytest

from app.analysis import evidence, runtime
from test_analysis_api_pipeline import public_material, rich_content
from test_analysis_runtime import review_for


@pytest.mark.parametrize("text", ["600 steps", "600 training steps", "600 training\nsteps", "600 iterations",
    "600 training iterations", "600次训练步", "600 次 训练 步", "600训练步", "600步", "600次迭代步"])
def test_explicit_training_and_iteration_steps_share_one_discrete_dimension(text):
    assert evidence.numerical_facts(text) == [(Decimal(600), "step", "=")]


@pytest.mark.parametrize("text,unit", [("600 s", "s"), ("600 ms", "s"), ("600 runs", "count"),
    ("600 trials", "count"), ("600次", "count"), ("600次训练", "count")])
def test_time_and_generic_run_counts_never_become_training_steps(text, unit):
    facts = evidence.numerical_facts(text)
    assert len(facts) == 1 and facts[0][1] == unit and facts[0][1] != "step"


def test_previous_next_and_each_indices_do_not_hide_real_counts():
    assert evidence.numerical_facts("上一个、前一个、后一个、下一个、每一个") == []
    assert evidence.numerical_facts("一个模型，一次运行，两个模型，1个样本") == [
        (Decimal(1), "", "="), (Decimal(1), "count", "="), (Decimal(2), "", "="), (Decimal(1), "", "=")]
    assert evidence.numerical_facts("前一个实验运行1次，每一个样本有2个值") == [
        (Decimal(1), "count", "="), (Decimal(2), "", "=")]


@pytest.mark.parametrize("text", ["约需3000次训练步", "around 3000 training steps"])
def test_explicit_approximate_training_budgets_keep_their_qualifier(text):
    assert evidence.numerical_facts(text) == [(Decimal(3000), "step", "~")]


@pytest.mark.parametrize("text", ["28×28 pixels", r"28\times 28 pixels", "28 by 28 pixels"])
def test_explicit_numeric_image_dimensions_keep_each_literal_without_becoming_speedup(text):
    assert evidence.numerical_facts(text) == [(Decimal(28), "", "="), (Decimal(28), "", "=")]


@pytest.mark.parametrize("text", ["2× faster", "2 times faster", "速度为2倍"])
def test_speedup_multipliers_remain_factors(text):
    assert evidence.numerical_facts(text) == [(Decimal(2), "factor", "=")]


def checked_response(source, zh, en, facts):
    material = public_material("abstract")
    material.update(blocks=[{"id": "abstract-1", "label": "Complete acquired abstract", "text": source}],
                    source_hash=hashlib.sha256(source.encode()).hexdigest())
    part = evidence.prepare_parts(material)[0]
    ids = [part["source_units"][0]["id"]]
    content = rich_content(runtime.request(part, "generate"))
    content["sections"]["method"]["claims"] = [{"text_zh": zh, "text_en": en, "source_ids": ids,
        "facts": [{"quantity": quantity, "value": value, "unit": unit, "comparison": operator,
            "setting": "reported setup", "variant": "reported model", "source_ids": ids}
            for quantity, value, unit, operator in facts]}]
    return part, review_for(content)


@pytest.mark.parametrize("source,zh,en,value,comparison", [
    ("The model needs 600 training steps.", "作者报告需要600次训练步。", "The authors report 600 training steps.", "600", "="),
    ("The model needs fewer than 100 training steps.", "作者报告需要少于100次训练步。", "The authors report fewer than 100 training steps.", "100", "<"),
    ("The model needs around 3000 steps.", "作者报告约需3000次训练步。", "The authors report around 3000 steps.", "3000", "~"),
])
def test_equivalent_bilingual_training_counts_pass_without_rewriting_any_prose_or_quote(source, zh, en, value, comparison):
    part, response = checked_response(source, zh, en, [("training budget", value, "training steps", comparison)])
    before = deepcopy((part, response))
    assert runtime.diagnose(response["analysis"], part) == []
    checked = runtime.finalize(response, part)
    assert checked["content"] == response["analysis"]
    assert checked["localized"]["zh"]["sections"]["method"]["evidence"][0]["quote"] == source
    assert (part, response) == before


@pytest.mark.parametrize("source", ["The dataset has 600 samples.", "The sequence has 600 symbols.",
    "The experiment runs 600 trials.", "The measured duration is 600 s."])
def test_matching_sample_length_run_or_second_values_cannot_support_a_training_budget(source):
    part, response = checked_response(source, "作者报告训练预算为600次训练步。", "The authors report training budget of 600 steps.",
                                     [("training budget", "600", "training steps", "=")])
    with pytest.raises(evidence.EvidenceError) as caught:
        runtime.finalize(response, part)
    assert caught.value.detail["reason"] == "unsupported_unit"


@pytest.mark.parametrize("source,value,comparison", [("The model needs 600 steps.", "601", "="),
    ("The model needs fewer than 600 steps.", "600", "<="),
    ("The model needs around 600 steps.", "600", "=")])
def test_training_count_equivalence_never_allows_a_wrong_value_or_changed_bound(source, value, comparison):
    operator = "" if comparison == "=" else comparison
    part, response = checked_response(source, f"作者报告训练预算为{operator}{value}次训练步。",
        f"The authors report training budget {operator}{value} steps.", [("training budget", value, "training steps", comparison)])
    with pytest.raises(evidence.EvidenceError):
        runtime.finalize(response, part)


def test_image_dimensions_match_bilingually_but_never_invent_the_pixel_product():
    source = r"Each image has 28\times28 pixels, yielding the reported length of 784 pixels."
    part, response = checked_response(source, "作者的图像尺寸为28×28 pixels，序列长度为784 pixels。",
        "The authors use image dimensions of 28 by 28 pixels and sequence length of 784 pixels.",
        [("image dimension", "28", "pixels", "="), ("reported pixel length", "784", "pixels", "=")])
    before = deepcopy((part, response))
    assert runtime.diagnose(response["analysis"], part) == []
    assert runtime.finalize(response, part)["localized"]["zh"]["sections"]["method"]["evidence"][0]["quote"] == source
    assert (part, response) == before
    missing_product = r"Each image has 28\times28 pixels."
    part, response = checked_response(missing_product, "作者报告序列包含784 pixels。", "The authors report 784 pixels.",
                                     [("pixel length", "784", "pixels", "=")])
    with pytest.raises(evidence.EvidenceError) as caught:
        runtime.finalize(response, part)
    assert caught.value.detail["reason"] == "unsupported_number"
