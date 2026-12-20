"""保守合并跨来源身份，保留稳定链接、原始书目和每位用户的完整笔记。

调用者把采集路由、论文写入和 record_ingest 放在同一事务中。身份归并不
访问网络；归档中的私人 library 行只用于恢复，绝不能投影到公共论文 API。
"""

import hashlib
import html
import json
import re
import sqlite3
import unicodedata
from contextlib import contextmanager
from datetime import datetime, timezone
from difflib import SequenceMatcher

from ..db import connect


def _stamp():
    return datetime.now(timezone.utc).isoformat()


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _public(paper):
    return {key: value for key, value in paper.items() if key not in {"saved", "note", "search_match"}}


@contextmanager
def _connection(value):
    if isinstance(value, sqlite3.Connection):
        yield value
    else:
        with connect(value) as db:
            yield db


def _exists(db, table):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone())


def _schema(db):
    # execute 而非 executescript：不隐式提交采集方已开始的事务。
    for sql in (
        """CREATE TABLE IF NOT EXISTS paper_aliases (
            alias_id TEXT PRIMARY KEY, canonical_id TEXT NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
            data TEXT NOT NULL, reason TEXT NOT NULL, created_at TEXT NOT NULL)""",
        "CREATE INDEX IF NOT EXISTS paper_alias_target ON paper_aliases(canonical_id)",
        """CREATE TABLE IF NOT EXISTS paper_identity_bibliographies (
            fingerprint TEXT PRIMARY KEY, paper_id TEXT NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
            source_id TEXT NOT NULL, native_id TEXT NOT NULL, data TEXT NOT NULL, recorded_at TEXT NOT NULL)""",
        "CREATE INDEX IF NOT EXISTS paper_bibliography_target ON paper_identity_bibliographies(paper_id)",
        """CREATE TABLE IF NOT EXISTS paper_identity_keys (
            kind TEXT NOT NULL, value TEXT NOT NULL, paper_id TEXT NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
            PRIMARY KEY(kind,value,paper_id))""",
        """CREATE TABLE IF NOT EXISTS paper_identity_archive (
            paper_id TEXT NOT NULL REFERENCES papers(id) ON DELETE CASCADE, kind TEXT NOT NULL,
            original_id TEXT NOT NULL, fingerprint TEXT NOT NULL, data TEXT NOT NULL, archived_at TEXT NOT NULL,
            PRIMARY KEY(paper_id,kind,original_id,fingerprint))""",
    ):
        db.execute(sql)


def normalize_title(value):
    text = html.unescape(re.sub(r"<[^>]+>", " ", str(value or "")))
    text = unicodedata.normalize("NFKD", text).casefold()
    return "".join(char for char in text if char.isalnum())


def _doi(value):
    value = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", str(value or "").strip(), flags=re.I)
    return value.casefold() if re.fullmatch(r"10\.\d{4,9}/[^\s<>\"\x00-\x1f]+", value) else None


def _arxiv(value):
    value = re.sub(r"^(?:arxiv:\s*|https?://(?:www\.)?arxiv\.org/(?:abs|pdf)/)", "", str(value or "").strip(), flags=re.I)
    value = re.sub(r"(?:v\d+)?(?:\.pdf)?$", "", value, flags=re.I)
    return value.casefold() if re.fullmatch(r"(?:\d{4}\.\d{4,5}|[a-z][a-z.-]*/\d{7})", value, flags=re.I) else None


def _strong(paper):
    dois = {value for raw in [paper.get("doi"), *paper.get("_identity_dois", [])] if (value := _doi(raw))}
    arxiv = {value for raw in [paper.get("arxiv_id"), paper.get("id"), *paper.get("_identity_arxiv", [])] if (value := _arxiv(raw))}
    for key in ("url", "source_url", "pdf_url"):
        raw = str(paper.get(key) or "")
        if re.match(r"https?://(?:dx\.)?doi\.org/", raw, flags=re.I) and (value := _doi(raw)):
            dois.add(value)
        if re.match(r"https?://(?:www\.)?arxiv\.org/(?:abs|pdf)/", raw, flags=re.I) and (value := _arxiv(raw)):
            arxiv.add(value)
    return dois, arxiv


