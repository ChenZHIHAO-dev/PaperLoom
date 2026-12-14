"""Human source review is audited, strictly validated and never chargeable.

All papers, users and responses are temporary offline fixtures. A reviewer note
is feedback, never an additional evidence source or a scientific guarantee.
"""

import hashlib
import json
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace

import pytest

from app.analysis import automatic, evidence, materials, provider, review, service
from app.db import connect
from test_analysis_automatic import PAPER_ID, app, settings, offline, put_paper, rows
from test_analysis_fulltext import cached


PRIVATE_NOTE = "PRIVATE-REVIEWER-NOTE-MUST-NOT-BE-PUBLIC"
PRIVATE_LIBRARY = "PRIVATE-LIBRARY-NOTE-MUST-STAY-PRIVATE"
SOURCE = "The controller uses 2 GPU workers. The reported delay is 4 ms."
ZH = "控制器采用 2 GPU 工作进程。"
EN = "The controller uses 2 GPU workers."


@pytest.fixture(autouse=True)
def no_transport(monkeypatch):
    monkeypatch.setattr(provider, "build_opener", lambda *args: pytest.fail("No model transport in human review"))
    monkeypatch.setattr(materials, "fetch_transport", lambda *args: pytest.fail("No acquisition in human review"))


def material(scope="full_text"):
    block = {"id": "pdf-page-7" if scope == "full_text" else "abstract-1", "text": SOURCE,
             "label": "PDF page 7" if scope == "full_text" else "Complete acquired abstract"}
    if scope == "full_text":
        block.update(page=7, url=f"https://arxiv.org/pdf/{PAPER_ID}v1#page=7")
    return {"title": "Synthetic source review fixture", "authors": ["Fixture Author"], "scope": scope,
            "blocks": [block], "source_hash": hashlib.sha256(SOURCE.encode()).hexdigest(),
            "paper_version": PAPER_ID + "v1", "abstract_is_excerpt": False,
            "metadata": {"coverage": scope, "format": "pdf" if scope == "full_text" else "abstract",
                         "source_url": f"https://arxiv.org/abs/{PAPER_ID}",
                         "parser_version": "fixture-review-v1", "fallback_reason": None}}


def dump(path):
    with connect(path) as db:
        return "\n".join(db.iterdump())


def has_table(path, name):
    with connect(path) as db:
        return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone())


def make_job(app, monkeypatch, scope="full_text"):
    config = replace(app.state.settings, analysis_enabled=False, analysis_bilingual=True,
                     analysis_max_chars=None, analysis_max_output_tokens=None)
    frozen = cached(monkeypatch, material(scope))
    calls, original = [], {}
    def generate(effective, request, language):
        calls.append(deepcopy(request))
        source_id = request["source_units"][0]["id"]
        content = {group: {field: {"status": "not_reported", "claims": []} for field in fields}
                   for group, fields in evidence.FIELDS.items()}
        content["sections"]["method"] = {"status": "supported", "claims": [
            {"text_zh": ZH, "text_en": EN, "source_ids": ["invalid-original-source-id"]},
            {"text_zh": "该控制器按来源所述方法处理数据。", "text_en": "The controller processes data using the described method.",
             "source_ids": [source_id]},
        ]}
        content["sections"]["validation"] = {"status": "supported", "claims": [
            {"text_zh": "作者报告的延迟为 4 ms。", "text_en": "The authors report delay of 4 ms.", "source_ids": [source_id]}]}
        original.update(deepcopy(content))
        return {"content": content, "usage": {"input_tokens": 70, "output_tokens": 30}}
    monkeypatch.setattr(service, "generate", generate)
    processed = automatic.process_batch(replace(config, analysis_enabled=True))
    assert len(processed) == len(calls) == 1
    job_id = processed[0]
    assert rows(config.database_path)[0]["status"] == "failed"
    monkeypatch.setattr(service, "generate", lambda *args: pytest.fail("Review must never call a model"))
    monkeypatch.setattr(materials, "prepare", lambda *args: pytest.fail("Review must never acquire material"))
    return SimpleNamespace(config=config, job_id=job_id, material=frozen, original=original, calls=calls)


@pytest.fixture
def failed_job(app, monkeypatch):
    return make_job(app, monkeypatch)


