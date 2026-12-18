"""离线验收版本绑定的全文双语对照和划词翻译。"""

import json
import uuid
from urllib.parse import quote

import pytest

from app.analysis import materials
from app.analysis.provider import ProviderError
from app.analysis import control_settings, provider
from app.db import connect
from app.reader import documents, state, translation_service
from test_analysis_management import (
    ALICE_KEY, PAPER_ID, HeldExecutor, config, harness, save, setup_user,
)
from test_chat_documents import pdf_bytes


ROOT = "/api/v1/reader-translations"
READER = "/api/v1/reader"
FIRST = "The controller covers 20 mm and retains 95 percent of the observations."
SECOND = "A separate evaluation reports 12 trials."
USAGE = {"input_tokens": 11, "output_tokens": 9}


@pytest.fixture
def translations(harness, monkeypatch):
    harness.app.state.translation_executor.shutdown(wait=True)
    executor = HeldExecutor()
    harness.app.state.translation_executor = executor
    harness.translation_executor = executor
    harness.translation_calls = []
    harness.translation_response = None

    def reply(settings, messages, *, on_delta=None):
        data = json.loads(messages[1]["content"])
        harness.translation_calls.append((settings, messages[0]["content"], data))
        if harness.translation_response:
            return harness.translation_response(data)
        if "pages" in data:
            result = {"translations": [{"page": row["page"], "text": f"译文 {row['page']}"}
                                       for row in data["pages"]]}
        else:
            result = {"text": "选中文字译文"}
        return {"content": json.dumps(result, ensure_ascii=False), "usage": USAGE, "finish_reason": "stop"}

    monkeypatch.setattr(translation_service, "reply", reply)
    return harness


def _upload(harness, *texts):
    owner = harness.clients["alice"]
    response = owner.post("/api/v1/library/local", content=pdf_bytes(*texts),
                          headers={"Content-Type": "application/pdf", "X-Filename": quote("阅读.pdf")})
    assert response.status_code == 201, response.text
    identifier = response.json()["item"]["id"]
    return "local/" + identifier


def _snapshot(harness, path, user="alice"):
    response = harness.clients[user].get(f"{READER}/{path}")
    assert response.status_code == 200, response.text
    return response.json()["document"]


def _overview(harness, path, document, page=1, language="zh", user="alice"):
    return harness.clients[user].get(f"{ROOT}/{path}",
                                     params={"version": document["version"], "language": language, "page": page})


def _body(document, mode, page=None, quote_text=None, language="zh"):
    value = {"version": document["version"], "language": language, "mode": mode,
             "request_id": str(uuid.uuid4())}
    if page is not None:
        value["page"] = page
    if quote_text is not None:
        value["quote"] = quote_text
    return value


def _post(harness, path, value, code=202, user="alice"):
    response = harness.clients[user].post(f"{ROOT}/{path}", json=value)
    assert response.status_code == code, response.text
    return response.json()


def _job(harness, identifier, user="alice"):
    response = harness.clients[user].get(ROOT + "/jobs/" + identifier)
    assert response.status_code == 200, response.text
    return response.json()


def _drive(harness):
    harness.translation_executor.run_all()


def _ledger(harness, job_id):
    with connect(harness.settings.database_path) as db:
        return [row["status"] for row in db.execute("""
            SELECT status FROM analysis_call_reservations WHERE owner_type='translation' AND job_id=?
        """, (job_id,))]