def _specific_title(paper):
    title = html.unescape(str(paper.get("title") or "")).strip().casefold()
    words = re.findall(r"\w+", title)
    generic = ("a survey", "survey of", "survey on", "an overview", "introduction to", "editorial", "preface", "proceedings")
    if len(words) <= 10 and title.startswith(generic):
        return False
    return len(normalize_title(title)) >= 24 and (len(words) >= 4 or len(re.findall(r"[\u3400-\u9fff]", title)) >= 12)


def _authors(paper):
    result = []
    for value in paper.get("authors") or []:
        if isinstance(value, dict):
            value = value.get("text") or " ".join(str(value.get(key) or "") for key in ("given", "family"))
        if isinstance(value, str) and normalize_title(value) not in {"", "etal", "others", "unknown"}:
            result.append(normalize_title(value))
    return result


def _author_agreement(left, right):
    left_names, right_names = _authors(left), _authors(right)
    if not left_names or not right_names:
        return False
    # 不用同姓或模糊初始字母建立永久身份；完整列表或至少两位作者一致。
    if len(left_names) == len(right_names) == 1:
        value = (left.get("authors") or [""])[0]
        if isinstance(value, dict):
            value = value.get("text") or " ".join(str(value.get(key) or "") for key in ("given", "family"))
        words = re.findall(r"[^\W\d_]+", str(value), flags=re.UNICODE)
        full_name = sum(len(word) > 1 for word in words) >= 2 or len(re.findall(r"[\u3400-\u9fff]", str(value))) >= 2
        return full_name and left_names == right_names
    return left_names == right_names or (len(set(left_names) & set(right_names)) >= 2 and left_names[0] == right_names[0])


def match_reason(left, right):
    """只有可解释的强证据才返回原因；相互冲突的 DOI/arXiv 永远否决。"""
    ld, la = _strong(left)
    rd, ra = _strong(right)
    if any(len(values) > 1 for values in (ld, rd, la, ra)) or (ld and rd and ld.isdisjoint(rd)) or (la and ra and la.isdisjoint(ra)):
        return None
    title_equal = bool(normalize_title(left.get("title"))) and normalize_title(left.get("title")) == normalize_title(right.get("title"))
    authors_equal = _author_agreement(left, right)
    if (ld & rd) or (la & ra):
        if _authors(left) and _authors(right) and not authors_equal:
            return None
        if left.get("title") and right.get("title") and not title_equal and not authors_equal:
            return None
        # DOI 可能被填错；相同作者不能把完全不同的题名变为同一篇论文。
        # 同一显式 arXiv 身份允许作者一致的版本改题，其余只接受很小的题名修订。
        if (ld & rd) and not (la & ra) and left.get("title") and right.get("title") and not title_equal:
            if SequenceMatcher(None, normalize_title(left["title"]), normalize_title(right["title"])).ratio() < .9:
                return None
        return "compatible_doi" if ld & rd else "compatible_arxiv"
    if title_equal and _specific_title(left) and authors_equal:
        return "exact_title_and_authors"
    return None


def _keys(paper):
    dois, arxiv = _strong(paper)
    return [("doi", value) for value in dois] + [("arxiv", value) for value in arxiv] + (
        [("title", normalize_title(paper.get("title")))] if _specific_title(paper) else [])


def _index(db, paper, canonical_id):
    db.executemany("INSERT OR IGNORE INTO paper_identity_keys VALUES(?,?,?)", [(kind, value, canonical_id) for kind, value in _keys(paper)])