def document(job):
    draft = review.draft(job.config, PAPER_ID, job.job_id)
    source_id = evidence.prepare_parts(job.material)[0]["source_units"][0]["id"]
    return {"expected_digest": draft["digest"], "paper_version": draft["paper_version"],
            "source_hash": draft["source_hash"], "changes": [
                {"group": "sections", "field": "method", "claim_index": 0, "note": PRIVATE_NOTE,
                 "source_ids": [source_id], "text_zh": "根据所引原文，控制器采用 2 GPU 工作进程。",
                 "text_en": "According to the cited source, the controller uses 2 GPU workers."}],
            "summary": "Private source-review audit summary: " + PRIVATE_NOTE}


def test_draft_and_valid_publish_preview_do_not_create_tables_or_write(failed_job):
    job = failed_job
    before = dump(job.config.database_path)
    had_audit = has_table(job.config.database_path, "paper_analysis_reviews")
    draft = review.draft(job.config, PAPER_ID, job.job_id)
    assert draft["content"] == job.original and len(draft["digest"]) == 64
    assert draft["paper_version"] == job.material["paper_version"] and draft["source_hash"] == job.material["source_hash"]
    review.publish(job.config, PAPER_ID, job.job_id, document(job))
    assert dump(job.config.database_path) == before
    assert has_table(job.config.database_path, "paper_analysis_reviews") == had_audit
    assert len(job.calls) == 1


def test_publish_preserves_raw_responses_budget_other_papers_and_private_user_records(failed_job):
    job, path = failed_job, failed_job.config.database_path
    other = put_paper(path, "2611.81999")
    with connect(path) as db:
        user_id = db.execute("SELECT id FROM users ORDER BY id LIMIT 1").fetchone()[0]
        db.execute("INSERT INTO library VALUES(?,?,?,?,?)", (user_id, PAPER_ID, 0, PRIVATE_LIBRARY, 12345))
        db.execute("INSERT INTO analysis_jobs VALUES(?,?,?,?,?,?,?,?,?,?)",
                   ("unrelated-private-job", user_id, PAPER_ID, "private-cache", "completed",
                    json.dumps({"scope": "excerpt", "excerpt": PRIVATE_LIBRARY}), service.stamp(), service.stamp(),
                    json.dumps({"private_result": PRIVATE_LIBRARY}), None))
        db.execute("INSERT INTO paper_analysis_jobs VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                   ("unrelated-public-job", other["id"], "zh", "unrelated-public-cache", "queued", "{}",
                    json.dumps(material()), "{}", service.stamp(), service.stamp(), None, None))
    protected = {table: rows(path, table) for table in ("papers", "library", "users", "preferences", "sessions",
        "analysis_jobs", "paper_fulltexts", "paper_analysis_attempts", "analysis_call_reservations")}
    unrelated = next(row for row in rows(path) if row["id"] == "unrelated-public-job")
    doc = document(job)
    review.publish(job.config, PAPER_ID, job.job_id, doc, apply=True)
    assert {table: rows(path, table) for table in protected} == protected
    assert next(row for row in rows(path) if row["id"] == "unrelated-public-job") == unrelated
    audits = rows(path, "paper_analysis_reviews")
    assert len(audits) == 1 and audits[0]["job_id"] == job.job_id and audits[0]["paper_id"] == PAPER_ID
    assert json.loads(audits[0]["document"]) == doc
    assert json.loads(audits[0]["draft"]) == job.original
    for language, text in (("zh", doc["changes"][0]["text_zh"]), ("en", doc["changes"][0]["text_en"])):
        state = automatic.reading_status(job.config, PAPER_ID, language)
        public = state["analysis"]
        assert state["status"] == public["status"] == "completed" and public["id"] == job.job_id
        assert public["review_status"] == "source_reviewed" and public["review_id"] == audits[0]["id"]
        assert public["reviewed_at"] and public["error_code"] is None
        assert "failure_detail" not in public and "failure_reason" not in public
        fragments = public["result"]["sections"]["method"]["fragments"]
        assert fragments[0]["text"] == text
        assert fragments[1]["text"] == job.original["sections"]["method"]["claims"][1]["text_" + language]
        assert fragments[1]["source_ids"] == job.original["sections"]["method"]["claims"][1]["source_ids"]
        citation = fragments[0]["evidence"][0]
        assert citation["quote"] == SOURCE and citation["page"] == 7 and citation["url"].endswith("#page=7")
        assert PRIVATE_NOTE not in json.dumps(state) and PRIVATE_LIBRARY not in json.dumps(state)
    assert len(job.calls) == 1


