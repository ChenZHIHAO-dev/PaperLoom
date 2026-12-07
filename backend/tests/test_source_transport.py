"""传输层的限次重试、分页缓存和凭据重定向边界。"""

from urllib.error import HTTPError
from urllib.request import Request

import pytest

from app.db import initialize, connect
from app.settings import Settings
from app.sources import service
from app.sources.adapters import SOURCES
from app.sources.ingestion import cache_response


@pytest.fixture
def database(tmp_path):
    settings = Settings(tmp_path / "transport.sqlite3", "fixture", "fixture-password")
    initialize(settings)
    service.initialize(settings.database_path)
    return settings.database_path


class Response:
    headers = {"Content-Type": "application/atom+xml"}
    def __enter__(self):
        return self
    def __exit__(self, *args):
        return False
    def read(self, size):
        return b"<feed/>"


def test_transient_server_error_retries_are_bounded_and_throttled(database, monkeypatch):
    calls, gates, delays = [], [], []
    class Opener:
        def open(self, request, timeout):
            calls.append(request.full_url)
            if len(calls) < 3:
                raise HTTPError(request.full_url, 503, "Fixture outage", {}, None)
            return Response()
    monkeypatch.setattr(service, "build_opener", lambda *args: Opener())
    monkeypatch.setattr(service, "reserve_request", lambda path: gates.append(path))
    monkeypatch.setattr(service.time, "sleep", delays.append)
    body, _, _ = service.fetch(database, SOURCES["arxiv"])
    assert body == b"<feed/>" and len(calls) == len(gates) == 3
    assert delays == [1, 2]


def test_long_retry_after_stops_instead_of_repeating_immediately(database, monkeypatch):
    calls = []
    class Opener:
        def open(self, request, timeout):
            calls.append(request.full_url)
            raise HTTPError(request.full_url, 429, "Fixture quota", {"Retry-After": "120"}, None)
    monkeypatch.setattr(service, "build_opener", lambda *args: Opener())
    monkeypatch.setattr(service, "reserve_request", lambda path: None)
    with pytest.raises(RuntimeError, match="HTTP 429"):
        service.fetch(database, SOURCES["arxiv"])
    assert len(calls) == 1


def test_conditional_cache_is_bound_to_actual_page_url(database, monkeypatch):
    source = SOURCES["arxiv"]
    second = {**source, "url": source["url"] + "&fixture_page=2"}
    with connect(database) as db:
        cache_response(db, source, b"page-one", "etag-one", None)
        cache_response(db, second, b"page-two", "etag-two", None)
    headers = []
    class Opener:
        def open(self, request, timeout):
            headers.append(dict(request.header_items()))
            raise HTTPError(request.full_url, 304, "Not modified", {}, None)
    monkeypatch.setattr(service, "build_opener", lambda *args: Opener())
    monkeypatch.setattr(service, "reserve_request", lambda path: None)
    assert service.fetch(database, second)[0] == b"page-two"
    assert headers[0]["If-none-match"] == "etag-two"


def test_credentialed_requests_never_follow_redirects(database):
    handler = service.OfficialRedirects(database, private=True)
    request = Request("https://ieeexploreapi.ieee.org/api/v1/search/articles?apikey=fixture")
    with pytest.raises(ValueError, match="Redirects are disabled"):
        handler.redirect_request(request, None, 302, "Fixture redirect", {}, "https://www.usenix.org/")
