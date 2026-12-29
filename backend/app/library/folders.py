"""个人论文库的虚拟文件夹。归档只保存引用，不复制或移动原 PDF。"""

from collections import defaultdict
from uuid import uuid4

from fastapi import HTTPException

from ..cards.bookmarks import standalone_id
from ..db import connect
from ..papers.identity import resolve_id


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS library_folders (
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            id TEXT NOT NULL,
            parent_id TEXT,
            name TEXT NOT NULL,
            PRIMARY KEY(user_id,id),
            FOREIGN KEY(user_id,parent_id) REFERENCES library_folders(user_id,id)
        );
        CREATE TABLE IF NOT EXISTS library_folder_items (
            user_id INTEGER NOT NULL,
            kind TEXT NOT NULL CHECK(kind IN ('cloud','local')),
            paper_id TEXT NOT NULL,
            folder_id TEXT NOT NULL,
            PRIMARY KEY(user_id,kind,paper_id),
            FOREIGN KEY(user_id,folder_id) REFERENCES library_folders(user_id,id) ON DELETE CASCADE
        );
    """)


def _reject(code="folder_not_found", status=404):
    raise HTTPException(status, detail={"code": code, "message": "Library folder request failed."})


def tree(db, user_id):
    return {row["id"]: dict(row) for row in db.execute(
        "SELECT id,parent_id,name FROM library_folders WHERE user_id=? ORDER BY name COLLATE NOCASE,id",
        (user_id,),
    )}


def descendants(nodes, folder):
    """筛选父目录时包含子目录，未归档使用单独的空引用。"""
    if folder == "unfiled":
        return {None}
    if folder not in nodes:
        _reject()
    children = defaultdict(list)
    for node in nodes.values():
        children[node["parent_id"]].append(node["id"])
    selected, queue = set(), [folder]
    while queue:
        item = queue.pop()
        selected.add(item)
        queue.extend(children[item])
    return selected


def write_folder(path, user_id, name, parent_id=None, folder_id=None):
    name = name.strip()
    if not name or not name.isprintable() or "/" in name:
        _reject("invalid_folder_name", 422)
    with connect(path) as db:
        # 名称冲突检查、深度检查和写入在同一个锁内，避免并发创建同名目录。
        db.execute("BEGIN IMMEDIATE")
        nodes = tree(db, user_id)
        if folder_id is not None:
            if folder_id not in nodes:
                _reject()
            parent_id = nodes[folder_id]["parent_id"]
        if parent_id is not None and parent_id not in nodes:
            _reject()
        if any(node["parent_id"] == parent_id and node["name"].casefold() == name.casefold()
               and node["id"] != folder_id for node in nodes.values()):
            _reject("folder_name_taken", 409)
        if folder_id is None:
            ancestor = parent_id
            depth = 1
            while ancestor:
                depth += 1
                ancestor = nodes[ancestor]["parent_id"]
            if depth > 8 or len(nodes) >= 500:
                _reject("folder_limit", 409)
            folder_id = uuid4().hex
            db.execute("INSERT INTO library_folders(user_id,id,parent_id,name) VALUES(?,?,?,?)",
                       (user_id, folder_id, parent_id, name))
        else:
            db.execute("UPDATE library_folders SET name=? WHERE user_id=? AND id=?", (name, user_id, folder_id))
    return {"id": folder_id, "parent_id": parent_id, "name": name}


def assignments(db, user_id):
    """合并论文身份后仍能找到旧 ID 的归档。出现冲突时优先规范 ID。"""
    rows = db.execute("""
        SELECT f.kind, COALESCE(a.canonical_id,f.paper_id), f.folder_id
        FROM library_folder_items f
        LEFT JOIN paper_aliases a ON f.kind='cloud' AND a.alias_id=f.paper_id
        LEFT JOIN paper_cards c ON f.kind='cloud' AND c.id=f.paper_id
        WHERE f.user_id=? AND (c.id IS NULL OR c.status='published')
        ORDER BY a.alias_id IS NULL,f.paper_id
    """, (user_id,))
    return {(kind, paper_id): folder for kind, paper_id, folder in rows}


def unfile(db, user_id, kind, paper_id):
    db.execute("""
        DELETE FROM library_folder_items WHERE user_id=? AND kind=? AND
        (paper_id=? OR (kind='cloud' AND paper_id IN
          (SELECT alias_id FROM paper_aliases WHERE canonical_id=?)))
    """, (user_id, kind, paper_id, paper_id))


def move(path, user_id, kind, paper_id, folder_id):
    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        if folder_id is not None and folder_id not in tree(db, user_id):
            _reject()
        if kind == "cloud" and standalone_id(paper_id):
            lookup = "SELECT 1 FROM card_bookmarks WHERE user_id=? AND card_id=?"
        elif kind == "cloud":
            paper_id = resolve_id(db, paper_id)
            lookup = "SELECT 1 FROM library WHERE user_id=? AND paper_id=? AND saved=1"
        else:
            lookup = "SELECT 1 FROM local_library_papers WHERE user_id=? AND id=?"
        if not db.execute(lookup, (user_id, paper_id)).fetchone():
            _reject("library_item_not_found")
        unfile(db, user_id, kind, paper_id)
        if folder_id is not None:
            db.execute("INSERT INTO library_folder_items(user_id,kind,paper_id,folder_id) VALUES(?,?,?,?)",
                       (user_id, kind, paper_id, folder_id))


def remove(path, user_id, folder_id):
    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        nodes = tree(db, user_id)
        if folder_id not in nodes:
            _reject()
        if any(node["parent_id"] == folder_id for node in nodes.values()) or folder_id in assignments(db, user_id).values():
            _reject("folder_not_empty", 409)
        db.execute("DELETE FROM library_folders WHERE user_id=? AND id=?", (user_id, folder_id))