def test_repeat_same_review_is_idempotent_and_a_different_review_cannot_overwrite_it(failed_job):
    job = failed_job
    doc = document(job)
    review.publish(job.config, PAPER_ID, job.job_id, doc, apply=True)
    before = dump(job.config.database_path)
    review.publish(job.config, PAPER_ID, job.job_id, doc, apply=True)
    assert dump(job.config.database_path) == before
    different = deepcopy(doc)
    different["summary"] += " A different review must be explicit."
    with pytest.raises(review.ReviewError) as caught:
        review.publish(job.config, PAPER_ID, job.job_id, different, apply=True)
    assert caught.value.code == "review_already_published"
    assert dump(job.config.database_path) == before and len(job.calls) == 1


@pytest.mark.parametrize("violation", ["source_id", "number", "language", "field", "extra_quote", "duplicate_target",
    "digest", "paper_version", "source_hash", "boolean_index", "negative_index", "empty_changes", "note_only"])
def test_invalid_review_cannot_publish_or_leave_partial_writes(failed_job, violation):
    job = failed_job
    doc = document(job)
    change = doc["changes"][0]
    if violation == "source_id": change["source_ids"] = ["invented-source-id"]
    elif violation == "number": change.update(text_zh="控制器采用 99 GPU 工作进程。", text_en="The controller uses 99 GPU workers.")
    elif violation == "language": change["text_zh"] = EN
    elif violation == "field": change["field"] = "unknown"
    elif violation == "extra_quote": change["quote"] = "A reviewer note cannot become original source text."
    elif violation == "duplicate_target": doc["changes"].append(deepcopy(change))
    elif violation == "digest": doc["expected_digest"] = "0" * 64
    elif violation == "paper_version": doc["paper_version"] = PAPER_ID + "v99"
    elif violation == "source_hash": doc["source_hash"] = "different-original-source"
    elif violation == "boolean_index": change["claim_index"] = True
    elif violation == "negative_index": change["claim_index"] = -1
    elif violation == "empty_changes": doc["changes"] = []
    else:
        for key in ("source_ids", "text_zh", "text_en"): change.pop(key)
    before = dump(job.config.database_path)
    with pytest.raises((review.ReviewError, provider.ProviderError)):
        review.publish(job.config, PAPER_ID, job.job_id, doc, apply=True)
    assert dump(job.config.database_path) == before and len(job.calls) == 1


def test_human_approval_cannot_hide_an_unselected_invalid_claim(failed_job):
    job = failed_job
    with connect(job.config.database_path) as db:
        response = json.loads(db.execute("SELECT response FROM paper_analysis_attempts WHERE job_id=?", (job.job_id,)).fetchone()[0])
        response["content"]["sections"]["method"]["claims"][1].update(
            text_zh="该控制器采用 99 GPU 工作进程。", text_en="The controller uses 99 GPU workers.")
        db.execute("UPDATE paper_analysis_attempts SET response=? WHERE job_id=?", (json.dumps(response), job.job_id))
    doc = document(job)
    before = dump(job.config.database_path)
    with pytest.raises(evidence.EvidenceError) as caught:
        review.publish(job.config, PAPER_ID, job.job_id, doc, apply=True)
    assert caught.value.detail["field"] == "method" and caught.value.detail["claim_index"] == 1
    assert dump(job.config.database_path) == before


