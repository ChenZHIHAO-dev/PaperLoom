"""发现页筛选只读取已保存的公开元数据，不推断引用数或论文荣誉。

会刊与年份沿用现有发表投影；预印本的首投年不会补成正式发表年。
各组条件之间取交集，方向和荣誉各自保留明确的组内匹配方式。
"""

import re
from collections import Counter

from ..topics.catalog import matches_topic

RECOGNITIONS = {"best_paper", "oral"}
PUBLICATION_STATES = {"verified", "source_record", "author_reported", "editorial_label"}


def _publication(paper):
    value = paper.get("publication")
    return value if isinstance(value, dict) and value.get("status") in PUBLICATION_STATES else {}


def _key(value):
    return " ".join(str(value or "").casefold().split())


def venue(paper):
    """匹配页面已有会刊名称；待核对候选不作为已发表场所。"""
    value = _publication(paper).get("venue")
    return value.strip() if isinstance(value, str) else ""


def venue_kind(paper):
    value = _publication(paper).get("kind")
    return value if value in {"conference", "journal"} else "unknown"


def publication_year(paper):
    """只使用来源记录／核验记录的正式发表年份。"""
    publication = _publication(paper)
    if publication.get("status") not in {"verified", "source_record"}:
        return None
    value = publication.get("year")
    return value if type(value) is int and 1800 <= value <= 2200 else None


def citation_count(paper):
    """明确计数字段优先；缺失、负值、布尔值或参考文献列表均保持未知。"""
    for record in (paper, _publication(paper)):
        for field in ("citation_count", "cited_by_count", "is_referenced_by_count"):
            value = record.get(field)
            if type(value) is int and value >= 0:
                return value
    return None


def recognitions(paper):
    """只识别专用奖项／展示类型字段，不扫描题名、摘要、标签或私人笔记。"""
    found, known = set(), False
    for record in (paper, _publication(paper)):
        for field, identifier in (("best_paper", "best_paper"), ("best_paper_award", "best_paper"), ("oral", "oral")):
            value = record.get(field)
            if type(value) is bool:
                known = True
                if value:
                    found.add(identifier)
        for field in ("award", "awards", "presentation_type", "presentation"):
            value = record.get(field)
            if isinstance(value, str):
                entries = [value]
            elif isinstance(value, list) and all(isinstance(item, str) for item in value):
                entries = value
            else:
                continue
            known = True
            for entry in entries:
                normalized = " ".join(re.findall(r"\w+", entry.casefold().replace("_", " ")))
                if normalized in {"best paper", "best paper award", "最佳论文", "最佳论文奖"}:
                    found.add("best_paper")
                if normalized in {"oral", "oral presentation", "口头报告"}:
                    found.add("oral")
    return found, known


def apply_filters(papers, *, topic="all", topics=(), topics_mode="any", kind="all",
                  venues=(), year_from=None, year_to=None, min_citations=None, honors=()):
    selected_venues = {_key(name) for name in venues}
    selected_honors = set(honors)
    matched = []
    for paper in papers:
        if topic != "all" and not matches_topic(paper, topic):
            continue
        if topics:
            matches = [matches_topic(paper, identifier) for identifier in topics]
            if not (all(matches) if topics_mode == "all" else any(matches)):
                continue
        if kind != "all" and venue_kind(paper) != kind:
            continue
        if selected_venues and _key(venue(paper)) not in selected_venues:
            continue
        if year_from is not None or year_to is not None:
            year = publication_year(paper)
            if year is None or (year_from is not None and year < year_from) or (year_to is not None and year > year_to):
                continue
        if min_citations is not None:
            count = citation_count(paper)
            if count is None or count < min_citations:
                continue
        if selected_honors and not (recognitions(paper)[0] & selected_honors):
            continue
        matched.append(paper)
    return matched


def filter_options(papers):
    """公开选项显示整个入库目录的已记录数量，不受当前分页或私人状态影响。"""
    kinds, years, honors = Counter(), Counter(), Counter()
    names = {}
    citations_known = recognition_known = 0
    for paper in papers:
        kind = venue_kind(paper)
        kinds[kind] += 1
        name = venue(paper)
        if name:
            record = names.setdefault(_key(name), {"value": name, "kind": kind, "count": 0})
            if record["kind"] != kind:
                record["kind"] = "unknown"
            record["count"] += 1
        year = publication_year(paper)
        if year is not None:
            years[year] += 1
        citations_known += citation_count(paper) is not None
        values, known = recognitions(paper)
        recognition_known += known
        honors.update(values)
    return {
        "total": len(papers),
        "venue_kinds": [{"value": value, "count": kinds[value]} for value in ("conference", "journal", "unknown")],
        "venues": sorted(names.values(), key=lambda item: (_key(item["value"]), item["kind"])),
        "years": [{"value": value, "count": years[value]} for value in sorted(years, reverse=True)],
        "recognitions": [{"value": value, "count": honors[value]} for value in ("best_paper", "oral")],
        "coverage": {
            "publication_year_known": sum(years.values()),
            "publication_year_unknown": len(papers) - sum(years.values()),
            "citation_count_known": citations_known,
            "citation_count_unknown": len(papers) - citations_known,
            "recognition_known": recognition_known,
            "recognition_unknown": len(papers) - recognition_known,
        },
    }
