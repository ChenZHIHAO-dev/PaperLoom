"""Registered source IDs resolve exact frozen text without strict claim review."""
from copy import deepcopy

import pytest

from app.analysis import evidence, narrative, source_references
from test_analysis_evidence import full_material


def alias_fixture():
    legacy = evidence.prepare_parts(full_material())[0]
    part = narrative.prepare_part(legacy)
    content = {"sections": {field: {"text_zh": "作者说明了该方法的研究问题和实验。",
                "text_en": "The authors describe this method, its research problem and the experiment.",
                "source_ids": ["s-1"]} for field in ("problem", "evidence", "method", "validation")}}
    return legacy, part, content


def test_predeclared_short_keys_cover_the_body_once_and_keep_exact_frozen_offsets():
    legacy, part, content = alias_fixture()
    before = deepcopy((legacy, part, content))
    assert part["reference_form"] == "block-alias-v1" and "reference_form" not in legacy
    assert narrative.prepare_part(part) == part
    wire = narrative.request(part)
    assert "blocks" not in wire and "source_reference_registry" not in wire
    assert "".join(unit["text"] for unit in wire["source_units"]) == "".join(block["text"] for block in part["blocks"])
    assert all(not {"block_id", "start", "end", "canonical_id"} & set(unit) for unit in wire["source_units"])
    finalized = narrative.finalize(content, part)
    canonical = part["source_reference_registry"]["s-1"]
    known = {unit["id"]: unit for unit in part["source_units"]}
    for locale in ("zh", "en"):
        method = finalized["localized"][locale]["sections"]["method"]
        assert method["source_ids"] == canonical
        for quote in method["evidence"]:
            unit = known[quote["source_id"]]
            assert quote["quote"] == unit["text"]
            assert {key: quote[key] for key in ("block_id", "start", "end", "url", "page")} == {
                key: unit[key] for key in ("block_id", "start", "end", "url", "page")}
    assert (legacy, part, content) == before


@pytest.mark.parametrize("invalid", ["missing_marker", "wrong_marker", "missing_alias", "redirected_alias",
    "unknown_canonical", "injected_alias", "duplicated_registry_value", "non_list_registry_value"])
def test_changed_registries_cannot_authorize_short_references(invalid):
    _, part, content = alias_fixture()
    registry = part["source_reference_registry"]
    if invalid == "missing_marker": part.pop("reference_form")
    elif invalid == "wrong_marker": part["reference_form"] = "unknown-reference-form"
    elif invalid == "missing_alias": registry.pop("s-1.1")
    elif invalid == "redirected_alias": registry["s-1.1"] = registry["s-2.1"]
    elif invalid == "unknown_canonical": registry["s-1.1"] = ["not-in-the-frozen-material"]
    elif invalid == "injected_alias": registry["s-8"] = list(registry["s-1.1"])
    elif invalid == "duplicated_registry_value": registry["s-1"] = registry["s-1.1"] * 2
    else: registry["s-1"] = registry["s-1.1"][0]
    before = deepcopy(content)
    with pytest.raises(evidence.EvidenceError):
        narrative.finalize(content, part)
    assert content == before


def test_an_unmarked_old_part_is_not_retrofitted_with_new_aliases():
    legacy, _, content = alias_fixture()
    before = deepcopy(legacy)
    finalized = narrative.finalize(content, legacy)
    assert finalized["localized"]["zh"]["sections"]["method"]["evidence"] == []
    assert legacy == before and finalized["diagnostics"]


@pytest.mark.parametrize("unknown", ["s-8", "s-1.99", "s-0123456789abcdef"])
def test_unknown_reference_is_omitted_without_guessing_or_discarding_prose(unknown):
    _, part, content = alias_fixture()
    content["sections"]["method"]["source_ids"] = [unknown]
    before = deepcopy(content)
    finalized = narrative.finalize(content, part)
    assert finalized["localized"]["zh"]["sections"]["method"]["evidence"] == []
    assert finalized["localized"]["en"]["sections"]["method"]["text"] == content["sections"]["method"]["text_en"]
    assert content == before


@pytest.mark.parametrize("form", ["canonical", "registered_alias", "mixed"])
def test_duplicate_references_are_deduplicated_in_frozen_order_without_changing_prose(form):
    _, part, content = alias_fixture()
    expected = part["source_reference_registry"]["s-1"]
    aliases = [key for key in part["source_reference_registry"] if key.startswith("s-1.")]
    if form == "canonical": refs = expected[::-1] * 12
    elif form == "registered_alias": refs = aliases[::-1] * 12 + ["s-1"]
    else: refs = expected[::-1] + aliases + ["s-1"]
    content["sections"]["method"]["source_ids"] = refs
    before = deepcopy((part, content))
    finalized = narrative.finalize(content, part)
    for locale in ("zh", "en"):
        method = finalized["localized"][locale]["sections"]["method"]
        assert method["source_ids"] == expected
        assert method["text"] == content["sections"]["method"]["text_" + locale]
    assert (part, content) == before


@pytest.mark.parametrize("count", [8, 9, 16])
def test_whole_block_alias_registry_keeps_its_original_eight_unit_bound(count):
    material = full_material()
    material["blocks"] = [{"id": "one-original-block", "label": "Original block", "text": "x" * (700 * count)}]
    part = narrative.prepare_part(evidence.prepare_parts(material)[0])
    assert len(part["source_units"]) == count
    expected = {"s-1." + str(index): [unit["id"]] for index, unit in enumerate(part["source_units"], 1)}
    if count <= 8: expected["s-1"] = [unit["id"] for unit in part["source_units"]]
    assert part["source_reference_registry"] == expected