def _view(db, paper):
    """已保存的已核验发表 DOI 参与冲突检查，待核验候选不提供身份凭据。"""
    result = dict(paper)
    dois, arxiv = _strong(paper)
    if _exists(db, "paper_identity_bibliographies"):
        for row in db.execute("SELECT data FROM paper_identity_bibliographies WHERE paper_id=?", (paper["id"],)):
            old_dois, old_arxiv = _strong(json.loads(row[0]))
            dois |= old_dois
            arxiv |= old_arxiv
    if _exists(db, "publication_records"):
        row = db.execute("SELECT data FROM publication_records WHERE paper_id=?", (paper["id"],)).fetchone()
        if row and (record := json.loads(row[0])).get("status") == "verified" and (value := _doi(record.get("doi"))):
            dois.add(value)
    result.update(_identity_dois=sorted(dois), _identity_arxiv=sorted(arxiv))
    return result


def _reindex(db):
    db.execute("DELETE FROM paper_identity_keys")
    for row in db.execute("SELECT data FROM papers"):
        paper = json.loads(row[0])
        _index(db, _view(db, paper), paper["id"])
    for row in db.execute("SELECT paper_id,data FROM paper_identity_bibliographies"):
        _index(db, json.loads(row["data"]), row["paper_id"])


def initialize(path):
    """加法迁移并为已有目录建立本地身份索引，不执行自动合并。"""
    with _connection(path) as db:
        _schema(db)
        _reindex(db)


def resolve_id(db_or_path, paper_id):
    """旧链接、导出和写收藏共用此解析；未知 ID 原样返回，不生成新身份。"""
    with _connection(db_or_path) as db:
        if not _exists(db, "paper_aliases"):
            return paper_id
        visited = set()
        while paper_id not in visited:
            visited.add(paper_id)
            row = db.execute("SELECT canonical_id FROM paper_aliases WHERE alias_id=?", (paper_id,)).fetchone()
            if not row:
                return paper_id
            paper_id = row[0]
        raise ValueError("Paper identity alias cycle detected.")


def native_records(db_or_path, paper_id=None):
    """返回所有原始公共书目（可按规范 ID/旧 ID 限定）；不含 library 私人归档。

    保留原来的 id/title/authors/doi/arxiv_id/type/venue/date/source/url 等全部
    公共字段。别名的原始 ID 不改写；调用者须按真实来源验证发表匹配。
    """
    with _connection(db_or_path) as db:
        canonical = resolve_id(db, paper_id) if paper_id is not None else None
        records = [json.loads(row[0]) for row in db.execute(
            "SELECT data FROM papers" + (" WHERE id=?" if canonical is not None else ""),
            (canonical,) if canonical is not None else ())]
        if _exists(db, "paper_identity_bibliographies"):
            records.extend(json.loads(row[0]) for row in db.execute(
                "SELECT data FROM paper_identity_bibliographies" + (" WHERE paper_id=?" if canonical is not None else ""),
                (canonical,) if canonical is not None else ()))
        if _exists(db, "paper_aliases"):
            records.extend(json.loads(row[0]) for row in db.execute(
                "SELECT data FROM paper_aliases" + (" WHERE canonical_id=?" if canonical is not None else ""),
                (canonical,) if canonical is not None else ()))
    unique = {_json(_public(record)): _public(record) for record in records}
    return list(unique.values())


