"""Fixed official CVPR/CoRL catalogs, parsed as finite snapshot records.

The registry names a particular conference edition. It does not promise a rolling
conference feed or an article's abstract/full text merely because a link exists.
Record slots, including rejected slots, stay stable while a saved body is paged.
"""

import re
from datetime import date
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit


EXTRA_CATALOG_SOURCES = {
    "cvpr2025": {
        "id": "cvpr2025", "name": "CVPR 2025 (CVF Open Access)",
        "kind": "official_proceedings", "url": "https://openaccess.thecvf.com/CVPR2025?day=all",
        "scope": "CVPR 2025 main-conference CVF open-access accepted versions; finite catalog snapshot",
        "coverage": "catalog_snapshot", "max_bytes": 12 * 1024 * 1024,
    },
    "corl2025": {
        "id": "corl2025", "name": "CoRL 2025 (PMLR)",
        "kind": "official_proceedings", "url": "https://proceedings.mlr.press/v305/",
        "scope": "PMLR volume 305 (CoRL 2025); finite catalog snapshot",
        "coverage": "catalog_snapshot",
    },
}

MONTHS = {name: index for index, name in enumerate((
    "January", "February", "March", "April", "May", "June", "July", "August",
    "September", "October", "November", "December",
), start=1)}


def compact(value):
    return " ".join(value.split())


def registered_url(value, base, host, pattern):
    """Keep extracted links on registered HTTPS hosts and exact edition paths."""
    if not isinstance(value, str) or not value or any(ord(c) <= 32 for c in value):
        return ""
    url = urljoin(base, value)
    try:
        parsed = urlsplit(url)
        if (parsed.scheme != "https" or parsed.hostname != host or parsed.username or parsed.password
                or parsed.port not in (None, 443) or parsed.query or parsed.fragment
                or not re.fullmatch(pattern, parsed.path)):
            return ""
    except ValueError:
        return ""
    return url


def doi_value(value):
    """A DOI must actually be present; never construct one from a paper slug."""
    if not isinstance(value, str):
        return ""
    value = value.strip()
    if value.startswith("https://"):
        value = registered_url(value, "https://doi.org/", "doi.org", r"/10\.\d{4,9}/[^\s<>\"{}]+")
        value = urlsplit(value).path[1:] if value else ""
    return value.casefold() if re.fullmatch(r"10\.\d{4,9}/[^\s<>\"{}]+", value) else ""


