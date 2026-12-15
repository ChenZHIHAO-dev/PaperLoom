"""Read saved bilingual results; no retired bilingual-generation API is needed."""
import json
from copy import deepcopy

import pytest

from app.analysis import automatic, narrative, service


QUOTE = "Original-language quotation stays unchanged.\nThe authors describe their method."
ZH = "作者介绍研究方法，并说明实验条件与结果。"
EN = "The authors describe the method, its experimental conditions and its reported result."


def saved_row(review_status):
    quote = {"block_id": "legacy-block-1", "source_id": "legacy-source-1", "quote": QUOTE,
             "page": 7, "url": "https://arxiv.org/pdf/2611.81000v1#page=7", "start": 0, "end": len(QUOTE)}
    block = {"id": "legacy-block-1", "label": "PDF page 7", "text": QUOTE,
             "page": 7, "url": quote["url"]}
    outputs = {}
    for language, text in (("zh", ZH), ("en", EN)):
        outputs[language] = {"sections": {field: {"status": "supported", "text": text,
            "evidence": [deepcopy(quote)], "fragments": [{"text": text, "evidence": [deepcopy(quote)],
            "source_ids": [quote["source_id"]]}]} for field in service.FIELDS},
            "conditions": {field: {"status": "not_reported", "text": "", "evidence": []}
                           for field in service.CONDITIONS}, "material_blocks": [deepcopy(block)]}
    policy = {"auto_review": {"workflow": "api-review-v1"} if review_status == "automated_review_passed" else None}
    if review_status == "ai_generated": policy["narrative"] = narrative.policy()
    return {"id": "saved-history", "paper_id": "2611.81000", "language": "zh", "status": "completed",
            "created_at": "2026-12-01T00:00:00+00:00", "updated_at": "2026-12-01T00:00:00+00:00",
            "error_code": None, "policy": json.dumps(policy),
            "data": json.dumps({"language": "zh", "review_status": review_status,
                "material_scope": "full_text", "material_is_excerpt": False}),
            "result": json.dumps({**outputs["zh"], "localizations": outputs}, ensure_ascii=False)}


@pytest.mark.parametrize("review_status", ["automated_review_passed", "source_reviewed", "ai_generated"])
@pytest.mark.parametrize("language,text", [("zh", ZH), ("en", EN)])
def test_saved_bilingual_projection_preserves_original_quotes_and_legacy_fragments(monkeypatch, review_status, language, text):
    row = saved_row(review_status)
    before = deepcopy(row)
    monkeypatch.setattr(service, "generate", lambda *args: pytest.fail("Reading a saved locale must never call a model"))
    projected = automatic.localized_job(row, language, True)
    assert projected["status"] == "completed" and projected["language"] == language
    assert projected["review_status"] == review_status
    assert projected["available_languages"] == ["zh", "en"]
    method = projected["result"]["sections"]["method"]
    assert method["text"] == text and method["fragments"][0]["text"] == text
    assert method["evidence"][0]["quote"] == QUOTE
    assert method["evidence"][0]["page"] == 7
    assert method["fragments"][0]["evidence"] == method["evidence"]
    assert row == before


@pytest.mark.parametrize("review_status", ["automated_review_passed", "source_reviewed", "ai_generated"])
@pytest.mark.parametrize("status", ["failed", "interrupted", "queued", "running"])
def test_unfinished_or_failed_historical_rows_do_not_publish_a_saved_partial_draft(review_status, status):
    row = saved_row(review_status)
    row["status"] = status
    before = deepcopy(row)
    assert automatic.public_job(row)["result"] is None
    assert automatic.localized_job(row, "en", True)["result"] is None
    assert row == before


@pytest.mark.parametrize("review_status", ["automated_review_passed", "source_reviewed", "ai_generated"])
def test_stale_completed_row_keeps_history_but_does_not_show_old_material_as_current(review_status):
    row = saved_row(review_status)
    before = deepcopy(row)
    projected = automatic.localized_job(row, "en", True, stale=True)
    assert projected["stale"] is True and projected["result"] is None
    assert row == before


@pytest.mark.parametrize("review_status", ["automated_review_passed", "source_reviewed", "ai_generated"])
def test_missing_saved_english_is_not_replaced_with_chinese_or_a_new_translation(review_status, monkeypatch):
    row = saved_row(review_status)
    result = json.loads(row["result"])
    result["localizations"].pop("en")
    row["result"] = json.dumps(result)
    before = deepcopy(row)
    monkeypatch.setattr(service, "generate", lambda *args: pytest.fail("Missing locale must remain unavailable"))
    projected = automatic.localized_job(row, "en", True)
    assert projected["status"] == "language_review_required" and projected["result"] is None
    assert row == before
