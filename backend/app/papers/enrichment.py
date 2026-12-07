"""Persist publication matches without changing acquisition records or private notes.

Crossref and DBLP are bibliographic evidence, not an acceptance decision service.
Only exact normalized titles with compatible authors (or an explicit arXiv link)
are attached automatically. Near/ambiguous matches remain review candidates.
"""

import hashlib
import html
import json
import os
import re
import time
import unicodedata
import uuid
from datetime import datetime, timezone
from difflib import SequenceMatcher
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, quote, urlencode, urlparse
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from ..db import connect
from .presentation import publication_kind, type_kind

MAX_BYTES = 2 * 1024 * 1024
LEASE_SECONDS = 1800
FORMAL_TYPES = {"journal-article", "proceedings-article"}
KIND_VERSION = 1
# Verified official ICML catalogs. A venue hint selects where to look; only
# an actual matching catalog entry is publication evidence.
PMLR_CATALOGS = {2023: 202, 2024: 235, 2025: 267}
PROVIDERS = {"crossref": "Crossref", "dblp": "DBLP", "pmlr": "PMLR"}
PROVIDER_MESSAGES = {
    "challenge": "The provider returned an access challenge; automatic queries are paused.",
    "access_denied": "The provider denied access; automatic queries are paused.",
    "rate_limited": "The provider requested a slower query rate; retry after the cooldown.",
    "timeout": "The provider request timed out; retry after the cooldown.",
    "network_error": "The provider could not be reached; retry after the cooldown.",
    "server_error": "The provider is temporarily unavailable; retry after the cooldown.",
    "invalid_response": "The provider response could not be validated; retry after the cooldown.",
    "provider_http_error": "The provider rejected this query; retry after the cooldown.",
}


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def initialize(path):
    """Idempotent module migration; no changes to papers/library/users."""
    with connect(path) as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS publication_records (
                paper_id TEXT PRIMARY KEY REFERENCES papers(id) ON DELETE CASCADE,
                data TEXT NOT NULL, checked_at TEXT NOT NULL,
                next_check_at REAL NOT NULL, fingerprint TEXT NOT NULL, error TEXT
            );
            CREATE TABLE IF NOT EXISTS publication_enrichment_state (
                id INTEGER PRIMARY KEY CHECK(id=1), lease_token TEXT,
                running_until REAL NOT NULL DEFAULT 0, last_run_at TEXT,
                last_stats TEXT, last_error TEXT
            );
            INSERT OR IGNORE INTO publication_enrichment_state(id) VALUES(1);
            CREATE TABLE IF NOT EXISTS source_gate (
                id INTEGER PRIMARY KEY CHECK(id=1), next_request REAL NOT NULL
            );
            INSERT OR IGNORE INTO source_gate VALUES(1,0);
            CREATE TABLE IF NOT EXISTS publication_provider_state (
                id TEXT PRIMARY KEY, last_attempt_at TEXT, last_success_at TEXT,
                last_outcome TEXT, error_code TEXT, message TEXT,
                cooldown_until REAL NOT NULL DEFAULT 0,
                consecutive_failures INTEGER NOT NULL DEFAULT 0,
                requests INTEGER NOT NULL DEFAULT 0, successes INTEGER NOT NULL DEFAULT 0,
                no_matches INTEGER NOT NULL DEFAULT 0, failures INTEGER NOT NULL DEFAULT 0,
                skipped INTEGER NOT NULL DEFAULT 0
            );
        """)
        for identifier in PROVIDERS:
            db.execute("INSERT OR IGNORE INTO publication_provider_state(id) VALUES(?)", (identifier,))
    from .publication_schedule import initialize as initialize_publication_schedule
    initialize_publication_schedule(path)


class ProviderFailure(RuntimeError):
    """Structured, credential-free failure; raw provider bodies never persist."""
    def __init__(self, code, retry_after=None):
        self.code = code if code in PROVIDER_MESSAGES else "invalid_response"
        self.retry_after = retry_after
        super().__init__(PROVIDER_MESSAGES[self.code])


def _retry_seconds(value):
    if not value:
        return None
    try:
        seconds = int(value) if str(value).isdigit() else parsedate_to_datetime(value).timestamp() - time.time()
        return max(1, min(86400, int(seconds)))
    except (ValueError, TypeError, OverflowError):
        return None


def _failure(error):
    if isinstance(error, ProviderFailure):
        return error
    if isinstance(error, HTTPError):
        code = error.code
        retry = _retry_seconds(error.headers.get("Retry-After")) if error.headers else None
    else:
        message = str(error).casefold()
        match = re.search(r"\bhttp\s+(\d{3})\b", message)
        code, retry = (int(match[1]) if match else None), None
        if any(marker in message for marker in ("challenge", "captcha")) or ("202" in message and "html" in message):
            return ProviderFailure("challenge")
        if "retry later" in message:
            return ProviderFailure("rate_limited")
    if code in {401, 403}:
        return ProviderFailure("access_denied")
    if code == 429:
        return ProviderFailure("rate_limited", retry)
    if code in {408, 504}:
        return ProviderFailure("timeout")
    if code and code >= 500:
        return ProviderFailure("server_error")
    if code:
        return ProviderFailure("provider_http_error")
    if isinstance(error, TimeoutError) or (isinstance(error, URLError) and isinstance(error.reason, TimeoutError)):
        return ProviderFailure("timeout")
    if isinstance(error, (OSError, URLError)):
        return ProviderFailure("network_error")
    return ProviderFailure("invalid_response")


def _provider_id(url):
    return {"api.crossref.org": "crossref", "dblp.org": "dblp", "proceedings.mlr.press": "pmlr"}[urlparse(url).hostname]


def _public_provider(row):
    row = dict(row)
    remaining = max(0, int(row["cooldown_until"] - time.time() + .999))
    return {**row, "name": PROVIDERS[row["id"]],
            "status": ("blocked" if row["error_code"] in {"challenge", "access_denied"} else "cooldown") if remaining else "ready",
            "retry_at": datetime.fromtimestamp(row["cooldown_until"], timezone.utc).isoformat() if remaining else None,
            "cooldown_seconds": remaining}


def _providers(path):
    with connect(path) as db:
        return [_public_provider(row) for row in db.execute("SELECT * FROM publication_provider_state ORDER BY id")]


def _provider_begin(path, identifier):
    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM publication_provider_state WHERE id=?", (identifier,)).fetchone()
        if row["cooldown_until"] > time.time():
            db.execute("UPDATE publication_provider_state SET skipped=skipped+1 WHERE id=?", (identifier,))
            return _public_provider(row)
        db.execute("UPDATE publication_provider_state SET requests=requests+1,last_attempt_at=? WHERE id=?", (timestamp(), identifier))
    return None


def _provider_success(path, identifier, matched):
    with connect(path) as db:
        db.execute("""UPDATE publication_provider_state SET last_success_at=?,last_outcome=?,
            error_code=NULL,message=NULL,cooldown_until=0,consecutive_failures=0,
            successes=successes+1,no_matches=no_matches+? WHERE id=?""",
            (timestamp(), "matched" if matched else "no_match", int(not matched), identifier))


def _provider_error(path, identifier, error):
    error = _failure(error)
    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        failures = db.execute("SELECT consecutive_failures FROM publication_provider_state WHERE id=?", (identifier,)).fetchone()[0] + 1
        delay = (21600 if error.code in {"challenge", "access_denied"} else
                 max(60, error.retry_after or 1800) if error.code == "rate_limited" else
                 900 if error.code in {"invalid_response", "provider_http_error"} else min(3600, 300 * 2 ** min(failures - 1, 4)))
        db.execute("""UPDATE publication_provider_state SET last_outcome='error',error_code=?,message=?,
            cooldown_until=?,consecutive_failures=?,failures=failures+1 WHERE id=?""",
            (error.code, str(error), time.time() + delay, failures, identifier))
        return _public_provider(db.execute("SELECT * FROM publication_provider_state WHERE id=?", (identifier,)).fetchone())


def normalize(value):
    value = html.unescape(re.sub(r"<[^>]+>", " ", str(value or "")))
    value = unicodedata.normalize("NFKD", value).casefold()
    return "".join(char for char in value if char.isalnum())


def clean_doi(value):
    value = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", str(value or "").strip(), flags=re.I)
    return value.lower() if re.fullmatch(r"10\.\d{4,9}/[^\s<>\"\x00-\x1f]+", value) else None


def clean_arxiv(value):
    value = str(value or "").strip()
    value = re.sub(r"^https?://(?:www\.)?arxiv\.org/(?:abs|pdf)/", "", value, flags=re.I)
    value = re.sub(r"(?:v\d+)?(?:\.pdf)?$", "", value)
    return value if re.fullmatch(r"(?:\d{4}\.\d{4,5}|[a-z][a-z.-]*/\d{7})", value) else None


def names(values):
    result = []
    for value in values or []:
        if isinstance(value, dict):
            value = value.get("text") or " ".join(str(value.get(key, "")) for key in ("given", "family"))
        value = re.sub(r"\s+\d{4}$", "", str(value)).strip()
        if value and normalize(value) not in {"etal", "others", "unknown"}:
            result.append(value)
    return result


def authors_match(left, right):
    """核对兼容的名字／首字母；同姓但完整名字冲突不能作为发表依据。"""
    left, right = names(left), names(right)
    if not left or not right:
        return False

    def parts(name):
        plain = ''.join(c for c in unicodedata.normalize('NFKD', name).casefold()
                        if not unicodedata.combining(c))
        words = re.findall(r'[^\W\d_]+', plain)
        if ',' in plain:
            family, given = plain.split(',', 1)
            return [(normalize(family), re.findall(r'[^\W\d_]+', given))]
        if len(words) < 2:
            return []
        # 无逗号时兼容来源中的姓在前／姓在后，不对完整名字做模糊匹配。
        return [(words[-1], words[:-1]), (words[0], words[1:])]

    def compatible(a, b):
        if normalize(a) == normalize(b):
            return True
        for family_a, given_a in parts(a):
            for family_b, given_b in parts(b):
                if family_a != family_b or not given_a or not given_b:
                    continue
                if all(x == y or (len(x) == 1 and y.startswith(x))
                       or (len(y) == 1 and x.startswith(y))
                       for x, y in zip(given_a, given_b)):
                    return True
        return False

    # 对同一明确姓氏的完整姓名冲突保持保守；额外作者或省略中间名不算冲突。
    for a in left:
        a_parts = parts(a)
        if not a_parts:
            continue
        same_family = [b for b in right if parts(b) and parts(b)[0][0] == a_parts[0][0]]
        if same_family and not any(compatible(a, b) for b in same_family):
            return False
    if compatible(left[0], right[0]):
        return True
    # 一位候选作者最多提供一次佐证，避免重复记录被算成两个匹配作者。
    used = set()
    matches = 0
    for a in dict.fromkeys(left):
        for index, b in enumerate(right):
            if index not in used and compatible(a, b):
                used.add(index)
                matches += 1
                break
    return matches >= 2


def fingerprint(paper):
    data = {key: paper.get(key) for key in ("title", "authors", "arxiv_id", "doi", "author_reported_publication")}
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def allowed_url(url):
    try:
        parsed = urlparse(url)
        port = parsed.port
    except ValueError:
        return False
    return (parsed.scheme == "https" and parsed.username is None and parsed.password is None
            and port in {None, 443} and not parsed.fragment
            and ((parsed.hostname == "api.crossref.org" and (parsed.path == "/works" or parsed.path.startswith("/works/")))
                 or (parsed.hostname == "dblp.org" and parsed.path == "/search/publ/api")
                 or (parsed.hostname == "proceedings.mlr.press" and parsed.path in {f"/v{volume}/" for volume in PMLR_CATALOGS.values()})))


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("Publication lookup redirects are not followed.")


def fetch_json(path, url):
    """Registered JSON endpoints/official catalogs; use the shared throttle."""
    if not allowed_url(url):
        raise ValueError("Unregistered publication metadata endpoint.")
    # Local import avoids an import cycle with the source worker's enrichment hook.
    from ..sources.service import reserve_request
    proxy = os.getenv("SOURCE_PROXY_URL", "")
    opener = build_opener(ProxyHandler({"http": proxy, "https": proxy} if proxy else {}), NoRedirects())
    headers = {"User-Agent": os.getenv("SOURCE_USER_AGENT", "Paperloom/0.1 (publication metadata reader)"),
               "Accept": "application/json", "Accept-Encoding": "identity"}
    for attempt in range(2):
        reserve_request(path)
        try:
            with opener.open(Request(url, headers=headers), timeout=15) as response:
                is_catalog = urlparse(url).hostname == "proceedings.mlr.press"
                expected_type = "html" if is_catalog else "json"
                if expected_type not in response.headers.get("Content-Type", "").lower():
                    head = response.read(8192).lower()
                    challenge = getattr(response, "status", 200) == 202 or any(marker in head for marker in
                        (b"cf-chl", b"captcha", b"access denied", b"challengerequired", b"<title>just a moment", b"anubis"))
                    raise ProviderFailure("challenge" if challenge else "invalid_response")
                max_bytes = 4 * 1024 * 1024 if is_catalog else MAX_BYTES
                body = response.read(max_bytes + 1)
                if len(body) > max_bytes:
                    raise ProviderFailure("invalid_response")
                if is_catalog:
                    if any(marker in body[:8192].lower() for marker in (b"cf-chl", b"<title>access denied", b"<title>just a moment", b"anubis")):
                        raise ProviderFailure("challenge")
                    return body.decode("utf-8", errors="replace")
                try:
                    result = json.loads(body)
                except (ValueError, UnicodeDecodeError):
                    raise ProviderFailure("invalid_response") from None
                if not isinstance(result, dict):
                    raise ProviderFailure("invalid_response")
                if urlparse(url).hostname == "api.crossref.org":
                    message = result.get("message")
                    if not isinstance(message, dict) or (urlparse(url).path == "/works" and not isinstance(message.get("items"), list)):
                        raise ProviderFailure("invalid_response")
                    if urlparse(url).path.startswith("/works/") and not message.get("DOI"):
                        raise ProviderFailure("invalid_response")
                elif urlparse(url).hostname == "dblp.org":
                    result_block = result.get("result")
                    if not isinstance(result_block, dict) or not isinstance(result_block.get("hits"), dict):
                        raise ProviderFailure("invalid_response")
                return result
        except HTTPError as error:
            if error.code == 404 and urlparse(url).hostname == "api.crossref.org" and urlparse(url).path.startswith("/works/"):
                return {}
            if attempt == 0 and error.code in {408, 429, 500, 502, 503, 504}:
                retry = _retry_seconds(error.headers.get("Retry-After")) if error.headers else None
                if retry and retry > 10:
                    raise _failure(error) from None
                time.sleep(max(2, retry or 0))
                continue
            raise _failure(error) from None
        except (URLError, TimeoutError, OSError) as error:
            if attempt:
                raise _failure(error) from None
            time.sleep(2)


def year_from_crossref(item):
    # Print/issue date first; never derive a year from characters in a DOI.
    for key in ("published-print", "published", "published-online", "issued"):
        block = item.get(key)
        parts = block.get("date-parts") if isinstance(block, dict) else None
        if parts and isinstance(parts[0], list) and parts[0]:
            value = parts[0][0]
            if isinstance(value, int) and 1600 <= value <= datetime.now(timezone.utc).year + 1:
                return value
    return None


def crossref_candidate(item, lookup_url):
    if not isinstance(item, dict) or item.get("type") not in FORMAL_TYPES:
        return None
    title, venue = item.get("title"), item.get("container-title")
    title = title[0] if isinstance(title, list) and title else ""
    venue = venue[0] if isinstance(venue, list) and venue else ""
    doi = clean_doi(item.get("DOI"))
    if not title or not venue or not doi or normalize(venue) in {"corr", "arxiv", "arxivpreprints"}:
        return None
    return {"title": html.unescape(title), "venue": html.unescape(venue), "year": year_from_crossref(item),
            "doi": doi, "authors": names(item.get("author")), "provider": "Crossref",
            "record_id": doi, "source_url": "https://doi.org/" + quote(doi, safe="/"),
            "lookup_url": lookup_url, "type": item["type"], "kind": type_kind(item["type"]), "arxiv_ids": []}


def dblp_candidates(body, lookup_url):
    result = body.get("result", {})
    hits = result.get("hits", {}).get("hit", []) if isinstance(result, dict) else []
    if isinstance(hits, dict):
        hits = [hits]
    records = []
    for hit in hits if isinstance(hits, list) else []:
        item = hit.get("info", {}) if isinstance(hit, dict) else {}
        if item.get("type") not in {"Journal Articles", "Conference and Workshop Papers"}:
            continue
        title, venue, key = item.get("title"), item.get("venue"), item.get("key")
        if isinstance(venue, list):
            venue = ", ".join(str(part) for part in venue)
        if not title or not venue or normalize(venue) in {"corr", "arxiv"} or not isinstance(key, str):
            continue
        authors = item.get("authors", {}).get("author", [])
        authors = [authors] if isinstance(authors, (str, dict)) else authors
        links = item.get("ee", [])
        links = [links] if isinstance(links, str) else links
        links = [link.get("text", "") if isinstance(link, dict) else str(link) for link in links]
        doi = clean_doi(item.get("doi")) or next((clean_doi(link) for link in links if "doi.org/" in link), None)
        year = str(item.get("year", ""))
        records.append({"title": html.unescape(str(title)), "venue": html.unescape(str(venue)),
                        "year": int(year) if year.isdigit() and 1600 <= int(year) <= datetime.now(timezone.utc).year + 1 else None,
                        "doi": doi, "authors": names(authors), "provider": "DBLP", "record_id": key,
                        "source_url": "https://dblp.org/rec/" + quote(key, safe="/"), "lookup_url": lookup_url,
                        "type": item["type"], "kind": type_kind(item["type"]),
                        "arxiv_ids": [value for link in links if (value := clean_arxiv(link))]})
    return records


class PMLRCatalog(HTMLParser):
    """Pair title, authors and official article links inside each paper block."""
    def __init__(self, volume):
        super().__init__(convert_charrefs=True)
        self.volume, self.records = volume, []
        self.current, self.depth, self.capture = None, 0, None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = attrs.get("class", "").split()
        if tag == "div":
            if self.current is not None:
                self.depth += 1
            elif "paper" in classes:
                self.current = {"title": [], "authors": [], "source_url": ""}
                self.depth = 1
        if self.current is None:
            return
        if tag == "p" and "title" in classes:
            self.capture = "title"
        elif tag == "span" and "authors" in classes:
            self.capture = "authors"
        elif tag == "a":
            href = str(attrs.get("href", ""))
            if re.fullmatch(rf"https://proceedings\.mlr\.press/v{self.volume}/[a-zA-Z0-9-]+\.html", href):
                self.current["source_url"] = href

    def handle_data(self, value):
        if self.current is not None and self.capture:
            self.current[self.capture].append(value)

    def handle_endtag(self, tag):
        if tag in {"p", "span"}:
            self.capture = None
        if tag == "div" and self.current is not None:
            self.depth -= 1
            if self.depth == 0:
                self.records.append(self.current)
                self.current = None


def pmlr_candidates(body, lookup_url):
    if not isinstance(body, str):
        return []
    volume = int(urlparse(lookup_url).path.strip("/v"))
    year = next(year for year, registered in PMLR_CATALOGS.items() if volume == registered)
    parser = PMLRCatalog(volume)
    parser.feed(body)
    result = []
    for record in parser.records:
        title = " ".join("".join(record["title"]).split())
        if title and record["source_url"]:
            result.append({"title": title, "authors": names("".join(record["authors"]).split(",")),
                           "venue": f"ICML {year}", "year": year, "doi": None, "provider": "PMLR",
                           "record_id": record["source_url"].rsplit("/", 1)[-1].removesuffix(".html"),
                           "source_url": record["source_url"], "lookup_url": lookup_url,
                           "type": "proceedings-article", "kind": "conference", "arxiv_ids": []})
    return result


def hinted_pmlr_catalog(paper):
    hint = " ".join(str(paper.get(key, "")) for key in ("venue", "author_reported_publication"))
    if not re.search(r"\bICML\b|International Conference on Machine Learning", hint, re.I):
        return None
    years = {int(value) for value in re.findall(r"\b20\d{2}\b", hint)}
    if len(years) == 1 and (year := next(iter(years))) in PMLR_CATALOGS:
        return f"https://proceedings.mlr.press/v{PMLR_CATALOGS[year]}/"
    return None


def match_kind(paper, candidate):
    title = normalize(paper.get("title"))
    if not title:
        return None
    same_title = title == normalize(candidate["title"])
    if candidate.get("identifier_conflict"):
        return None
    linked_arxiv = clean_arxiv(paper.get("arxiv_id")) in candidate.get("arxiv_ids", [])
    if same_title and authors_match(paper.get("authors"), candidate.get("authors")):
        return "exact_title_authors"
    if (same_title and clean_doi(paper.get("doi")) and clean_doi(paper.get("doi")) == candidate.get("doi")
            and (not names(paper.get("authors")) or not names(candidate.get("authors")))):
        return "exact_title_doi"
    if linked_arxiv and (same_title or SequenceMatcher(None, title, normalize(candidate["title"])).ratio() >= .8):
        return "explicit_arxiv_link"
    return None


def equivalent(left, right):
    if left.get("doi") and right.get("doi"):
        return left["doi"] == right["doi"]
    return normalize(left["venue"]) == normalize(right["venue"]) and left.get("year") == right.get("year")


def _public_evidence_url(value, hosts):
    try:
        parsed = urlparse(str(value or ""))
        valid = (parsed.scheme == "https" and parsed.hostname in hosts and parsed.port in {None, 443}
                 and parsed.username is None and parsed.password is None and not parsed.fragment)
    except ValueError:
        return None
    secrets = {"apikey", "api_key", "key", "token", "access_token", "password"}
    if not valid or any(key.casefold() in secrets for key, _ in parse_qsl(parsed.query)):
        return None
    return str(value)


def _local_candidate(native):
    """A local cache entry needs registered acquisition evidence, not a venue hint."""
    from ..sources.adapters import SOURCES
    source_id = native.get("import_source") or native.get("source_id")
    registered = SOURCES.get(source_id)
    channel = native.get("fetch_channel")
    if not registered or channel != registered["kind"] or channel not in {
        "official_proceedings", "crossref_publisher_metadata", "official_metadata_api", "official_openreview_api"
    }:
        return None
    if channel == "official_openreview_api" and (not native.get("acceptance_verified") or native.get("openreview_venueid") != registered.get("venue_id")):
        return None
    title, venue = str(native.get("title") or "").strip(), str(native.get("venue") or "").strip()
    if not title or normalize(venue) in {"", "arxiv", "corr", "crossref", "usenix", "pmlr", "ieeexplore", "openreview"}:
        return None
    kind = type_kind(native.get("publication_type"))
    if not kind and channel == "official_proceedings":
        kind = "conference"  # The registered source is explicitly a proceedings catalog.
    if not kind:
        return None
    hosts = {urlparse(registered["url"]).hostname}
    if channel == "crossref_publisher_metadata":
        hosts.update({"doi.org", "dx.doi.org", "ojs.aaai.org"})
    elif channel == "official_metadata_api":
        hosts.add("ieeexplore.ieee.org")
    elif channel == "official_openreview_api":
        hosts.add("openreview.net")
    elif "usenix.org" in str(urlparse(registered["url"]).hostname):
        hosts.update({"usenix.org", "www.usenix.org"})
    source_url = _public_evidence_url(native.get("source_url"), hosts) or _public_evidence_url(native.get("url"), hosts)
    if not source_url:
        return None
    if urlparse(source_url).hostname in {"doi.org", "dx.doi.org"}:
        if not clean_doi(native.get("doi")) or clean_doi(source_url) != clean_doi(native.get("doi")):
            return None
    year = native.get("year")
    year = int(year) if isinstance(year, (str, int)) and not isinstance(year, bool) and str(year).isdigit() else None
    if year is not None and not 1600 <= year <= datetime.now(timezone.utc).year + 1:
        year = None
    identifier = clean_arxiv(native.get("arxiv_id"))
    return {"title": title, "authors": names(native.get("authors")), "venue": venue, "year": year,
            "doi": clean_doi(native.get("doi")), "provider": "Local catalog", "acquisition_provider": registered["name"],
            "record_id": str(native.get("source_record_id") or native.get("id") or ""), "native_id": native.get("id"),
            "source_url": source_url, "lookup_url": source_url,
            "type": "proceedings-article" if kind == "conference" else "journal-article", "kind": kind,
            "arxiv_ids": [identifier] if identifier else []}


def build_local_catalog(path, records=None):
    """One local scan per batch, including native bibliographies saved by deduplication."""
    if records is None:
        try:
            from .identity import native_records
        except ImportError:
            with connect(path) as db:
                records = [json.loads(row[0]) for row in db.execute("SELECT data FROM papers")]
        else:
            records = native_records(path)
    index = {"titles": {}, "arxiv_ids": {}, "dois": {}}
    for native in records:
        if not isinstance(native, dict) or not (candidate := _local_candidate(native)):
            continue
        index["titles"].setdefault(normalize(candidate["title"]), []).append(candidate)
        for identifier in candidate["arxiv_ids"]:
            index["arxiv_ids"].setdefault(identifier, []).append(candidate)
        if candidate["doi"]:
            index["dois"].setdefault(candidate["doi"], []).append(candidate)
    return index


def local_publication_candidates(path, paper, records=None):
    """Public contract: propose source-backed local matches without modifying identities."""
    index = records if isinstance(records, dict) and "titles" in records else build_local_catalog(path, records)
    doi = clean_doi(paper.get("doi"))
    values = [*index["titles"].get(normalize(paper.get("title")), []),
              *index["arxiv_ids"].get(clean_arxiv(paper.get("arxiv_id")), []),
              *index["dois"].get(doi, [])]
    result, seen = [], set()
    for candidate in values:
        key = (candidate["native_id"], candidate["source_url"], candidate.get("doi"))
        if key in seen:
            continue
        seen.add(key)
        conflict = bool(doi and candidate.get("doi") and doi != candidate["doi"] and not doi.startswith("10.48550/arxiv."))
        result.append({**candidate, "identifier_conflict": conflict})
    return result


def resolve_publication(path, paper, transport=None, local_catalog=None):
    """Local evidence first; provider outages and successful no-matches stay distinct."""
    initialize(path)
    transport = transport or fetch_json
    candidates = local_publication_candidates(path, paper, local_catalog)
    warnings, failures, outcomes = [], set(), []
    local_matches = any(match_kind(paper, candidate) for candidate in candidates)
    outcomes.append({"provider": "local_catalog", "status": "local", "outcome": "matched" if local_matches else "no_match",
                     "error_code": None, "retry_at": None})

    def lookup(url, parser):
        identifier = _provider_id(url)
        cached = url in getattr(transport, "publication_cache", {})
        if identifier in failures and not cached:
            return
        state = None if cached else _provider_begin(path, identifier)
        if state:
            warnings.append(PROVIDERS[identifier] + ": " + (state["message"] or "The provider is cooling down."))
            failures.add(identifier)
            outcomes.append({"provider": identifier, "status": "cooldown", "outcome": "not_attempted",
                             "error_code": state["error_code"], "retry_at": state["retry_at"]})
            return
        try:
            result = parser(transport(path, url), url)
            if not isinstance(result, list):
                raise ProviderFailure("invalid_response")
            result = [item for item in result if item]
            matched = any(match_kind(paper, candidate) for candidate in result)
            if not cached:
                _provider_success(path, identifier, matched)
            candidates.extend(result)
            outcomes.append({"provider": identifier, "status": "cached" if cached else "success",
                             "outcome": "matched" if matched else "no_match", "error_code": None, "retry_at": None})
        except Exception as error:
            getattr(transport, "publication_cache", {}).pop(url, None)
            state = _provider_error(path, identifier, error)
            warnings.append(PROVIDERS[identifier] + ": " + state["message"])
            failures.add(identifier)
            outcomes.append({"provider": identifier, "status": "error", "outcome": "error",
                             "error_code": state["error_code"], "retry_at": state["retry_at"]})
    doi = clean_doi(paper.get("doi"))
    if doi and not local_matches:
        lookup("https://api.crossref.org/works/" + quote(doi, safe=""),
               lambda body, url: [crossref_candidate(body.get("message", {}), url)])
    if not local_matches and not any(match_kind(paper, candidate) for candidate in candidates):
        query = {"query.title": str(paper.get("title", ""))[:400], "rows": 5}
        lookup("https://api.crossref.org/works?" + urlencode(query),
               lambda body, url: [crossref_candidate(item, url) for item in body.get("message", {}).get("items", [])])
    if not local_matches and not any(match_kind(paper, candidate) for candidate in candidates):
        lookup("https://dblp.org/search/publ/api?" + urlencode({"q": str(paper.get("title", ""))[:400], "format": "json", "h": 5, "c": 0}),
               dblp_candidates)
    if not local_matches and not any(match_kind(paper, candidate) for candidate in candidates) and (catalog := hinted_pmlr_catalog(paper)):
        lookup(catalog, pmlr_candidates)
    exact = []
    for candidate in candidates:
        method = match_kind(paper, candidate)
        if method and not any(equivalent(candidate, saved) for saved in exact):
            if candidate.get("provider") == "Local catalog":
                method = "local_catalog_" + method
            exact.append({**candidate, "method": method})
    checked = timestamp()
    if len(exact) == 1:
        candidate = exact[0]
        evidence = [{key: candidate[key] for key in ("provider", "record_id", "source_url", "lookup_url", "method", "title", "authors", "type", "kind")}]
        evidence[0].update({key: candidate[key] for key in ("native_id", "acquisition_provider") if key in candidate})
        evidence[0].update({"url": candidate["source_url"], "checked_at": checked})
        if doi and candidate.get("doi") != doi:
            warnings.append("The reported DOI differs from the matched publication record.")
        return {"status": "verified", "venue": candidate["venue"], "year": candidate["year"], "doi": candidate["doi"],
                "kind": candidate["kind"], "publication_type": candidate["type"], "kind_version": KIND_VERSION,
                "source_url": candidate["source_url"], "evidence": evidence, "method": candidate["method"],
                "verified_at": checked, "checked_at": checked, "warnings": warnings,
                "warning": " ".join(dict.fromkeys(warnings)) or None, "lookup_errors": len(failures),
                "provider_outcomes": outcomes, "lookup_outcome": "matched", "local_match": candidate.get("provider") == "Local catalog"}
    possible = [candidate for candidate in candidates
                if normalize(candidate["title"]) == normalize(paper.get("title"))
                or (authors_match(paper.get("authors"), candidate.get("authors"))
                    and SequenceMatcher(None, normalize(paper.get("title")), normalize(candidate["title"])).ratio() >= .88)]
    return {"status": "review_required" if possible else "unknown", "venue": None, "doi": None, "year": None,
            "kind": None, "kind_version": KIND_VERSION,
            "source_url": paper.get("source_url") or paper.get("url") or "", "checked_at": checked,
            "candidates": [{key: candidate.get(key) for key in ("title", "venue", "year", "doi", "source_url", "provider", "kind", "type")}
                           for candidate in possible[:3]], "warnings": warnings,
            "warning": " ".join(dict.fromkeys(warnings)) or None, "lookup_errors": len(failures),
            "provider_outcomes": outcomes, "lookup_outcome": "incomplete" if failures else "no_match"}


def is_preprint(paper):
    return bool(paper.get("arxiv_id") or str(paper.get("source", "")).casefold() == "arxiv")


def needs_kind_refresh(paper, record):
    """只将无法安全推导类型的旧关联加入一次后台修复，不使错误缓存失效。"""
    return bool(record and record.get("status") == "verified"
                and record.get("kind_version", 0) < KIND_VERSION
                and publication_kind(paper, record) is None)


def get_enrichment_status(path):
    initialize(path)
    from .publication_schedule import get_schedule
    schedule = get_schedule(path)
    with connect(path) as db:
        state = dict(db.execute("SELECT * FROM publication_enrichment_state WHERE id=1").fetchone())
        papers = [paper for row in db.execute("SELECT data FROM papers") if is_preprint(paper := json.loads(row[0]))]
        records = {row["paper_id"]: {**dict(row), "data": json.loads(row["data"])}
                   for row in db.execute("SELECT * FROM publication_records")}
    total = len(papers)
    linked = sum(records.get(paper["id"], {}).get("data", {}).get("status") == "verified" for paper in papers)
    checked = sum(paper["id"] in records for paper in papers)
    local_catalog = build_local_catalog(path)
    providers = _providers(path)
    ready = {provider["id"] for provider in providers if provider["status"] == "ready"}
    eligible = blocked = 0
    next_checks = []
    outcomes = {name: 0 for name in ("matched", "no_match", "incomplete", "not_checked")}
    for paper in papers:
        row = records.get(paper["id"])
        data = row["data"] if row else None
        outcome = (data or {}).get("lookup_outcome")
        if outcome not in outcomes:
            outcome = ("not_checked" if not data else "matched" if data.get("status") == "verified" else
                       "incomplete" if data.get("lookup_errors") or row.get("error") else "no_match")
        outcomes[outcome] += 1
        local_match = any(match_kind(paper, value) for value in local_publication_candidates(path, paper, local_catalog))
        due = (not row or row["fingerprint"] != fingerprint(paper) or row["next_check_at"] <= time.time()
               or needs_kind_refresh(paper, data) or (local_match and data.get("status") != "verified"))
        if due:
            eligible += 1
            if not local_match and not ({"crossref", "dblp"} & ready) and not (hinted_pmlr_catalog(paper) and "pmlr" in ready):
                blocked += 1
        deadline = time.time() if due else row['next_check_at']
        if not local_match:
            relevant = [p for p in providers if p['id'] in {'crossref', 'dblp'} or (p['id'] == 'pmlr' and hinted_pmlr_catalog(paper))]
            deadline = max(deadline, min(p['cooldown_until'] for p in relevant))
        next_checks.append(deadline)
    if schedule['enabled'] and next_checks:
        schedule['next_check_at'] = datetime.fromtimestamp(min(next_checks), timezone.utc).isoformat()
    return {"total": total, "linked": linked, "pending": max(0, total - linked), "checked": checked, "eligible": eligible,
            "eligible_ready": eligible - blocked, "eligible_blocked": blocked, "lookup_outcomes": outcomes, "providers": providers,
            "schedule": schedule, "running": state["running_until"] > time.time(), "last_run_at": state["last_run_at"],
            "last_stats": json.loads(state["last_stats"]) if state["last_stats"] else None, "last_error": state["last_error"]}


def enrich_catalog(path, limit=25, force=False, transport=None):
    """Bounded, resumable-by-record backfill; each invocation advances eligible work."""
    initialize(path)
    limit = max(1, min(int(limit), 100))
    token = uuid.uuid4().hex
    stats = {name: 0 for name in ("checked", "verified", "review_required", "unknown", "errors", "skipped", "local_matches", "provider_requests", "provider_errors", "provider_skipped")}
    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        state = db.execute("SELECT * FROM publication_enrichment_state WHERE id=1").fetchone()
        if state["running_until"] > time.time():
            return {**stats, "busy": True}
        db.execute("UPDATE publication_enrichment_state SET lease_token=?,running_until=?,last_run_at=?,last_stats=?,last_error=NULL WHERE id=1",
                   (token, time.time() + LEASE_SECONDS, timestamp(), json.dumps(stats)))
        rows = db.execute("""SELECT p.id,p.data,r.data AS record,r.next_check_at,r.fingerprint,r.checked_at
                             FROM papers p LEFT JOIN publication_records r ON r.paper_id=p.id
                             ORDER BY COALESCE(r.checked_at,''),p.rowid""").fetchall()
    provider_before = {row["id"]: row for row in _providers(path)}
    batch_error = None
    try:
        local_catalog = build_local_catalog(path)
        selected = []
        for row in rows:
            paper = json.loads(row["data"])
            if not is_preprint(paper):
                continue
            old = json.loads(row["record"]) if row["record"] else None
            local_match = any(match_kind(paper, value) for value in local_publication_candidates(path, paper, local_catalog))
            if (not force and old and row["fingerprint"] == fingerprint(paper) and row["next_check_at"] > time.time()
                    and not needs_kind_refresh(paper, old) and not (local_match and old.get("status") != "verified")):
                stats["skipped"] += 1
                continue
            selected.append((paper, old))
            if len(selected) == limit:
                break
        request_cache = {}
        raw_transport = transport or fetch_json
        def guarded_transport(database_path, url):
            if url not in request_cache:
                request_cache[url] = raw_transport(database_path, url)
            return request_cache[url]
        guarded_transport.publication_cache = request_cache
        for paper, old in selected:
            result = resolve_publication(path, paper, transport=guarded_transport, local_catalog=local_catalog)
            confirmed = result["status"] == "verified"
            stats["checked"] += 1
            stats[result["status"]] += 1
            stats["local_matches"] += int(bool(result.get("local_match")))
            error = bool(result.get("lookup_errors"))
            if error:
                stats["errors"] += 1
            # A lookup outage or changed/incomplete catalog cannot erase a good match.
            if old and old.get("status") == "verified" and result["status"] != "verified":
                result = {**old, "last_checked_at": result["checked_at"], "kind_version": KIND_VERSION,
                          "warnings": ["The latest lookup did not reconfirm this saved match; previous evidence is retained.", *result.get("warnings", [])],
                          "warning": "The latest lookup did not reconfirm this saved match; previous evidence is retained.",
                          "provider_outcomes": result.get("provider_outcomes", []), "lookup_outcome": result["lookup_outcome"],
                          "lookup_errors": result.get("lookup_errors", 0), "retained_prior": True}
            with connect(path) as db:
                db.execute("BEGIN IMMEDIATE")
                active = db.execute("SELECT lease_token FROM publication_enrichment_state WHERE id=1").fetchone()[0]
                if active != token:
                    break
                # 与保存间隔使用同一写事务，避免进行中的批次写回已经过时的间隔。
                days = db.execute('SELECT retry_interval_days FROM publication_check_schedule WHERE id=1').fetchone()[0]
                delay = 30 * 86400 if confirmed else days * 86400
                db.execute("""INSERT INTO publication_records(paper_id,data,checked_at,next_check_at,fingerprint,error)
                              VALUES(?,?,?,?,?,?) ON CONFLICT(paper_id) DO UPDATE SET data=excluded.data,
                              checked_at=excluded.checked_at,next_check_at=excluded.next_check_at,
                              fingerprint=excluded.fingerprint,error=excluded.error""",
                           (paper["id"], json.dumps(result, ensure_ascii=False), timestamp(), time.time() + delay,
                            fingerprint(paper), "Publication metadata lookup failed; retry later." if error else None))
                db.execute("UPDATE publication_enrichment_state SET running_until=?,last_stats=? WHERE id=1 AND lease_token=?",
                           (time.time() + LEASE_SECONDS, json.dumps(stats), token))
    except Exception:
        batch_error = "Publication enrichment could not finish; saved metadata is retained."
        raise
    finally:
        after = _providers(path)
        for target, field in (("provider_requests", "requests"), ("provider_errors", "failures"), ("provider_skipped", "skipped")):
            stats[target] = sum(provider[field] - provider_before[provider["id"]][field] for provider in after)
        with connect(path) as db:
            db.execute("UPDATE publication_enrichment_state SET running_until=0,lease_token=NULL,last_stats=?,last_error=? WHERE id=1 AND lease_token=?",
                       (json.dumps(stats), batch_error or ("Some publication providers could not be queried; saved metadata is retained." if stats["errors"] else None), token))
    return stats


def with_publication_records(path, papers):
    """One local batch read; this serving path never queries an upstream API."""
    with connect(path) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='publication_records'").fetchone():
            return papers
        records = {row["paper_id"]: json.loads(row["data"]) for row in db.execute("SELECT paper_id,data FROM publication_records")}
    for paper in papers:
        if paper["id"] in records:
            paper["publication_record"] = records[paper["id"]]
    return papers