class CVFIndex(HTMLParser):
    """CVF pairs one ptitle dt with its following author/PDF/BibTeX dd blocks."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.records, self.current = [], None
        self.capture = None
        self.author_form = None
        self.ignored = 0
        self.bib_depth = 0
        self.abstract_depth = 0

    def finish(self):
        if self.current is not None:
            self.records.append(self.current)
            self.current = None
        self.capture = self.author_form = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in {"script", "style"}:
            self.ignored += 1
        if self.ignored:
            return
        classes = attrs.get("class", "").split()
        if tag == "dt" and "ptitle" in classes:
            self.finish()
            self.current = {key: [] for key in ("title", "authors", "abstract", "bib")}
            self.current.update(url="", pdf="", doi="")
            self.capture = "title"
        if self.current is None:
            return
        if tag == "form" and "authsearch" in classes:
            self.author_form = {"input": "", "text": []}
        if tag == "input" and self.author_form is not None and attrs.get("name") == "query_author":
            self.author_form["input"] = compact(attrs.get("value", ""))
        if tag == "div":
            if self.bib_depth:
                self.bib_depth += 1
            elif "bibref" in classes:
                self.bib_depth, self.capture = 1, "bib"
            if self.abstract_depth:
                self.abstract_depth += 1
            elif "abstract" in classes or attrs.get("id") == "abstract":
                self.abstract_depth, self.capture = 1, "abstract"
        if tag == "a":
            href = attrs.get("href", "")
            if self.capture == "title":
                self.current["url"] = registered_url(
                    href, EXTRA_CATALOG_SOURCES["cvpr2025"]["url"], "openaccess.thecvf.com",
                    r"/content/CVPR2025/html/[A-Za-z0-9_.-]+_CVPR_2025_paper\.html",
                )
            pdf = registered_url(
                href, EXTRA_CATALOG_SOURCES["cvpr2025"]["url"], "openaccess.thecvf.com",
                r"/content/CVPR2025/papers/[A-Za-z0-9_.-]+_CVPR_2025_paper\.pdf",
            )
            if pdf:
                self.current["pdf"] = pdf
            if href.startswith("https://doi.org/"):
                self.current["doi"] = doi_value(href)

    def handle_data(self, value):
        if self.current is not None and not self.ignored:
            if self.capture:
                self.current[self.capture].append(value)
            if self.author_form is not None:
                self.author_form["text"].append(value)

    def handle_endtag(self, tag):
        if tag in {"script", "style"}:
            self.ignored = max(0, self.ignored - 1)
            return
        if self.ignored:
            return
        if tag == "form" and self.current is not None and self.author_form is not None:
            author = self.author_form["input"] or compact("".join(self.author_form["text"])).rstrip(",")
            if author:
                self.current["authors"].append(author)
            self.author_form = None
        if tag == "dt" and self.capture == "title":
            self.capture = None
        if tag == "div":
            if self.bib_depth:
                self.bib_depth -= 1
                if not self.bib_depth:
                    self.capture = None
            if self.abstract_depth:
                self.abstract_depth -= 1
                if not self.abstract_depth:
                    self.capture = None
        if tag == "dl":
            self.finish()

    def close(self):
        super().close()
        self.finish()


class CoRLIndex(HTMLParser):
    """Read the PMLR 305 index without borrowing another volume's link rules."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.records, self.current = [], None
        self.depth, self.ignored = 0, 0
        self.capture = None
        self.publication_date = ""

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in {"script", "style"}:
            self.ignored += 1
        if self.ignored:
            return
        if tag == "meta" and attrs.get("name") == "description":
            match = re.search(r"Published as Volume 305 by the Proceedings of Machine Learning Research on (\d{1,2}) ([A-Za-z]+) (\d{4})\.", attrs.get("content", ""))
            if match and match[2] in MONTHS:
                try:
                    self.publication_date = date(int(match[3]), MONTHS[match[2]], int(match[1])).isoformat()
                except ValueError:
                    pass
        classes = attrs.get("class", "").split()
        if tag == "div":
            if self.current is not None:
                self.depth += 1
            elif "paper" in classes:
                self.current = {key: [] for key in ("title", "authors", "abstract")}
                self.current.update(url="", pdf="", doi="")
                self.depth = 1
        if self.current is None:
            return
        if tag == "p" and "title" in classes:
            self.capture = "title"
        elif tag == "span" and "authors" in classes:
            self.capture = "authors"
        elif tag == "p" and "abstract" in classes:
            self.capture = "abstract"
        elif tag == "a":
            href = attrs.get("href", "")
            url = registered_url(href, EXTRA_CATALOG_SOURCES["corl2025"]["url"], "proceedings.mlr.press",
                                 r"/v305/[A-Za-z0-9_-]+\.html")
            if url:
                self.current["url"] = url
            pdf = registered_url(href, EXTRA_CATALOG_SOURCES["corl2025"]["url"], "raw.githubusercontent.com",
                                 r"/mlresearch/v305/(?:main|gh-pages)/assets/[A-Za-z0-9_-]+/[A-Za-z0-9_-]+\.pdf")
            if not pdf:
                pdf = registered_url(href, EXTRA_CATALOG_SOURCES["corl2025"]["url"], "proceedings.mlr.press",
                                     r"/v305/[A-Za-z0-9_-]+/[A-Za-z0-9_-]+\.pdf")
            if pdf:
                self.current["pdf"] = pdf
            if href.startswith("https://doi.org/"):
                self.current["doi"] = doi_value(href)

    def handle_data(self, value):
        if self.current is not None and self.capture and not self.ignored:
            self.current[self.capture].append(value)

    def handle_endtag(self, tag):
        if tag in {"script", "style"}:
            self.ignored = max(0, self.ignored - 1)
            return
        if self.ignored:
            return
        if tag in {"p", "span"}:
            self.capture = None
        if tag == "div" and self.current is not None:
            self.depth -= 1
            if self.depth == 0:
                self.records.append(self.current)
                self.current = None

    def close(self):
        super().close()
        if self.current is not None:
            raise ValueError("The CoRL catalog ended inside a paper record.")