def test_local_page_all_blank_and_cached_requests_share_personal_allowance(translations):
    t = translations
    setup_user(t, daily_requests=2)
    path = _upload(t, FIRST, SECOND, "")
    document = _snapshot(t, path)
    initial = _overview(t, path, document).json()
    assert initial["format"] == "pdf" and initial["total_pages"] == 3
    assert initial["translated_pages"] == [] and initial["unavailable_pages"] == [] and initial["job"] is None
    assert not t.translation_calls and config(t)["budget"]["used"] == 0

    body = _body(document, "page", 1)
    task = _post(t, path, body)
    assert task["status"] == "queued" and task["can_cancel"]
    assert _post(t, path, body)["id"] == task["id"]
    assert _post(t, path, _body(document, "page", 1))["id"] == task["id"]
    assert _post(t, path, {**body, "page": 2}, 409)["detail"]["code"] == "translation_request_conflict"
    assert t.clients["bob"].get(ROOT + "/jobs/" + task["id"]).status_code == 404
    assert _overview(t, path, document, user="bob").status_code == 404
    assert _post(t, path, _body(document, "all"), 409)["detail"]["code"] == "translation_busy"
    assert _ledger(t, task["id"]) == ["reserved"]
    assert config(t)["budget"]["reserved"] == 1
    _drive(t)
    assert _job(t, task["id"])["status"] == "completed"
    assert t.translation_calls[0][0].analysis_api_key == ALICE_KEY
    assert "Simplified Chinese" in t.translation_calls[0][1]
    assert t.translation_calls[0][2] == {"pages": [{"page": 1, "text": FIRST}]}
    shown = _overview(t, path, document).json()
    assert shown["translation"] == {"page": 1, "source_text": FIRST, "text": "译文 1"}
    assert shown["translated_pages"] == [1]
    cached = _post(t, path, _body(document, "page", 1))
    assert cached["status"] == "completed" and _ledger(t, cached["id"]) == []
    assert len(t.translation_calls) == 1

    task = _post(t, path, _body(document, "all"))
    _drive(t)
    assert len(t.translation_calls) == 2
    assert t.translation_calls[1][2] == {"pages": [{"page": 2, "text": SECOND}]}
    assert _job(t, task["id"])["unavailable_pages"] == [3]
    shown = _overview(t, path, document, 2).json()
    assert shown["translated_pages"] == [1, 2] and shown["unavailable_pages"] == [3]
    assert shown["translation"]["source_text"] == SECOND
    assert shown["budget"]["remaining"] == 0
    assert _overview(t, path, document, 3).json()["translation"] is None
    assert _post(t, path, _body(document, "all"))["status"] == "completed"
    english = _overview(t, path, document, language="en").json()
    assert english["translated_pages"] == [] and english["unavailable_pages"] == [3]
    assert _post(t, path, _body(document, "page", 3, language="en"))["status"] == "completed"
    assert _post(t, path, _body(document, "page", 1, language="en"), 429)["detail"]["code"] == "daily_budget_exhausted"
    assert config(t, "bob")["budget"]["used"] == 0 and len(t.translation_calls) == 2


def test_selection_only_sends_selected_text_and_reuses_result_without_configuration(translations):
    t = translations
    path = _upload(t, FIRST, SECOND)
    document = _snapshot(t, path)
    quote_text = "covers 20 mm"
    value = _body(document, "selection", 1, quote_text, "en")
    assert _post(t, path, value, 409)["detail"]["code"] == "analysis_unconfigured"
    setup_user(t, daily_requests=1)
    task = _post(t, path, value)
    duplicate = _post(t, path, _body(document, "selection", 1, quote_text, "en"))
    assert duplicate["id"] == task["id"]
    _drive(t)
    finished = _job(t, task["id"])
    assert finished["text"] == "选中文字译文" and finished["source_text"] == quote_text
    assert "English" in t.translation_calls[0][1]
    assert t.translation_calls[0][2] == {"text": quote_text}
    assert _overview(t, path, document, language="en").json()["job"] is None
    save(t, api_base_url="")
    cached = _post(t, path, _body(document, "selection", 1, quote_text, "en"))
    assert cached == finished
    assert len(t.translation_calls) == 1
    assert t.clients["bob"].post(ROOT + "/jobs/" + finished["id"] + "/cancel").status_code == 404

    # Removing the original prevents a reader from reopening an old version,
    # while the private task history remains readable by its owner.
    assert t.clients["alice"].delete("/api/v1/library/" + path).status_code == 204
    assert _overview(t, path, document).status_code == 404
    assert _job(t, task["id"]) == finished
    assert t.clients["bob"].get(ROOT + "/jobs/" + task["id"]).status_code == 404


