"""Public OA full-text acquisition, bounded extraction and read-only selection.

Only prepare performs HTTP requests. select projects a validated cached text or
a complete original abstract; excerpts and inaccessible pages are never promoted
to full-paper coverage. Extraction covers readable text, not visual figure review.
"""

import hashlib
import http.client
import ipaddress
import json
import re
import socket
import time
from datetime import datetime, timezone
from html.parser import HTMLParser
from io import BytesIO
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, ProxyHandler, Request, build_opener

from fastapi import HTTPException

from ..db import connect
from ..papers.identity import resolve_id
from ..sources.service import reserve_request
from . import service, usenix_fulltext

PARSER_VERSION = "oa-readable-text-v1"
MAX_TEXT_CHARS = 250000
MAX_PAGES = 100
MIN_BODY_CHARS = 1800
MAX_BYTES = {"html": 12 * 1024 * 1024, "pdf": 32 * 1024 * 1024}
MAX_PAGE_STREAM = 4 * 1024 * 1024
COOLDOWN_SECONDS = 86400
HOSTS = {"arxiv.org", "proceedings.mlr.press", "raw.githubusercontent.com",
         "openaccess.thecvf.com", "www.usenix.org", "usenix.org", "openreview.net", "ojs.aaai.org"}
FALLBACK_REASONS = {
    "full_text_not_prepared", "no_full_text_link", "unsafe_url", "http_not_found", "access_denied",
    "rate_limited", "network_error", "http_error", "redirect_blocked", "invalid_content_type",
    "response_too_large", "not_full_text", "document_too_large", "too_many_pages", "pdf_unreadable",
    "scanned_pdf", "partial_extraction", "identity_mismatch", "extraction_failed",
    "usenix_pdf_not_found", "ambiguous_full_text_link",
}


class MaterialError(Exception):
    def __init__(self, code):
        self.code = code if code in FALLBACK_REASONS else "extraction_failed"
        super().__init__(self.code)


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def stamp():
    return datetime.now(timezone.utc).isoformat()


def initialize(path):
    with connect(path) as db:
        db.executescript("""CREATE TABLE IF NOT EXISTS paper_fulltexts (
            cache_key TEXT PRIMARY KEY,
            paper_id TEXT NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
            input_hash TEXT NOT NULL, parser_version TEXT NOT NULL, material TEXT,
            fallback_reason TEXT, attempted_at TEXT NOT NULL, retry_after REAL NOT NULL DEFAULT 0
        ); CREATE INDEX IF NOT EXISTS paper_fulltext_input ON paper_fulltexts(paper_id,input_hash,parser_version);
        CREATE TABLE IF NOT EXISTS source_gate(id INTEGER PRIMARY KEY CHECK(id=1),next_request REAL NOT NULL);
        INSERT OR IGNORE INTO source_gate VALUES(1,0);""")


def safe_url(value, expected_format):
    """Register OA endpoints, not arbitrary URLs on familiar hosting domains."""
    if not isinstance(value, str) or not value or any(ord(char) <= 32 for char in value):
        raise MaterialError("unsafe_url")
    try:
        parsed = urlsplit(value)
        if (parsed.scheme != "https" or parsed.hostname not in HOSTS or parsed.username or parsed.password
                or parsed.port not in (None, 443) or parsed.fragment):
            raise MaterialError("unsafe_url")
        path, host = parsed.path, parsed.hostname
        valid = False
        if host == "arxiv.org":
            prefix = "html" if expected_format == "html" else "pdf"
            valid = bool(re.fullmatch(r"/" + prefix + r"/(?:\d{4}\.\d{4,5}|[a-zA-Z.-]+/\d{7})(?:v\d+)?(?:\.pdf)?", path))
        elif expected_format == 'html' and host in {'www.usenix.org', 'usenix.org'}:
            valid = usenix_fulltext.registered_landing(value)
        elif expected_format == "pdf":
            if host == "proceedings.mlr.press":
                valid = bool(re.fullmatch(r"/v\d+/([A-Za-z0-9_-]+)/\1\.pdf", path))
            elif host == "raw.githubusercontent.com":
                valid = bool(re.fullmatch(r"/mlresearch/v\d+/(?:main|gh-pages)/assets/([A-Za-z0-9_-]+)/\1\.pdf", path))
            elif host == "openaccess.thecvf.com":
                valid = bool(re.fullmatch(r"/content/[A-Za-z]+\d{4}/papers/[A-Za-z0-9_.-]+_paper\.pdf", path))
            elif host in {"www.usenix.org", "usenix.org"}:
                valid = bool(re.fullmatch(r"/system/files/[A-Za-z0-9_.-]+\.pdf", path))
            elif host == "ojs.aaai.org":
                valid = bool(re.fullmatch(r"/index\.php/AAAI/article/(?:download|view)/\d+/\d+(?:/\d+)?", path))
            elif host == "openreview.net":
                query = parse_qs(parsed.query, strict_parsing=True)
                valid = path == "/pdf" and set(query) == {"id"} and len(query["id"]) == 1 and bool(re.fullmatch(r"[A-Za-z0-9_-]{1,128}", query["id"][0]))
        if not valid or (parsed.query and host != "openreview.net"):
            raise MaterialError("unsafe_url")
    except (ValueError, KeyError):
        raise MaterialError("unsafe_url") from None
    return value