def native_bibliographies(db_or_path, paper_ids=None):
    """按规范 ID 一次批读来源及其完整原始书目，供 API 来源投影复用。

    返回 {canonical_id: [{source_id, native_id, data}]}，data 不含私人字段。
    独立保留 source_id 列，因此无需把原生记录的显示平台名猜测为采集配置 ID。
    """
    with _connection(db_or_path) as db:
        selected = {resolve_id(db, value) for value in paper_ids} if paper_ids is not None else None
        grouped = {}
        def append(canonical, native_id, source_id, record):
            if selected is not None and canonical not in selected:
                return
            entry = {"source_id": source_id, "native_id": native_id, "data": _public(record)}
            grouped.setdefault(canonical, {})[_json(entry)] = entry
        for row in db.execute("SELECT id,data FROM papers ORDER BY rowid"):
            record = json.loads(row["data"])
            append(row["id"], row["id"], record.get("import_source") or record.get("source") or "unknown", record)
        if _exists(db, "paper_identity_bibliographies"):
            for row in db.execute("SELECT paper_id,native_id,source_id,data FROM paper_identity_bibliographies"):
                append(row["paper_id"], row["native_id"], row["source_id"], json.loads(row["data"]))
        if _exists(db, "paper_aliases"):
            for row in db.execute("SELECT alias_id,canonical_id,data FROM paper_aliases"):
                record = json.loads(row["data"])
                append(row["canonical_id"], row["alias_id"], record.get("import_source") or record.get("source") or "unknown", record)
    return {canonical: list(entries.values()) for canonical, entries in grouped.items()}


def record_ingest(db, paper, source=None, canonical_id=None):
    """在论文写入后、同一事务内归档原生书目并维护增量身份索引。"""
    _schema(db)
    canonical_id = resolve_id(db, canonical_id or paper["id"])
    data = _json(_public(paper))
    source_id = (source or {}).get("id") or paper.get("import_source") or paper.get("source") or "unknown"
    digest = hashlib.sha256((str(source_id) + "\0" + data).encode()).hexdigest()
    db.execute("INSERT OR IGNORE INTO paper_identity_bibliographies VALUES(?,?,?,?,?,?)",
               (digest, canonical_id, source_id, paper["id"], data, _stamp()))
    _index(db, paper, canonical_id)
    if paper["id"] != canonical_id:
        db.execute("INSERT OR IGNORE INTO paper_aliases VALUES(?,?,?,?,?)",
                   (paper["id"], canonical_id, data, "ingest_identity_match", _stamp()))


def apply_public_merge(primary, other):
    """规范记录优先，仅补缺字段；标签并集，原文和来源差异留在原生书目中。"""
    result = _public(primary)
    provenance = dict(result.get("field_provenance") or {})
    for key, value in _public(other).items():
        if key == "id":
            continue
        if result.get(key) in (None, "", [], {}) and value not in (None, "", [], {}):
            result[key] = value
            if key in (other.get("field_provenance") or {}):
                provenance[key] = other["field_provenance"][key]
    if primary.get("tags") or other.get("tags"):
        result["tags"] = list(dict.fromkeys([*primary.get("tags", []), *other.get("tags", [])]))
    if provenance:
        result["field_provenance"] = provenance
    if not primary.get("authors") and other.get("authors"):
        result["author_list_complete"] = other.get("author_list_complete", False)
    if "bibliography_only" in result:
        result["bibliography_only"] = not bool(result.get("abstract"))
    return result


def route_ingest(db, paper, source=None):
    """写入前解析已登记别名/唯一可靠候选；歧义保留独立记录，绝不猜测。

    返回新字典、不修改输入。跨来源时保留规范记录的已有字段；写入后须
    用原生输入调用 record_ingest，从而保留每个采集渠道的完整书目和版本。
    """
    _schema(db)
    native_id = paper["id"]
    canonical_id = resolve_id(db, native_id)
    row = db.execute("SELECT data FROM papers WHERE id=?", (canonical_id,)).fetchone()
    if row:
        old = json.loads(row[0])
        if canonical_id != native_id and not match_reason(_view(db, old), paper):
            raise ValueError("Incoming bibliography conflicts with its saved identity alias.")
        # 迁移前的原始主记录也要在本次写入覆盖它之前留档。
        record_ingest(db, old, canonical_id=canonical_id)
        if canonical_id == native_id:
            return dict(paper)
        return apply_public_merge(old, paper)
    ids = set()
    for kind, value in _keys(paper):
        ids.update(row[0] for row in db.execute("SELECT paper_id FROM paper_identity_keys WHERE kind=? AND value=?", (kind, value)))
    candidates = []
    for candidate_id in sorted(ids):
        old = json.loads(db.execute("SELECT data FROM papers WHERE id=?", (candidate_id,)).fetchone()[0])
        if match_reason(_view(db, old), paper):
            candidates.append(old)
    if len(candidates) == 1:
        record_ingest(db, candidates[0], canonical_id=candidates[0]["id"])
        return apply_public_merge(candidates[0], paper)
    return dict(paper)


