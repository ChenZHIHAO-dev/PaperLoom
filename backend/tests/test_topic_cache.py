"""分页复用公开主题结果，但不能缓存私人状态或留下过期分类。"""

from app.topics.catalog import classify_paper, _classify_text


def test_same_public_material_reuses_rules_without_caching_private_fields():
    _classify_text.cache_clear()
    paper = {'title': 'FlashAttention for efficient inference', 'abstract': '', 'tags': []}
    first = classify_paper({**paper, 'saved': True, 'note': 'Fixture private note A'})
    second = classify_paper({**paper, 'saved': False, 'note': 'Fixture private note B'})
    assert first == second and 'inference' in first
    assert _classify_text.cache_info().misses == 1 and _classify_text.cache_info().hits == 1


def test_returned_topic_lists_cannot_mutate_other_results():
    paper = {'title': 'FlashAttention', 'abstract': '', 'tags': []}
    first = classify_paper(paper)
    first.clear()
    assert 'inference' in classify_paper(paper)


def test_changed_material_and_explicit_proceedings_invalidate_cache():
    paper = {'title': 'Fixture generic study', 'abstract': '', 'tags': []}
    assert classify_paper(paper) == []
    assert 'inference' in classify_paper({**paper, 'abstract': 'We compare FlashAttention.'})
    assert 'systems' in classify_paper({**paper, 'venue': 'OSDI 2025'})
    assert classify_paper(paper) == []


def test_robot_context_does_not_leak_between_cached_papers():
    paper = {'title': 'World models and reinforcement learning', 'abstract': '', 'tags': []}
    assert 'embodied_world_models' not in classify_paper(paper)
    assert 'embodied_world_models' in classify_paper({**paper, 'tags': ['cs.RO']})
