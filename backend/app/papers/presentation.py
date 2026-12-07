"""从已有材料组装主题及发表信息；不把缺失信息解释为未录用。"""

import re

from ..topics.catalog import classify_paper, TOPIC_LABELS


PUBLICATION_TYPES = {
    "proceedings-article": "conference",
    "conference and workshop papers": "conference",
    "conference": "conference",
    "conferences": "conference",
    "journal-article": "journal",
    "journal articles": "journal",
    "journal": "journal",
    "journals": "journal",
}


def type_kind(value):
    """只转换来源明确给出的文献类型，不用 DOI 格式或 arXiv 状态猜测。"""
    return PUBLICATION_TYPES.get(str(value or "").strip().casefold())


def venue_kind(venue):
    """兼容旧缓存中明确的会刊名称；含糊简称保持未知。"""
    venue = str(venue or "").strip()
    if not venue:
        return None
    # PVLDB 的正式类型是期刊，不能仅因名称中的 Proceedings 判为会议。
    if re.search(r"\bProceedings of (?:the )?VLDB Endowment\b|\bPVLDB\b", venue, re.I):
        return "journal"
    journal = bool(re.search(r"\b(?:journal|transactions|letters)\b", venue, re.I)
        or re.search(r"^\s*(?:JMLR|TMLR)\b", venue, re.I)
        or re.fullmatch(r"(?:Nature|Science|Cell)(?:\s+(?:19|20)\d{2})?", venue, re.I)
        or re.fullmatch(r"Nature (?:Machine Intelligence|Communications|Methods|Computational Science)(?:\s+(?:19|20)\d{2})?", venue, re.I))
    # Proceedings 也用于期刊名，单独出现时不足以确认是会议。
    conference = bool(re.search(r"\b(?:conference|symposium|workshop|congress)\b", venue, re.I)
        or re.search(r"\b(?:ICML|ICLR|NeurIPS|NIPS|SOSP|OSDI|MLSys|AAAI|CVPR|ICCV|ECCV|ACL|EMNLP|NAACL|IJCAI|RSS|ICRA|IROS|CoRL|EuroSys|ASPLOS|ISCA|HPCA|SIGMOD)\b", venue, re.I))
    return "journal" if journal and not conference else "conference" if conference and not journal else None


def publication_kind(paper, record=None):
    """返回有依据的会议／期刊类型，兼容已保存但尚无 kind 的发表关联。

    正式来源类型优先；多条依据互相矛盾时不选其一。原始采集记录只能为
    自身发表信息提供类型，不能覆盖已经关联的另一个会刊记录。
    """
    record = record or {}
    kinds = {value for value in [record.get("kind"), type_kind(record.get("publication_type")),
                                 type_kind(record.get("type"))] if value in {"conference", "journal"}}
    for evidence in record.get("evidence") or []:
        if not isinstance(evidence, dict):
            continue
        kinds.update(value for value in [evidence.get("kind"), type_kind(evidence.get("type"))]
                     if value in {"conference", "journal"})
        if evidence.get("provider") == "PMLR":
            kinds.add("conference")
        if evidence.get("provider") == "DBLP":
            key = str(evidence.get("record_id") or "")
            if key.startswith("conf/"):
                kinds.add("conference")
            elif key.startswith("journals/") and not key.startswith("journals/corr/"):
                kinds.add("journal")
    if kinds:
        return next(iter(kinds)) if len(kinds) == 1 else None
    if record:
        return venue_kind(record.get("venue"))
    explicit = type_kind(paper.get("publication_type"))
    if explicit:
        return explicit
    if paper.get("fetch_channel") == "official_proceedings":
        return "conference"
    return venue_kind(paper.get("author_reported_publication") or paper.get("venue"))


def publication_info(paper):
    enriched = paper.get("publication_record")
    if enriched and enriched.get("status") in {"verified", "review_required"}:
        return {**enriched, "kind": publication_kind(paper, enriched)}
    venue = paper.get("venue") or ""
    known_venue = venue.casefold() not in {"", "arxiv", "usenix", "pmlr", "ieee xplore", "aaai"}
    channel = paper.get("fetch_channel")
    reported = paper.get("author_reported_publication") or ""
    status = "unknown"
    label = None
    if known_venue and channel in {"official_proceedings", "crossref_publisher_metadata", "official_metadata_api", "official_openreview_api"}:
        status, label = "source_record", venue
    elif reported:
        status, label = "author_reported", reported
    elif known_venue:
        status, label = "editorial_label", venue
    result = {"status": status, "venue": label,
              "kind": publication_kind(paper) if label else None, "doi": paper.get("doi") or None,
              "source_url": paper.get("source_url") or paper.get("url") or ""}
    if status == "source_record" and paper.get("date_kind") in {"publication", "publication_year"}:
        result["year"] = paper.get("year")
    if enriched:
        result.update({key: enriched[key] for key in ("checked_at", "warning", "warnings", "candidates", "provider_outcomes", "lookup_outcome") if key in enriched})
    return result


def present_papers(papers):
    """查询时投影已有论文，避免为增加筛选标签重写原书目或私人记录。"""
    for paper in papers:
        paper["publication"] = publication_info(paper)
        paper.pop("publication_record", None)
        topic_ids = [identifier for identifier in classify_paper(paper)
                     if identifier in TOPIC_LABELS and identifier != "embodied"]
        if topic_ids:
            primary = topic_ids[0]
            topic = TOPIC_LABELS[primary]
            paper.update({"topic": primary, "topic_label_zh": topic["label_zh"], "topic_label_en": topic["label_en"],
                          "topic_ids": topic_ids, "topic_assignment": "keyword_rules"})
        else:
            identifier = paper.get("topic", "unclassified")
            if identifier not in TOPIC_LABELS or identifier == "embodied":
                paper.update({"topic": "unclassified", "topic_label_zh": "待分类", "topic_label_en": "Unclassified"})
                paper["topic_ids"] = []
            else:
                paper["topic_ids"] = [identifier]
    return papers
