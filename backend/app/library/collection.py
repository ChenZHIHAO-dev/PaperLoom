"""在一次列表请求中汇总本人上传的 PDF 与已收藏的云端论文。"""

from pathlib import Path

from ..cards import bookmarks
from ..db import connect
from ..papers.repository import list_saved_papers
from .local_papers import records
from . import folders


def _matches(item, query):
    if not query:
        return True
    paper = item.get("paper", item)
    values = [paper["title"], paper.get("title_zh", ""), *paper.get("authors", []),
              paper.get("filename", ""), paper.get("note", ""), paper.get("arxiv_id", "")]
    searchable = " ".join(value for value in values if isinstance(value, str)).casefold()
    return all(term in searchable for term in query)


def browse(path: Path, user_id: int, source: str, filter_mode: str, query: str,
           offset: int, limit: int, folder: str | None = None):
    local = records(path, user_id)
    cloud_papers = list_saved_papers(path, user_id)
    with connect(path) as db:
        nodes = folders.tree(db, user_id)
        assigned = folders.assignments(db, user_id)
        selected = folders.descendants(nodes, folder) if folder is not None else None
        times = dict(db.execute(
            "SELECT paper_id, strftime('%Y-%m-%dT%H:%M:%SZ',updated_at,'unixepoch') FROM library WHERE user_id=? AND saved=1",
            (user_id,),
        ).fetchall())

    for card in bookmarks.records(path, user_id):
        cloud_papers.append(card)
        times[card["id"]] = card["saved_at"]
    cloud = [{"kind": "cloud", "id": paper["id"], "paper": paper} for paper in cloud_papers]
    words = query.casefold().split()

    def in_scope(item):
        item["folder_id"] = assigned.get((item["kind"], item["id"]))
        return (selected is None or item["folder_id"] in selected) and _matches(item, words)

    local = [item for item in local if in_scope(item)]
    cloud = [item for item in cloud if in_scope(item)]
    combined = local + cloud
    counts = {
        "all": len(combined), "local": len(local), "cloud": len(cloud),
        "notes": sum(bool(item.get("paper", item).get("note")) for item in combined),
    }
    items = [item for item in combined if (source == "all" or item["kind"] == source)
             and (filter_mode != "notes" or item.get("paper", item).get("note"))]

    def sort_key(item):
        if item["kind"] == "local":
            stamp = item["created_at"]
        else:
            stamp = times.get(item["id"]) or item["paper"].get("published_at") or ""
        return stamp, item["id"]

    items.sort(key=sort_key, reverse=True)
    total = len(items)
    page = items[offset:offset + limit]
    next_offset = offset + len(page)
    return {"items": page, "folders": list(nodes.values()), "total": total, "counts": counts, "offset": offset, "limit": limit,
            "has_more": next_offset < total, "next_offset": next_offset if next_offset < total else None}
