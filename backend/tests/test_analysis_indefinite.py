"""Observed Chinese indefinite articles must not become invented measurements."""
from decimal import Decimal
import pytest
from app.analysis import evidence


@pytest.mark.parametrize('zh,en', [
    ('提出了一种二次规划控制器。', 'Proposes a quadratic-program controller.'),
    ('该方法采用一个接触模型。', 'The method uses a contact model.'),
    ('这是一种反馈方法。', 'This is a feedback method.'),
])
def test_indefinite_method_articles_are_not_measurement_counts(zh, en):
    assert evidence.numerical_facts(zh) == evidence.numerical_facts(en) == []


@pytest.mark.parametrize('text', ['只提出一种控制器', '仅采用一个模型', '恰好使用一个传感器', '总共设计一种控制器', '唯一采用一个模型', '只能采用一个传感器'])
def test_explicit_single_quantity_is_retained(text):
    assert evidence.numerical_facts(text) == [(Decimal(1), '', '=')]


def test_real_measurement_inside_an_indefinite_description_is_still_checked():
    assert evidence.numerical_facts('提出了一种使用 2 GPU 的方法，耗时 4 ms。') == evidence.numerical_facts('Proposes a method using 2 GPU with 4 ms latency.')
    with pytest.raises(evidence.EvidenceError) as caught:
        evidence._check_facts('该方法采用一个控制器并使用 9 GPU。', 'The controller uses 2 GPU.', {'group': 'sections', 'field': 'method', 'claim_index': 0})
    assert caught.value.detail['reason'] == 'unsupported_number'