def _archive(db, canonical_id, kind, original_id, value):
    data = _json(value)
    digest = hashlib.sha256(data.encode()).hexdigest()
    db.execute("INSERT OR IGNORE INTO paper_identity_archive VALUES(?,?,?,?,?,?)",
               (canonical_id, kind, original_id, digest, data, _stamp()))


def _merge_library(db, canonical_id, other_id):
    if not _exists(db, "library"):
        return
    for row in db.execute("SELECT * FROM library WHERE paper_id=?", (other_id,)).fetchall():
        incoming = dict(row)
        old_row = db.execute("SELECT * FROM library WHERE user_id=? AND paper_id=?", (row["user_id"], canonical_id)).fetchone()
        _archive(db, canonical_id, "library", other_id, incoming)
        if old_row:
            old = dict(old_row)
            _archive(db, canonical_id, "library", canonical_id, old)
            if old["note"] and incoming["note"] and old["note"] != incoming["note"]:
                # 两段原文逐字保留；只添加稳定 ID 标头，不截断、不按 note 最大输入长度裁剪。
                note = f"[Original paper: {canonical_id}]\n{old['note']}\n\n[Original paper: {other_id}]\n{incoming['note']}"
            else:
                note = old["note"] or incoming["note"]
            db.execute("UPDATE library SET saved=?,note=?,updated_at=? WHERE user_id=? AND paper_id=?",
                       (int(bool(old["saved"] or incoming["saved"])), note, max(old["updated_at"], incoming["updated_at"]), row["user_id"], canonical_id))
        else:
            db.execute("INSERT INTO library(user_id,paper_id,saved,note,updated_at) VALUES(?,?,?,?,?)",
                       (row["user_id"], canonical_id, row["saved"], row["note"], row["updated_at"]))
    db.execute("DELETE FROM library WHERE paper_id=?", (other_id,))


def _merge_publication(db, canonical_id, other_id):
    if not _exists(db, "publication_records"):
        return
    incoming = db.execute("SELECT * FROM publication_records WHERE paper_id=?", (other_id,)).fetchone()
    if not incoming:
        return
    old = db.execute("SELECT * FROM publication_records WHERE paper_id=?", (canonical_id,)).fetchone()
    _archive(db, canonical_id, "publication", other_id, dict(incoming))
    if old:
        _archive(db, canonical_id, "publication", canonical_id, dict(old))
        left, right = json.loads(old["data"]), json.loads(incoming["data"])
        # 已核验关联优先；同级别保留规范记录，全部原始结果仍在归档中。
        preferred = dict(incoming) if right.get("status") == "verified" and left.get("status") != "verified" else dict(old)
        merged = json.loads(preferred["data"])
        for key in ("evidence", "candidates"):
            combined = [*(left.get(key) or []), *(right.get(key) or [])]
            if combined:
                merged[key] = list({_json(value): value for value in combined}.values())
        preferred["data"] = _json(merged)
    else:
        preferred = dict(incoming)
    db.execute("""INSERT INTO publication_records(paper_id,data,checked_at,next_check_at,fingerprint,error)
                  VALUES(?,?,?,?,?,?) ON CONFLICT(paper_id) DO UPDATE SET data=excluded.data,
                  checked_at=excluded.checked_at,next_check_at=excluded.next_check_at,
                  fingerprint=excluded.fingerprint,error=excluded.error""",
               (canonical_id, preferred["data"], preferred["checked_at"], preferred["next_check_at"], preferred["fingerprint"], preferred["error"]))
    db.execute("DELETE FROM publication_records WHERE paper_id=?", (other_id,))