def _public_connection(address, timeout=None, source_address=None, **kwargs):
    """Resolve once, reject every private address, then connect to a vetted IP.

    HTTPSConnection retains the original hostname for SNI/certificate checks.
    Pinning the connected address avoids a second unchecked DNS resolution.
    """
    host, port = address
    if host not in HOSTS or port != 443:
        raise MaterialError("unsafe_url")
    addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    if not addresses or any(not ipaddress.ip_address(item[4][0]).is_global for item in addresses):
        raise MaterialError("unsafe_url")
    last = None
    for family, kind, protocol, _, destination in addresses[:16]:
        connection = socket.socket(family, kind, protocol)
        try:
            connection.settimeout(timeout)
            if source_address:
                connection.bind(source_address)
            connection.connect(destination)
            return connection
        except OSError as exc:
            last = exc
            connection.close()
    raise last or OSError("No usable public address")


class PublicHTTPSConnection(http.client.HTTPSConnection):
    def connect(self):
        self._create_connection = _public_connection
        return super().connect()


class PublicHTTPSHandler(HTTPSHandler):
    def https_open(self, req):
        return self.do_open(PublicHTTPSConnection, req, context=self._context)


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        # No hidden extra requests, host switches, login or signed-URL hops.
        raise MaterialError("redirect_blocked")


def fetch_transport(settings, url, expected_format):
    safe_url(url, expected_format)
    reserve_request(settings.database_path)
    opener = build_opener(ProxyHandler({}), NoRedirects(), PublicHTTPSHandler())
    try:
        request = Request(url, headers={"User-Agent": "PaperLoom/0.1 public-text-reader",
            "Accept": "application/pdf" if expected_format == "pdf" else "text/html", "Accept-Encoding": "identity"})
        with opener.open(request, timeout=25) as response:
            limit = MAX_BYTES[expected_format]
            length = response.headers.get("Content-Length", "")
            if str(length).isdigit() and int(length) > limit:
                raise MaterialError("response_too_large")
            body = response.read(limit + 1)
            if len(body) > limit:
                raise MaterialError("response_too_large")
            return {"body": body, "content_type": response.headers.get("Content-Type", ""), "url": url}
    except HTTPError as error:
        raise MaterialError(_http_reason(error.code)) from None
    except (URLError, OSError, TimeoutError):
        raise MaterialError("network_error") from None


def _http_reason(status):
    return "http_not_found" if status in {404, 410} else "access_denied" if status in {401, 403} else "rate_limited" if status == 429 else "http_error"


def _version(paper):
    return paper.get("source_version") or paper.get("updated_at") or "unversioned"


def _input(paper):
    return {key: paper.get(key) for key in ("title", "authors", "abstract", "abstract_is_excerpt", "arxiv_id", "pdf_url")} | {"version": _version(paper)}


def _cache_row(path, paper):
    fingerprint = hashlib.sha256(encoded(_input(paper)).encode()).hexdigest()
    with connect(path) as db:
        canonical = resolve_id(db, paper["id"])
        exists = db.execute("SELECT 1 FROM sqlite_master WHERE name='paper_fulltexts'").fetchone()
        row = db.execute("SELECT * FROM paper_fulltexts WHERE paper_id=? AND input_hash=? AND parser_version=? ORDER BY attempted_at DESC,rowid DESC LIMIT 1",
                         (canonical, fingerprint, PARSER_VERSION)).fetchone() if exists else None
    key = hashlib.sha256(encoded([canonical, fingerprint, PARSER_VERSION]).encode()).hexdigest()
    return canonical, fingerprint, dict(row) if row else None, key