@pytest.mark.parametrize("no_change", ["empty_changes", "identical_values"])
def test_a_valid_original_draft_still_requires_an_actual_documented_change(failed_job, no_change):
    job = failed_job
    source_id = evidence.prepare_parts(job.material)[0]["source_units"][0]["id"]
    with connect(job.config.database_path) as db:
        response = json.loads(db.execute("SELECT response FROM paper_analysis_attempts WHERE job_id=?", (job.job_id,)).fetchone()[0])
        original = response["content"]["sections"]["method"]["claims"][0]
        original["source_ids"] = [source_id]
        db.execute("UPDATE paper_analysis_attempts SET response=? WHERE job_id=?", (json.dumps(response), job.job_id))
    doc = document(job)
    assert review.draft(job.config, PAPER_ID, job.job_id)["diagnostics"] == []
    if no_change == "empty_changes":
        doc["changes"] = []
    else:
        doc["changes"][0].update(deepcopy(original))
    before = dump(job.config.database_path)
    with pytest.raises(review.ReviewError):
        review.publish(job.config, PAPER_ID, job.job_id, doc, apply=True)
    assert dump(job.config.database_path) == before


@pytest.mark.parametrize("attribute,value", [("paper_version", PAPER_ID + "v2"), ("source_hash", "new-material-fingerprint")])
def test_material_changed_after_draft_cannot_publish_old_review(failed_job, attribute, value):
    job = failed_job
    doc = document(job)
    job.material[attribute] = value
    before = dump(job.config.database_path)
    with pytest.raises(review.ReviewError):
        review.publish(job.config, PAPER_ID, job.job_id, doc, apply=True)
    assert dump(job.config.database_path) == before


def test_a_new_recorded_response_invalidates_an_old_review_document(failed_job):
    job = failed_job
    doc = document(job)
    with connect(job.config.database_path) as db:
        response = json.loads(db.execute("SELECT response FROM paper_analysis_attempts WHERE job_id=?", (job.job_id,)).fetchone()[0])
        response["content"]["sections"]["method"]["claims"][1].update(
            text_zh="作者描述控制器如何处理来源数据。", text_en="The authors describe how the controller processes source data.")
        db.execute("UPDATE paper_analysis_attempts SET response=? WHERE job_id=?", (json.dumps(response), job.job_id))
    assert review.draft(job.config, PAPER_ID, job.job_id)["digest"] != doc["expected_digest"]
    before = dump(job.config.database_path)
    with pytest.raises(review.ReviewError):
        review.publish(job.config, PAPER_ID, job.job_id, doc, apply=True)
    assert dump(job.config.database_path) == before


def test_private_excerpt_job_is_never_a_public_review_target(failed_job):
    job, path = failed_job, failed_job.config.database_path
    doc = document(job)
    with connect(path) as db:
        user_id = db.execute("SELECT id FROM users ORDER BY id LIMIT 1").fetchone()[0]
        db.execute("INSERT INTO analysis_jobs VALUES(?,?,?,?,?,?,?,?,?,?)",
                   ("private-excerpt-target", user_id, PAPER_ID, "private-cache", "failed", json.dumps({"scope": "excerpt"}),
                    service.stamp(), service.stamp(), None, "invalid_model_output"))
    before = dump(path)
    for action in (lambda: review.draft(job.config, PAPER_ID, "private-excerpt-target"),
                   lambda: review.publish(job.config, PAPER_ID, "private-excerpt-target", doc, apply=True)):
        with pytest.raises(review.ReviewError): action()
    assert dump(path) == before


@pytest.mark.parametrize("invalid", ["excerpt", "empty_blocks", "incomplete_coverage"])
def test_review_cannot_relabel_unreliable_material_as_a_complete_public_source(failed_job, invalid):
    job = failed_job
    if invalid == "excerpt":
        job.material.update(scope="excerpt", abstract_is_excerpt=True)
        job.material["metadata"].update(coverage="excerpt", format="abstract")
    elif invalid == "empty_blocks": job.material["blocks"] = []
    else: job.material["metadata"]["coverage"] = "partial"
    with connect(job.config.database_path) as db:
        db.execute("UPDATE paper_analysis_jobs SET material=? WHERE id=?", (json.dumps(job.material), job.job_id))
        frozen_part = json.loads(db.execute("SELECT material FROM paper_analysis_parts WHERE job_id=?", (job.job_id,)).fetchone()[0])
        frozen_part.update({key: deepcopy(job.material[key]) for key in ("scope", "abstract_is_excerpt", "blocks", "metadata")})
        db.execute("UPDATE paper_analysis_parts SET material=? WHERE job_id=?", (json.dumps(frozen_part), job.job_id))
    before = dump(job.config.database_path)
    with pytest.raises(review.ReviewError): review.draft(job.config, PAPER_ID, job.job_id)
    assert dump(job.config.database_path) == before