def _merge(db, canonical_id, other_id, reason):
    primary = json.loads(db.execute("SELECT data FROM papers WHERE id=?", (canonical_id,)).fetchone()[0])
    other = json.loads(db.execute("SELECT data FROM papers WHERE id=?", (other_id,)).fetchone()[0])
    record_ingest(db, primary, canonical_id=canonical_id)
    record_ingest(db, other, canonical_id=canonical_id)
    _merge_library(db, canonical_id, other_id)
    _merge_publication(db, canonical_id, other_id)
    if _exists(db, "source_items"):
        db.execute("INSERT OR IGNORE INTO source_items SELECT source_id,? FROM source_items WHERE paper_id=?", (canonical_id, other_id))
        db.execute("DELETE FROM source_items WHERE paper_id=?", (other_id,))
    if _exists(db, "source_versions"):
        for row in db.execute("SELECT * FROM source_versions WHERE paper_id=?", (other_id,)).fetchall():
            _archive(db, canonical_id, "source_version", other_id, dict(row))
            collision = db.execute("SELECT * FROM source_versions WHERE paper_id=? AND source_version=?", (canonical_id, row["source_version"])).fetchone()
            if collision:
                _archive(db, canonical_id, "source_version", canonical_id, dict(collision))
            db.execute("INSERT OR IGNORE INTO source_versions(paper_id,source_version,data,seen_at) VALUES(?,?,?,?)",
                       (canonical_id, row["source_version"], row["data"], row["seen_at"]))
        db.execute("DELETE FROM source_versions WHERE paper_id=?", (other_id,))
    # 先迁移所有依赖再删除，外键始终开启；嵌套别名也压平到同一规范 ID。
    if _exists(db, 'analysis_jobs'):
        # 私人分析与原始材料版本保留；只迁移外键，不拼接或公开不同用户的结果。
        db.execute('UPDATE analysis_jobs SET paper_id=? WHERE paper_id=?', (canonical_id, other_id))
    if _exists(db, 'paper_analysis_jobs'):
        db.execute('UPDATE paper_analysis_jobs SET paper_id=? WHERE paper_id=?', (canonical_id, other_id))
    if _exists(db, 'paper_fulltexts'):
        db.execute('UPDATE paper_fulltexts SET paper_id=? WHERE paper_id=?', (canonical_id, other_id))
    if _exists(db, 'analysis_managed_tasks'):
        db.execute('UPDATE analysis_managed_tasks SET paper_id=? WHERE paper_id=?', (canonical_id, other_id))
    if _exists(db, 'chat_conversations'):
        # Migrate the public pointer without changing owner or frozen sources.
        db.execute('UPDATE chat_conversations SET paper_id=? WHERE paper_id=?', (canonical_id, other_id))
    for visual_table in ('vision_assets', 'paper_visual_cache'):
        if _exists(db, visual_table):
            db.execute('UPDATE ' + visual_table + ' SET paper_id=? WHERE paper_id=?', (canonical_id, other_id))
    db.execute("UPDATE paper_aliases SET canonical_id=? WHERE canonical_id=?", (canonical_id, other_id))
    db.execute("UPDATE paper_identity_bibliographies SET paper_id=? WHERE paper_id=?", (canonical_id, other_id))
    for row in db.execute("SELECT * FROM paper_identity_archive WHERE paper_id=?", (other_id,)).fetchall():
        _archive(db, canonical_id, row["kind"], row["original_id"], json.loads(row["data"]))
    db.execute("DELETE FROM paper_identity_archive WHERE paper_id=?", (other_id,))
    db.execute("INSERT OR REPLACE INTO paper_aliases VALUES(?,?,?,?,?)", (other_id, canonical_id, _json(_public(other)), reason, _stamp()))
    combined = apply_public_merge(primary, other)
    db.execute("UPDATE papers SET data=? WHERE id=?", (_json(combined), canonical_id))
    db.execute("DELETE FROM papers WHERE id=?", (other_id,))
    _index(db, _view(db, combined), canonical_id)


