"""将两个已登记的官方来源响应转换为统一论文字段。

当前只接收小批量书目和已有摘要；全文获取、持续采集和模型筛选仍需后续实现。
"""

import re
from html.parser import HTMLParser
from urllib.parse import urlencode, urljoin, urlparse
from xml.etree import ElementTree

SOURCES = {
    "arxiv": {"id": "arxiv", "name": "arXiv", "kind": "official_atom_api", "url": "https://export.arxiv.org/api/query?" + urlencode({"search_query": "cat:cs.DC OR cat:cs.LG", "start": 0, "max_results": 12, "sortBy": "submittedDate", "sortOrder": "descending"}), "fallback_url": "https://rss.arxiv.org/atom/cs.DC"},
    "usenix_osdi25": {"id": "usenix_osdi25", "name": "USENIX OSDI 2025", "kind": "official_proceedings", "url": "https://www.usenix.org/conference/osdi25/technical-sessions"},
}
EMPTY_READING = {f"{key}_{language}": "" for key in ("problem", "evidence", "method", "validation") for language in ("zh", "en")}


def text(value: str) -> str:
    """合并来源字段中的连续空白，便于展示和关键词匹配。"""
    return " ".join(value.split())


def base_paper(paper_id: str, title: str, date: str, source: str, url: str) -> dict:
    """创建元数据记录的默认字段，未取得的摘要、作者和解读保持为空。"""
    return {
        "id": paper_id, "arxiv_id": "", "title": title, "title_zh": "", "authors": [],
        "author_list_complete": False, "year": int(date[:4]), "published_at": date,
        "venue": source, "topic": "systems", "topic_label_zh": "系统与服务", "topic_label_en": "Systems & serving",
        "abstract": "", "abstract_is_excerpt": False, "summary_zh": "", "summary_en": "", "tags": [],
        "url": url, "source_url": url, "pdf_url": "", "cover_style": "serving", "source": source,
        "reading_scope": "metadata_only", "reading": dict(EMPTY_READING), "bibliography_only": True,
    }


def parse_arxiv(body: bytes) -> list[dict]:
    """解析官方 Atom 响应中的现代数字 ID、作者、摘要及来源日期。

    查询 API 与公告 feed 共用结构；返回最多 12 条，原始版本标识另行保留。
    """
    namespaces = {"a": "http://www.w3.org/2005/Atom", "x": "http://arxiv.org/schemas/atom", "dc": "http://purl.org/dc/elements/1.1/"}
    root = ElementTree.fromstring(body)
    papers = []
    for entry in root.findall("a:entry", namespaces):
        raw_identifier = entry.findtext("a:id", default="", namespaces=namespaces)
        identifier = raw_identifier.rsplit("/abs/", 1)[-1].removeprefix("oai:arXiv.org:")
        if not re.fullmatch(r"\d{4}\.\d{4,5}(?:v\d+)?", identifier):
            continue
        base_id = re.sub(r"v\d+$", "", identifier)
        title = text(entry.findtext("a:title", default="", namespaces=namespaces))
        published = entry.findtext("a:published", default="", namespaces=namespaces)[:10]
        if not title or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", published):
            continue
        paper = base_paper(base_id, title, published, "arXiv", f"https://arxiv.org/abs/{identifier}")
        abstract = entry.findtext("a:summary", default="", namespaces=namespaces)
        if "Abstract:" in abstract and raw_identifier.startswith("oai:"):
            abstract = abstract.split("Abstract:", 1)[1].strip()
        authors = [text(author.findtext("a:name", default="", namespaces=namespaces)) for author in entry.findall("a:author", namespaces)]
        if not authors:
            authors = [text(author) for author in entry.findtext("dc:creator", default="", namespaces=namespaces).split(",") if text(author)]
        paper.update({
            "arxiv_id": base_id, "source_version": identifier,
            "authors": authors, "author_list_complete": bool(authors), "abstract": text(abstract),
            "pdf_url": f"https://arxiv.org/pdf/{identifier}",
            "tags": [category.attrib["term"] for category in entry.findall("a:category", namespaces) if "term" in category.attrib],
            "updated_at": entry.findtext("a:updated", default="", namespaces=namespaces),
            "date_kind": "announcement" if raw_identifier.startswith("oai:") else "first_submitted",
            "content_license": entry.findtext("dc:rights", default="", namespaces=namespaces),
        })
        if raw_identifier.startswith("oai:"):
            # 现代 arXiv ID 编码首投年月；feed 的本次公告可能对应替换版本。
            paper["year"] = 2000 + int(base_id[:2])
            paper["first_submitted_year"] = paper["year"]
            paper["first_submitted_month"] = f"{paper['year']}-{base_id[2:4]}"
            paper["announced_at"] = published
        paper["bibliography_only"] = not bool(paper["abstract"])
        journal = text(entry.findtext("x:journal_ref", default="", namespaces=namespaces))
        if journal:
            paper["author_reported_publication"] = journal
        # 主题标签只作页面分类；正式发表信息保留在独立来源字段中。
        if not any(tag == "cs.DC" for tag in paper["tags"]):
            paper.update({"topic": "architecture", "topic_label_zh": "模型架构", "topic_label_en": "Architecture", "cover_style": "attention"})
        papers.append(paper)
    if not papers:
        raise ValueError("The official Atom response contained no valid paper entries.")
    return papers[:12]


class ProceedingsLinks(HTMLParser):
    """只收集匹配 OSDI 论文路径的链接文本，忽略页面其他入口。"""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.href = None
        self.parts = []
        self.links = {}

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = dict(attrs).get("href", "")
            if re.fullmatch(r"/conference/osdi25/presentation/[a-zA-Z0-9-]+", href):
                self.href, self.parts = href, []

    def handle_data(self, data):
        if self.href:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.href:
            title = text(" ".join(self.parts))
            if len(title) > 8:
                self.links[self.href] = title
            self.href, self.parts = None, []


def parse_usenix(body: bytes) -> list[dict]:
    """从官方论文列表提取小批量书目，返回最多 12 条。

    按固定标题关键词优先取系统相关工作；当前不获取详情页摘要或生成解读。
    """
    parser = ProceedingsLinks()
    parser.feed(body.decode("utf-8", errors="replace"))
    links = list(parser.links.items())
    # 小样本导入使用可见的固定标题关键词优先级，尚未实现推荐模型。
    links.sort(key=lambda item: not any(word in item[1].lower() for word in ("llm", "language model", "gpu", "inference", "serving", "moe", "quantization")))
    papers = []
    for href, title in links[:12]:
        slug = href.rsplit("/", 1)[-1]
        paper = base_paper(f"usenix-osdi25-{slug}", title, "2025", "USENIX", urljoin("https://www.usenix.org", href))
        paper.update({"venue": "OSDI 2025", "tags": ["OSDI 2025", "Systems"], "published_precision": "year", "source_version": "osdi25", "source_record_id": slug})
        papers.append(paper)
    if not papers:
        raise ValueError("No OSDI paper links found. The official page may have changed.")
    return papers