def _source_link(paper):
    value = paper.get("source_url") or paper.get("url") or ""
    try:
        parsed = urlsplit(value)
        query_safe = not parsed.query or (parsed.hostname == "openreview.net" and set(parse_qs(parsed.query)) == {"id"})
        if parsed.scheme == "https" and parsed.hostname in HOSTS | {"doi.org", "ieeexplore.ieee.org"} and not parsed.username and not parsed.password and parsed.port in (None, 443) and query_safe:
            return value
    except ValueError:
        pass
    return ""


def _abstract(settings, paper, reason, retry_after=0):
    if paper.get("abstract_is_excerpt") or not str(paper.get("abstract") or "").strip():
        raise HTTPException(422, detail={"code": "material_unavailable", "message": "No reliable full text or complete original abstract is available.", "fallback_reason": reason})
    material = service.material_for(paper, max_chars=MAX_TEXT_CHARS)
    material["metadata"] = {"source_url": _source_link(paper), "format": "abstract", "coverage": "abstract",
                            "fallback_reason": reason, "parser_version": PARSER_VERSION}
    if retry_after:
        material["metadata"]["retry_after"] = datetime.fromtimestamp(retry_after, timezone.utc).isoformat()
    return material


def select(settings, paper):
    """Strictly read-only: no migrations, network, queue or retry-time writes."""
    _, _, row, _ = _cache_row(settings.database_path, paper)
    if row and row["material"]:
        return json.loads(row["material"])
    return _abstract(settings, paper, row["fallback_reason"] if row else "full_text_not_prepared", row["retry_after"] if row else 0)


def preparation_due(settings, paper):
    """Read-only acquisition due flag, including papers with no usable abstract."""
    _, _, row, _ = _cache_row(settings.database_path, paper)
    return not row or (not row["material"] and (row["retry_after"] <= time.time()
        or (row['fallback_reason'] == 'no_full_text_link' and bool(usenix_fulltext.landing_url(paper)))))


def _compact(text):
    return " ".join(text.replace("\x00", "").split())


