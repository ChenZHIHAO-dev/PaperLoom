"""Frozen-source coverage and locators, without legacy factual truth gates."""
import json
from copy import deepcopy

import pytest

from app.analysis import evidence, narrative, provider


def full_material():
    return {
        "title": "Synthetic frozen-source fixture", "authors": ["Fixture Author"],
        "scope": "full_text", "paper_version": "fixture-v1", "source_hash": "fixture-source-hash",
        "abstract_is_excerpt": False,
        "blocks": [
            {"id": "page-3", "page": 3, "url": "https://arxiv.org/pdf/2611.81000v1#page=3",
             "label": "PDF page 3", "text": "Original exact text 2.5 ms.\r\n" + "原始段落和空白完整保留。\n" * 95},
            {"id": "page-4", "page": 4, "url": "https://arxiv.org/pdf/2611.81000v1#page=4",
             "label": "PDF page 4", "text": "Original second page.\n" + "Source characters including α, β and 🙂.\n" * 55},
        ],
    }


def assert_complete_coverage(material, units):
    for block in material["blocks"]:
        selected = [unit for unit in units if unit["block_id"] == block["id"]]
        assert "".join(unit["text"] for unit in selected) == block["text"]
        cursor = 0
        for unit in selected:
            assert unit["start"] == cursor and unit["end"] > cursor
            assert unit["text"] == block["text"][unit["start"]:unit["end"]]
            assert unit["url"] == block["url"] and unit["page"] == block["page"]
            cursor = unit["end"]
        assert cursor == len(block["text"])


def test_source_units_cover_every_original_character_and_keep_real_page_locators():
    material = full_material()
    before = deepcopy(material)
    units = evidence.source_units(material)
    assert_complete_coverage(material, units)
    assert len({unit["id"] for unit in units}) == len(units)
    assert material == before and evidence.source_units(material) == units


@pytest.mark.parametrize("maximum", [None, 0, 1000])
def test_parts_preserve_complete_large_document_and_frozen_offset_coverage(maximum):
    material = full_material()
    before = deepcopy(material)
    parts = evidence.prepare_parts(material, maximum)
    units = [unit for part in parts for unit in part["source_units"]]
    assert_complete_coverage(material, units)
    for part in parts:
        assert evidence._units(part)
        sent = evidence.request_material(part)
        assert "blocks" not in sent
        assert sent["source_units"] == part["source_units"]
        if maximum:
            assert sum(len(unit["text"]) for unit in part["source_units"]) <= maximum
    assert material == before


@pytest.mark.parametrize("property", ["text", "start", "end", "page", "url", "id"])
def test_frozen_units_reject_changed_text_offsets_and_locators(property):
    part = evidence.prepare_parts(full_material())[0]
    first = part["source_units"][0]
    first[property] = first[property] + 1 if isinstance(first[property], int) else first[property] + "-changed"
    with pytest.raises(evidence.EvidenceError) as caught:
        evidence._units(part)
    assert caught.value.detail["reason"] == "invalid_source_unit"


@pytest.mark.parametrize("property", ["paper_version", "source_hash"])
def test_an_original_source_id_cannot_be_reused_under_a_changed_version(property):
    part = evidence.prepare_parts(full_material())[0]
    part[property] += "-changed"
    with pytest.raises(evidence.EvidenceError):
        evidence._units(part)


@pytest.mark.parametrize("damage", ["empty_units", "duplicate_unit", "missing_block"])
def test_empty_or_duplicated_frozen_units_are_not_a_valid_material(damage):
    part = evidence.prepare_parts(full_material())[0]
    if damage == "empty_units": part["source_units"] = []
    elif damage == "duplicate_unit": part["source_units"].append(deepcopy(part["source_units"][0]))
    else: part["blocks"] = []
    with pytest.raises(evidence.EvidenceError):
        evidence._units(part)


def test_an_incomplete_ordered_unit_set_cannot_be_sent_as_a_whole_document():
    part = narrative.prepare_part(evidence.prepare_parts(full_material())[0])
    part["source_units"].pop()
    with pytest.raises(provider.ProviderError):
        narrative.request(part)


@pytest.mark.parametrize("maximum", [-1, True, "1000"])
def test_invalid_input_bound_is_rejected_before_preparing_source_parts(maximum):
    with pytest.raises(evidence.EvidenceError):
        evidence.prepare_parts(full_material(), maximum)


def test_duplicate_block_identity_is_not_silently_folded_into_another_source():
    material = full_material()
    material["blocks"][1]["id"] = material["blocks"][0]["id"]
    with pytest.raises(evidence.EvidenceError):
        evidence.source_units(material)