def test_cloud_uses_only_cached_registered_pdf_and_exact_linked_version(translations):
    t = translations
    setup_user(t)
    cloud = "cloud/" + PAPER_ID
    with connect(t.settings.database_path) as db:
        paper = state.paper(db, t.users["alice"]["id"], "cloud", PAPER_ID)
    data = pdf_bytes(FIRST, SECOND)
    descriptor, content = documents._pdf({"url": "https://arxiv.org/pdf/" + PAPER_ID,
                                          "content_type": "application/pdf", "body": data},
                                         "https://arxiv.org/pdf/" + PAPER_ID, PAPER_ID)
    documents._store(t.settings, paper, "pdf", descriptor, content, None)
    document = _snapshot(t, cloud)
    assert document["version"] == descriptor["version"]
    task = _post(t, cloud, _body(document, "all"))
    _drive(t)
    assert t.translation_calls[0][2] == {"pages": [{"page": 1, "text": FIRST}, {"page": 2, "text": SECOND}]}
    assert _job(t, task["id"])["pages"] == [1, 2]
    assert _overview(t, cloud, document, user="bob").json()["translated_pages"] == []

    local = _upload(t, "A private original associated with the public article.")
    link_url = f"{READER}/{cloud}/link"
    linked = t.clients["alice"].put(link_url, json={"local_id": local.split("/")[1]}).json()["document"]
    selection = _post(t, cloud, _body(linked, "selection", 1, "private original"))
    _drive(t)
    pending = _post(t, cloud, _body(linked, "page", 1))
    assert t.clients["alice"].put(link_url, json={"local_id": None}).is_success
    assert _overview(t, cloud, linked).status_code == 409
    _drive(t)
    assert _job(t, pending["id"])["error_code"] == "reader_document_changed"
    assert _ledger(t, pending["id"]) == ["released"] and len(t.translation_calls) == 2
    assert _post(t, cloud, _body(linked, "page", 1), 409)["detail"]["code"] == "reader_document_changed"
    assert _job(t, selection["id"])["source_text"] == "private original"
    assert t.clients["bob"].get(ROOT + "/jobs/" + selection["id"]).status_code == 404


def test_html_and_excerpt_scopes_and_selection_version_guard(translations):
    t = translations
    setup_user(t)
    cloud = "cloud/" + PAPER_ID
    t.material[PAPER_ID]["metadata"]["format"] = "html"
    t.material[PAPER_ID]["blocks"] = [
        {"id": "html-1", "text": "Research motivation and a complete paragraph.", "label": "Introduction", "url": ""},
        {"id": "html-2", "text": "Experiment uses 12 trials.", "label": "Evaluation", "url": ""},
    ]
    document = _snapshot(t, cloud)
    assert document["format"] == "html"
    assert _post(t, cloud, _body(document, "selection", 2, "Different text"), 422)["detail"]["code"] == "reader_invalid_anchor"
    task = _post(t, cloud, _body(document, "all"))
    _drive(t)
    assert len(t.translation_calls[0][2]["pages"]) == 2
    assert _job(t, task["id"])["pages"] == [1, 2]
    t.material[PAPER_ID]["metadata"]["format"] = "pdf"
    with connect(t.settings.database_path) as db:
        db.execute("UPDATE papers SET data=json_set(data,'$.abstract',?,'$.abstract_is_excerpt',1) WHERE id=?",
                   ("This is the available excerpt.", PAPER_ID))
    excerpt = _snapshot(t, cloud)
    assert excerpt["format"] == "excerpt"
    assert _overview(t, cloud, document).status_code == 409
    task = _post(t, cloud, _body(excerpt, "page", 1))
    _drive(t)
    assert t.translation_calls[-1][2] == {"pages": [{"page": 1, "text": "This is the available excerpt."}]}
    shown = _overview(t, cloud, excerpt).json()
    assert shown["format"] == "excerpt" and shown["total_pages"] == 1 and shown["job"]["id"] == task["id"]


