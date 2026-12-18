"""管理公共和私人论文 ID，既保留公共外键，也保留已删除上传的历史任务。"""

# 真正的私有文件标识与 local_library_papers 一致。虚拟列不改变旧写入的列数。
_CATALOG_TARGET = """catalog_paper_id TEXT GENERATED ALWAYS AS (
    CASE WHEN length(paper_id)=38 AND substr(paper_id,1,6)='local-'
        AND substr(paper_id,7) NOT GLOB '*[^0-9a-f]*' THEN NULL ELSE paper_id END
) VIRTUAL REFERENCES papers(id)"""

_TABLES = {"paper_analysis_jobs", "analysis_managed_tasks"}
_OLD_TARGET = "paper_id TEXT NOT NULL REFERENCES papers(id)"


def initialize(path, table, schema):
    """只迁移指定的两张任务表，原索引、引用子表和账本行保持不变。"""
    from ..db import connect

    if table not in _TABLES:
        raise ValueError("Unsupported analysis task table")
    upgraded = schema.replace(_OLD_TARGET, "paper_id TEXT NOT NULL," + _CATALOG_TARGET)
    with connect(path) as db:
        # SQLite 的表重建事务中不能切换 foreign_keys。只在本专用连接
        # 上临时关闭约束检查，提交前核验外键后关闭此连接。
        db.execute("PRAGMA foreign_keys=OFF")
        db.execute("BEGIN IMMEDIATE")
        current = db.execute("SELECT name FROM sqlite_schema WHERE type='table' AND name=?", (table,)).fetchone()
        if current is None:
            db.execute(f"CREATE TABLE {table} ({upgraded})")
            return

        references = db.execute(f"PRAGMA foreign_key_list({table})").fetchall()
        if any(row["table"] == "papers" and row["from"] == "catalog_paper_id" for row in references):
            return
        if not any(row["table"] == "papers" and row["from"] == "paper_id" for row in references):
            raise RuntimeError("Unexpected analysis task schema")
        columns = [row["name"] for row in db.execute(f"PRAGMA table_info({table})")]
        saved_definitions = db.execute(
            "SELECT sql FROM sqlite_schema WHERE tbl_name=? AND type IN ('index','trigger') AND sql IS NOT NULL",
            (table,),
        ).fetchall()
        replacement = table + "_with_local_targets"
        names = ",".join('"' + name.replace('"', '""') + '"' for name in columns)
        db.execute(f"CREATE TABLE {replacement} ({upgraded})")
        db.execute(f"INSERT INTO {replacement}(rowid,{names}) SELECT rowid,{names} FROM {table}")
        db.execute(f"DROP TABLE {table}")
        db.execute(f"ALTER TABLE {replacement} RENAME TO {table}")
        for row in saved_definitions:
            db.execute(row["sql"])
        if db.execute("PRAGMA foreign_key_check").fetchone():
            raise RuntimeError("Analysis task migration would leave invalid references")