def _catalog_slots(source_id, body):
    from .adapters import base_paper
    from .platforms import material_status
    source = EXTRA_CATALOG_SOURCES[source_id]
    if len(body) > source.get("max_bytes", 4 * 1024 * 1024):
        raise ValueError("The catalog exceeded its registered response-size limit.")
    parser = CVFIndex() if source_id == "cvpr2025" else CoRLIndex()
    parser.feed(body.decode("utf-8"))
    parser.close()
    if not parser.records:
        raise ValueError("The official catalog contained no paper records.")
    slots, seen = [], set()
    for record in parser.records:
        title, url = compact("".join(record["title"])), record["url"]
        if not title or not url or url in seen:
            slots.append(None)
            continue
        seen.add(url)
        slug = url.rsplit("/", 1)[-1].removesuffix(".html")
        if source_id == "cvpr2025":
            bib = "".join(record["bib"])
            year_match = re.search(r"\byear\s*=\s*\{((?:19|20)\d{2})\}", bib, re.I)
            month_match = re.search(r"\bmonth\s*=\s*\{([A-Za-z]+)\}", bib, re.I)
            published = year_match[1] if year_match else "2025"
            precision = "year"
            date_kind = "publication" if year_match else "conference_year"
            if year_match and month_match and month_match[1].title() in MONTHS:
                published += f"-{MONTHS[month_match[1].title()]:02d}"
                precision = "month"
            authors = list(dict.fromkeys(record["authors"]))
            pdf = record["pdf"] if record["pdf"].rsplit("/", 1)[-1] == slug + ".pdf" else ""
            doi_match = re.search(r"\bdoi\s*=\s*\{([^{}]+)\}", bib, re.I)
            doi = record["doi"] or (doi_value(doi_match[1]) if doi_match else "")
            identifier, version, venue, provider = "cvf-cvpr2025-" + slug, "cvpr2025", "CVPR 2025", "CVF Open Access"
        else:
            published = parser.publication_date or "2025"
            precision = "day" if parser.publication_date else "year"
            date_kind = "publication" if parser.publication_date else "conference_year"
            authors = [compact(name) for name in "".join(record["authors"]).split(",") if compact(name)]
            pdf = record["pdf"] if record["pdf"].endswith("/" + slug + "/" + slug + ".pdf") else ""
            doi = record["doi"]
            identifier, version, venue, provider = "pmlr-v305-" + slug, "pmlr-v305", "CoRL 2025", "PMLR"
        paper = base_paper(identifier, title, published, provider, url)
        paper.update({"authors": authors, "author_list_complete": bool(authors), "venue": venue,
                      "source_version": version, "source_record_id": slug, "event_year": 2025,
                      "published_precision": precision, "date_kind": date_kind,
                      "publication_type": "proceedings-article", "metadata_provider": provider,
                      "abstract": compact("".join(record["abstract"])), "pdf_url": pdf,
                      "tags": [venue, provider], "topic": "unclassified",
                      "topic_label_zh": "待分类", "topic_label_en": "Unclassified"})
        if source_id == "cvpr2025":
            paper["proceedings_version"] = "open_access_accepted"
        if doi:
            paper["doi"] = doi
        slots.append(material_status(paper))
    if not any(slots):
        raise ValueError("The official catalog contained no validated paper records.")
    return slots


def parse_catalog(source_id, body, max_records=None):
    """Compatibility list parser; pagination uses raw slots via parse_catalog_page."""
    papers = [paper for paper in _catalog_slots(source_id, body) if paper is not None]
    return papers if max_records is None else papers[:max_records]


def parse_catalog_page(source_id, body, config, checkpoint):
    """Return a stable raw directory slice; rejected slots still advance offsets."""
    from .platforms import PlatformPage
    slots = _catalog_slots(source_id, body)
    start = checkpoint["offset"]
    batch = slots[start:start + config.page_size]
    papers = [paper for paper in batch if paper is not None]
    return PlatformPage(papers, len(batch), len(batch) - len(papers), len(slots), start,
                        {"coverage": "catalog_snapshot", "complete": start + len(batch) >= len(slots)})