def test_structural_failure_retains_charge_without_partial_output_and_explicit_retry(translations):
    t = translations
    setup_user(t, daily_requests=2)
    path = _upload(t, FIRST, SECOND)
    document = _snapshot(t, path)
    t.translation_response = lambda data: {"content": '{"translations":[{"page":1,"text":"Partial"}]}', "usage": USAGE}
    value = _body(document, "all")
    task = _post(t, path, value)
    _drive(t)
    assert _job(t, task["id"])["error_code"] == "translation_invalid_output"
    assert _ledger(t, task["id"]) == ["failed"]
    assert _overview(t, path, document).json()["translated_pages"] == []
    assert _post(t, path, value)["id"] == task["id"]
    assert len(t.translation_calls) == 1
    t.translation_response = None
    retry = _post(t, path, _body(document, "all"))
    _drive(t)
    assert _job(t, retry["id"])["status"] == "completed" and len(t.translation_calls) == 2
    with connect(t.settings.database_path) as db:
        row = db.execute("SELECT usage FROM reader_translation_jobs WHERE id=?", (task["id"],)).fetchone()
    assert json.loads(row["usage"])["total_tokens"] == 20


def test_cancel_interruption_and_limits_release_unsent_only(translations, monkeypatch):
    t = translations
    setup_user(t, daily_requests=2)
    path = _upload(t, FIRST, SECOND)
    document = _snapshot(t, path)
    task = _post(t, path, _body(document, "page", 1))
    cancelled = t.clients["alice"].post(ROOT + "/jobs/" + task["id"] + "/cancel")
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "cancelled"
    _drive(t)
    assert not t.translation_calls and _ledger(t, task["id"]) == ["released"]

    monkeypatch.setattr(materials, "MAX_PAGES", 1)
    task = _post(t, path, _body(document, "all"))
    _drive(t)
    assert _job(t, task["id"])["error_code"] == "translation_document_too_large"
    assert not t.translation_calls and _ledger(t, task["id"]) == ["released"]

    monkeypatch.setattr(materials, "MAX_PAGES", 100)
    monkeypatch.setattr(materials, "MAX_TEXT_CHARS", len(FIRST) + 1)
    too_large = _post(t, path, _body(document, "all"))
    _drive(t)
    assert _job(t, too_large["id"])["error_code"] == "translation_document_too_large"
    assert not t.translation_calls and _ledger(t, too_large["id"]) == ["released"]

    def unavailable(data):
        error = ProviderError("provider_timeout")
        error.raw_response = {"usage": USAGE}
        raise error

    t.translation_response = unavailable
    task = _post(t, path, _body(document, "page", 1))
    _drive(t)
    assert _job(t, task["id"])["error_code"] == "provider_timeout"
    assert _ledger(t, task["id"]) == ["failed"]
    assert t.clients["alice"].post(ROOT + "/jobs/" + task["id"] + "/cancel").status_code == 409

    queued = _post(t, path, _body(document, "page", 2))
    translation_service.initialize(t.settings.database_path)
    assert _job(t, queued["id"])["status"] == "interrupted"
    assert _ledger(t, queued["id"]) == ["released"]
    _drive(t)
    assert len(t.translation_calls) == 1 and config(t)["budget"]["used"] == 1

    # A process interruption after model dispatch keeps the uncertain charge.
    started = _post(t, path, _body(document, "page", 2))
    with connect(t.settings.database_path) as db:
        db.execute("UPDATE reader_translation_jobs SET status='running',sent=1 WHERE id=?", (started["id"],))
        db.execute("UPDATE analysis_call_reservations SET status='started' WHERE owner_type='translation' AND job_id=?",
                   (started["id"],))
    translation_service.initialize(t.settings.database_path)
    assert _job(t, started["id"])["status"] == "interrupted"
    assert _ledger(t, started["id"]) == ["interrupted"]
    _drive(t)
    assert len(t.translation_calls) == 1 and config(t)["budget"]["used"] == 2


def test_personal_json_response_mode_is_applied_to_translation_transport(harness, monkeypatch):
    setup_user(harness)
    received = []

    def complete(settings, messages, **kwargs):
        received.append(kwargs)
        return {"content": "{}", "usage": USAGE}

    monkeypatch.setattr(provider, "complete", complete)
    settings = control_settings.effective(harness.settings, harness.users["alice"]["id"])
    assert translation_service.reply(settings, [])["usage"] == USAGE
    save(harness, json_mode="json_object")
    settings = control_settings.effective(harness.settings, harness.users["alice"]["id"])
    assert translation_service.reply(settings, [])["usage"] == USAGE
    assert received == [{"response_format": None}, {"response_format": {"type": "json_object"}}]