class ArticleParser(HTMLParser):
    """Read the real article only; strip navigation, scripts and duplicate math."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.in_article = False
        self.finished = False
        self.ignored = []
        self.parts, self.blocks, self.headings = [], [], []
        self.anchor, self.heading = "", ""
        self.heading_level = None
        self.arxiv_id = ""
        self.article_depth = 0

    def flush(self):
        text = _compact("".join(self.parts))
        if text:
            self.blocks.append({"text": text, "anchor": self.anchor, "heading": self.heading})
        self.parts = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "meta" and attrs.get("name") in {"citation_arxiv_id", "arxiv_id"}:
            identifier = attrs.get("content", "").strip().removeprefix("arXiv:")
            self.arxiv_id = re.sub(r"^https://arxiv\.org/(?:abs|html)/", "", identifier)
        if tag == "article" and not self.finished:
            self.in_article = True
            self.article_depth += 1
        if not self.in_article:
            return
        if self.ignored:
            if tag == self.ignored[-1]:
                self.ignored.append(tag)
            return
        if tag in {"script", "style", "nav", "footer", "aside", "annotation"}:
            self.ignored.append(tag)
            return
        if tag == "math" and attrs.get("alttext"):
            self.parts.append(" " + attrs["alttext"] + " ")
            self.ignored.append(tag)
            return
        if tag in {"p", "li", "figcaption", "tr", "section", "h1", "h2", "h3", "h4", "h5", "h6"}:
            self.flush()
            if attrs.get("id"):
                self.anchor = attrs["id"]
            if re.fullmatch(r"h[1-6]", tag):
                self.heading_level = tag
        if tag in {"br", "td", "th"}:
            self.parts.append(" ")

    def handle_data(self, text):
        if self.in_article and not self.ignored:
            self.parts.append(text)

    def handle_endtag(self, tag):
        if self.ignored:
            if tag == self.ignored[-1]:
                self.ignored.pop()
            return
        if not self.in_article:
            return
        if tag == self.heading_level:
            self.heading = _compact("".join(self.parts))
            self.headings.append(self.heading)
            self.heading_level = None
        if tag in {"p", "li", "figcaption", "tr", "section", "h1", "h2", "h3", "h4", "h5", "h6", "article"}:
            self.flush()
        if tag == "article":
            self.article_depth -= 1
            if not self.article_depth:
                self.in_article, self.finished = False, True


def _identity(paper, first_text):
    words = set(re.findall(r"[a-z]{3,}", str(paper.get("title") or "").casefold())) - {"the", "and", "for", "with", "from", "using"}
    actual = set(re.findall(r"[a-z]{3,}", first_text.casefold()))
    if len(words) >= 3 and len(words & actual) / len(words) < .5:
        raise MaterialError("identity_mismatch")


def _body_quality(text, headings):
    if len(text) > MAX_TEXT_CHARS:
        raise MaterialError("document_too_large")
    normalized = "\n".join(headings).casefold()
    if (len(text) < MIN_BODY_CHARS or not re.search(r"\bintroduction\b", normalized)
            or not re.search(r"\b(method|methods|methodology|approach|design|architecture|framework|algorithm|model|training|implementation|system)\b", normalized)):
        raise MaterialError("not_full_text")


def _html(body, url, paper):
    parser = ArticleParser()
    parser.feed(body.decode("utf-8"))
    parser.close()
    if not parser.finished:
        raise MaterialError("not_full_text")
    if parser.arxiv_id and paper.get("arxiv_id"):
        expected = _version(paper) if re.search(r"v\d+$", _version(paper)) else paper["arxiv_id"]
        wrong_family = re.sub(r"v\d+$", "", parser.arxiv_id) != paper["arxiv_id"]
        wrong_explicit_version = (re.search(r"v\d+$", parser.arxiv_id) and re.search(r"v\d+$", expected)
                                  and parser.arxiv_id != expected)
        if wrong_family or wrong_explicit_version:
            raise MaterialError("identity_mismatch")
    text = "\n".join(block["text"] for block in parser.blocks)
    _body_quality(text, parser.headings)
    _identity(paper, " ".join(block["text"] for block in parser.blocks[:4]))
    return [{"id": f"html-{index}", "text": block["text"], "label": block["heading"] or f"Article text · {index}",
             "url": url + ("#" + quote(block["anchor"], safe="-_.:") if block["anchor"] else "")}
            for index, block in enumerate(parser.blocks, 1)]


def _pdf(body, url, paper):
    from pypdf import PdfReader
    if not body.startswith(b"%PDF-") or b"%%EOF" not in body[-2048:]:
        raise MaterialError("pdf_unreadable")
    try:
        reader = PdfReader(BytesIO(body), strict=True)
        if reader.is_encrypted:
            raise MaterialError("pdf_unreadable")
        if len(reader.pages) > MAX_PAGES:
            raise MaterialError("too_many_pages")
        texts = []
        for page in reader.pages:
            stream = page.get_contents()
            if stream and len(stream.get_data()) > MAX_PAGE_STREAM:
                raise MaterialError("document_too_large")
            text = "\n".join(_compact(line) for line in (page.extract_text() or "").splitlines())
            texts.append(text.strip())
            if sum(map(len, texts)) > MAX_TEXT_CHARS:
                raise MaterialError("document_too_large")
    except MaterialError:
        raise
    except Exception:
        raise MaterialError("pdf_unreadable") from None
    if not texts or all(len(text) < 40 for text in texts):
        raise MaterialError("scanned_pdf")
    if any(len(text) < 40 for text in texts):
        raise MaterialError("partial_extraction")
    headings = [line for text in texts for line in text.splitlines()
                if len(line) < 150 and re.match(r"^(?:\d+(?:\.\d+)*[.)]?\s+|[IVX]+[.)]\s+)?[A-Za-z]", line)]
    _body_quality("\n".join(texts), headings)
    _identity(paper, texts[0][:6000])
    return [{"id": f"pdf-page-{index}", "text": text, "label": f"PDF page {index}", "page": index,
             "url": url + f"#page={index}"} for index, text in enumerate(texts, 1)]


def _targets(paper):
    identifier = str(paper.get("arxiv_id") or "")
    if re.fullmatch(r"(?:\d{4}\.\d{4,5}|[a-zA-Z.-]+/\d{7})", identifier):
        version = str(paper.get("source_version") or "")
        identifier = version if re.fullmatch(re.escape(identifier) + r"v\d+", version) else identifier
        return [("html", "https://arxiv.org/html/" + identifier), ("pdf", "https://arxiv.org/pdf/" + identifier)]
    pdf = paper.get("pdf_url")
    return [("pdf", pdf)] if pdf else []


def _extract(response, expected_format, url, paper):
    if not isinstance(response, dict) or not isinstance(response.get("body"), bytes):
        raise MaterialError("invalid_content_type")
    actual = response.get("url", url)
    safe_url(actual, expected_format)
    if actual != url:
        raise MaterialError("redirect_blocked")
    body = response["body"]
    if len(body) > MAX_BYTES[expected_format]:
        raise MaterialError("response_too_large")
    content_type = str(response.get("content_type", "")).split(";", 1)[0].strip().lower()
    if expected_format == "html":
        if content_type not in {"text/html", "application/xhtml+xml"}:
            raise MaterialError("invalid_content_type")
        return _html(body, actual, paper)
    if content_type not in {"application/pdf", "application/octet-stream"} or not body.startswith(b"%PDF-"):
        raise MaterialError("invalid_content_type")
    return _pdf(body, actual, paper)


def background_targets(settings, paper, *, fetch_transport=None, material=None):
    """Resolve an official landing only during explicitly preparing work."""
    metadata = (material or {}).get('metadata') or {}
    if metadata.get('format') == 'pdf' and metadata.get('source_url'):
        return [('pdf', safe_url(metadata['source_url'], 'pdf'))]
    targets = _targets(paper)
    if not usenix_fulltext.landing_url(paper) and usenix_fulltext.registered_landing(metadata.get('source_url')):
        paper = {**paper, 'source_url': metadata['source_url']}
    if targets or not usenix_fulltext.landing_url(paper):
        return targets
    return [('pdf', usenix_fulltext.resolve(settings, paper, fetch_transport or globals()['fetch_transport']))]


def prepare(settings, paper, *, fetch_transport=None):
    """Background only: try registered HTML/PDF once each, then cache the outcome."""
    initialize(settings.database_path)
    canonical, fingerprint, row, cache_key = _cache_row(settings.database_path, paper)
    resolver_retry = row and row['fallback_reason'] == 'no_full_text_link' and bool(usenix_fulltext.landing_url(paper))
    if row and (row["material"] or (row["retry_after"] > time.time() and not resolver_retry)):
        return select(settings, paper)
    transport = fetch_transport or globals()["fetch_transport"]
    material, reason = None, "no_full_text_link"
    try:
        targets = background_targets(settings, paper, fetch_transport=transport)
    except MaterialError as error:
        targets, reason = [], error.code
    except HTTPError as error:
        targets, reason = [], _http_reason(error.code)
    except (OSError, URLError, TimeoutError):
        targets, reason = [], 'network_error'
    except Exception:
        targets, reason = [], 'extraction_failed'
    for expected_format, url in targets[:2]:
        try:
            safe_url(url, expected_format)
            blocks = _extract(transport(settings, url, expected_format), expected_format, url, paper)
            material = {"title": paper["title"], "authors": paper.get("authors", []), "scope": "full_text",
                        "blocks": blocks, "source_hash": hashlib.sha256(encoded(["full_text", blocks]).encode()).hexdigest(),
                        "paper_version": _version(paper), "abstract_is_excerpt": False,
                        "metadata": {"source_url": url, "format": expected_format, "coverage": "full_text",
                                     "fallback_reason": None, "parser_version": PARSER_VERSION}}
            break
        except MaterialError as error:
            reason = error.code
        except HTTPError as error:
            reason = _http_reason(error.code)
        except (OSError, URLError, TimeoutError):
            reason = "network_error"
        except Exception:
            reason = "extraction_failed"
    retry_after = 0 if material else time.time() + COOLDOWN_SECONDS
    with connect(settings.database_path) as db:
        db.execute("""INSERT INTO paper_fulltexts VALUES(?,?,?,?,?,?,?,?)
            ON CONFLICT(cache_key) DO UPDATE SET material=excluded.material,fallback_reason=excluded.fallback_reason,
            attempted_at=excluded.attempted_at,retry_after=excluded.retry_after""",
            (row["cache_key"] if row else cache_key, canonical, fingerprint, PARSER_VERSION,
             encoded(material) if material else None, None if material else reason, stamp(), retry_after))
    return material if material else _abstract(settings, paper, reason, retry_after)