def test_complete_acquired_abstract_review_keeps_abstract_coverage_without_pdf_claims(app, monkeypatch):
    job = make_job(app, monkeypatch, scope="abstract")
    doc = document(job)
    review.publish(job.config, PAPER_ID, job.job_id, doc, apply=True)
    public = automatic.reading_status(job.config, PAPER_ID, "zh")["analysis"]
    assert public["status"] == "completed" and public["material_scope"] == "abstract"
    assert public["material_metadata"]["coverage"] == "abstract"
    assert "page" not in public["result"]["sections"]["method"]["evidence"][0]
    assert len(job.calls) == 1


def test_not_sent_guard_history_is_preserved_without_changing_review_draft_or_publish(failed_job):
    job, path = failed_job, failed_job.config.database_path
    baseline = review.draft(job.config, PAPER_ID, job.job_id)
    doc = document(job)
    ledger = rows(path, "analysis_call_reservations")
    with connect(path) as db:
        db.execute("INSERT INTO paper_analysis_attempts VALUES(?,?,?,?,?,?,?,?,?)",
                   (job.job_id, 0, -1, json.dumps({"guard": "material_changed_before_transport"}), None,
                    json.dumps([{"reason": "not_sent"}]), "not_sent", service.stamp(), service.stamp()))
    audit = rows(path, "paper_analysis_attempts")
    before = dump(path)
    draft = review.draft(job.config, PAPER_ID, job.job_id)
    assert draft["content"] == baseline["content"] and draft["digest"] == baseline["digest"]
    review.publish(job.config, PAPER_ID, job.job_id, doc)
    assert dump(path) == before
    review.publish(job.config, PAPER_ID, job.job_id, doc, apply=True)
    assert automatic.reading_status(job.config, PAPER_ID, "zh")["status"] == "completed"
    assert rows(path, "paper_analysis_attempts") == audit
    assert rows(path, "analysis_call_reservations") == ledger and len(job.calls) == 1


@pytest.mark.parametrize("invalid", ["gap", "extra", "missing_first_response", "invalid_response_json",
    "malformed_first_response", "malformed_repair"])
def test_ignoring_not_sent_does_not_relax_real_attempt_chain_integrity(failed_job, invalid):
    job, path = failed_job, failed_job.config.database_path
    doc = document(job)
    with connect(path) as db:
        original = dict(db.execute("SELECT * FROM paper_analysis_attempts WHERE job_id=?", (job.job_id,)).fetchone())
        db.execute("INSERT INTO paper_analysis_attempts VALUES(?,?,?,?,?,?,?,?,?)",
                   (job.job_id, 0, -1, "{}", None, "[]", "not_sent", service.stamp(), service.stamp()))
        if invalid in {"missing_first_response", "invalid_response_json", "malformed_first_response"}:
            malformed = {"missing_first_response": None, "invalid_response_json": '{"content":',
                "malformed_first_response": json.dumps({"content": "A real response needs the complete structured object."})}[invalid]
            db.execute("UPDATE paper_analysis_attempts SET response=? WHERE job_id=? AND attempt_index=0",
                       (malformed, job.job_id))
        else:
            indexes = [2] if invalid == "gap" else [1, 2] if invalid == "extra" else [1]
            for index in indexes:
                request = json.loads(original["request"])
                request["repair_targets"] = [{"group": "sections", "field": "method", "claim_index": 0}]
                response = {"content": {"repairs": []}, "usage": {}}
                db.execute("INSERT INTO paper_analysis_attempts VALUES(?,?,?,?,?,?,?,?,?)",
                           (job.job_id, 0, index, json.dumps(request), json.dumps(response), "[]", "failed",
                            service.stamp(), service.stamp()))
    before = dump(path)
    for action in (lambda: review.draft(job.config, PAPER_ID, job.job_id),
                   lambda: review.publish(job.config, PAPER_ID, job.job_id, doc, apply=True)):
        with pytest.raises(review.ReviewError):
            action()
    assert dump(path) == before and len(job.calls) == 1