def _canonical(db, ids, rows):
    from .seed import PAPERS

    seeds = {paper["id"] for paper in PAPERS}
    alias_targets = {row[0] for row in db.execute("SELECT DISTINCT canonical_id FROM paper_aliases")}
    private = {}
    if _exists(db, "library"):
        private = {row["paper_id"]: (row["notes"], row["saves"]) for row in db.execute(
            "SELECT paper_id,SUM(CASE WHEN note<>'' THEN 1 ELSE 0 END) AS notes,SUM(saved) AS saves FROM library GROUP BY paper_id")}
    return max(ids, key=lambda paper_id: (
        paper_id in alias_targets, private.get(paper_id, (0, 0))[0] > 0, paper_id in seeds,
        bool(_strong(rows[paper_id][1])[1]), private.get(paper_id, (0, 0))[1] > 0,
        -rows[paper_id][0], paper_id))


def deduplicate(path, dry_run=False):
    """单事务保守归并；dry_run 连新增身份表/索引也回滚，只返回可复核 ID 报告。

    共享弱记录不能桥接相互矛盾的强身份。存在歧义的整个连通分量留待核验，
    不做部分猜测。报告只含公共 ID/规则与数量，绝不包含私人笔记。
    """
    with _connection(path) as db:
        if db.in_transaction:
            raise ValueError("Deduplication requires its own transaction.")
        db.execute("BEGIN IMMEDIATE")
        try:
            _schema(db)
            _reindex(db)
            rows = {row["id"]: (row["position"], _view(db, json.loads(row["data"])))
                    for row in db.execute("SELECT rowid AS position,id,data FROM papers ORDER BY rowid")}
            by_key = {}
            for row in db.execute("SELECT kind,value,paper_id FROM paper_identity_keys"):
                by_key.setdefault((row["kind"], row["value"]), set()).add(row["paper_id"])
            pairs = {tuple(sorted((left, right))) for ids in by_key.values() for left in ids for right in ids if left < right}
            graph = {paper_id: set() for paper_id in rows}
            rejected = []
            for left, right in sorted(pairs):
                if match_reason(rows[left][1], rows[right][1]):
                    graph[left].add(right)
                    graph[right].add(left)
                else:
                    rejected.append({"ids": [left, right], "reason": "conflicting_or_insufficient_identity"})
            visited, groups, ambiguous = set(), [], []
            for paper_id in rows:
                if paper_id in visited or not graph[paper_id]:
                    continue
                pending, group = [paper_id], set()
                while pending:
                    current = pending.pop()
                    if current not in group:
                        group.add(current)
                        pending.extend(graph[current] - group)
                visited |= group
                if any(not match_reason(rows[left][1], rows[right][1]) for left in group for right in group if left < right):
                    ambiguous.append({"ids": sorted(group), "reason": "incompatible_identity_bridge"})
                    continue
                canonical = _canonical(db, group, rows)
                merged_ids = sorted(group - {canonical})
                reasons = {other: match_reason(rows[canonical][1], rows[other][1]) for other in merged_ids}
                groups.append({"canonical_id": canonical, "merged_ids": merged_ids, "reasons": reasons})
                for other in merged_ids:
                    _merge(db, canonical, other, reasons[other])
            before = len(rows)
            removed = sum(len(group["merged_ids"]) for group in groups)
            report = {"dry_run": bool(dry_run), "before": before, "after": before - removed,
                      "merged": removed, "groups": groups, "ambiguous": ambiguous,
                      "rejected_pairs": rejected, "aliases": db.execute("SELECT COUNT(*) FROM paper_aliases").fetchone()[0]}
            if dry_run:
                db.rollback()
            else:
                db.commit()
            return report
        except BaseException:
            db.rollback()
            raise
