"""显式升级旧环境分析配置；默认仅预览，不参与应用运行时。

只连接已经初始化的数据库。个人显式值优先，旧管理员的环境密钥仅归其
本人；迁移不创建账户、任务、请求或模型调用，输出只含计数和固定错误码。
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import time
from collections.abc import Mapping
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

if TYPE_CHECKING:
    from ..settings import Settings


LEGACY_NAMES = frozenset({
    "ANALYSIS_API_BASE_URL", "ANALYSIS_API_KEY", "ANALYSIS_MODEL",
    "ANALYSIS_TIMEOUT_SECONDS", "ANALYSIS_MAX_OUTPUT_TOKENS", "ANALYSIS_DAILY_REQUESTS",
    "ANALYSIS_THINKING", "ANALYSIS_JSON_MODE", "ANALYSIS_STREAM",
    "ANALYSIS_OUTPUT_TOKEN_PARAMETER", "ANALYSIS_PROXY_URL",
    # Presence can identify an old deployment, but obsolete global controls do
    # not silently enable personal work or reintroduce input truncation.
    "ANALYSIS_ENABLED", "ANALYSIS_MAX_CHARS", "ANALYSIS_BILINGUAL",
    "ANALYSIS_AUTO_REVIEW", "ANALYSIS_WORKFLOW",
})


class MigrationError(Exception):
    """Never propagate configuration values, file names or SQLite messages."""

    def __init__(self, code):
        self.code = code
        super().__init__("Analysis configuration migration could not be completed.")


def read_legacy_environment(env_file=None, *, environ=None):
    """Only this upgrade tool reads retired ANALYSIS_* environment variables.

    A supplied dotenv file is the lower-priority source, matching the former
    explicit-process-environment precedence. Reading it never mutates os.environ.
    """
    values = {}
    if env_file is not None:
        try:
            source = Path(env_file)
            if not source.is_file() or source.stat().st_size > 2 * 1024 * 1024:
                raise MigrationError("legacy_environment_unavailable")
            from dotenv import dotenv_values
            parsed = dotenv_values(source, encoding="utf-8")
            values.update({name: value for name, value in parsed.items() if name in LEGACY_NAMES})
        except MigrationError:
            raise
        except (OSError, ValueError, UnicodeError):
            raise MigrationError("legacy_environment_unavailable") from None
    current = os.environ if environ is None else environ
    if not isinstance(current, Mapping):
        raise MigrationError("invalid_legacy_environment")
    values.update({name: value for name, value in current.items() if name in LEGACY_NAMES})
    return values


def _text(values, name, default=""):
    value = values.get(name, default)
    if value is None:
        return default
    if not isinstance(value, str):
        raise MigrationError("invalid_legacy_environment")
    return value.strip()


def _boolean(values, name, default):
    value = _text(values, name, "")
    if not value:
        return default
    if value not in {"true", "false"}:
        raise MigrationError("invalid_legacy_environment")
    return value == "true"


def _proxy(value, code):
    """Proxy settings are returned by owner configuration GET; never store secrets there."""
    if not isinstance(value, str) or len(value) > 2048 or any(ord(char) < 32 for char in value):
        raise MigrationError(code)
    normalized = value.strip()
    if normalized:
        try:
            url = urlsplit(normalized)
            if (url.scheme not in {"http", "https"} or not url.hostname
                    or url.username is not None or url.password is not None
                    or url.query or url.fragment or url.path not in {"", "/"}
                    or (url.port is not None and not 0 < url.port < 65536)):
                raise MigrationError(code)
        except ValueError:
            raise MigrationError(code) from None
    return normalized


def _legacy_defaults(values):
    try:
        daily = max(1, min(1000, int(_text(values, "ANALYSIS_DAILY_REQUESTS", "20"))))
        timeout = max(5, min(3600, int(_text(values, "ANALYSIS_TIMEOUT_SECONDS", "900"))))
        raw_limit = _text(values, "ANALYSIS_MAX_OUTPUT_TOKENS")
        limit = None if not raw_limit or raw_limit == "0" else int(raw_limit)
        if limit is not None:
            if limit < 0:
                raise ValueError()
            limit = min(8000, max(1, limit))  # Preserve the retired get_settings cap.
    except (TypeError, ValueError, OverflowError):
        raise MigrationError("invalid_legacy_environment") from None
    mode = _text(values, "ANALYSIS_JSON_MODE", "json_object")
    if mode not in {"json_object", "prompt"}:
        raise MigrationError("invalid_legacy_environment")
    # The former adapter chose max_tokens only for this literal value; all
    # other values used max_completion_tokens. Freeze that effective behavior.
    parameter = "max_tokens" if _text(values, "ANALYSIS_OUTPUT_TOKEN_PARAMETER") == "max_tokens" else "max_completion_tokens"
    return {"enabled": False, "daily_requests": daily, "timeout_seconds": timeout,
            "thinking": _boolean(values, "ANALYSIS_THINKING", None),
            "json_mode": mode, "stream": _boolean(values, "ANALYSIS_STREAM", True),
            "max_output_tokens": limit, "output_token_parameter": parameter}


def _connect(path, *, writable):
    try:
        target = Path(path).resolve()
        if not target.is_file():
            raise MigrationError("database_unavailable")
        db = sqlite3.connect(target.as_uri() + ("?mode=rw" if writable else "?mode=ro"), uri=True, timeout=10)
        db.row_factory = sqlite3.Row
        return db
    except MigrationError:
        raise
    except (OSError, ValueError, sqlite3.Error):
        raise MigrationError("database_unavailable") from None


def _schema(db):
    required = {"users": {"id", "username"},
                "analysis_user_config": {"user_id", "revision", "data", "api_key", "updated_at"}}
    for table, columns in required.items():
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
            raise MigrationError("database_not_initialized")
        if not columns <= {row["name"] for row in db.execute("PRAGMA table_info(" + table + ")")}:
            raise MigrationError("database_not_initialized")


def _plan(db, username, values):
    defaults = _legacy_defaults(values)
    raw_proxy = values.get("ANALYSIS_PROXY_URL", "")
    legacy_proxy = _proxy("" if raw_proxy is None else raw_proxy, "invalid_legacy_environment")
    users = db.execute("SELECT id,username FROM users ORDER BY id").fetchall()
    existing = {row["user_id"]: row for row in db.execute("SELECT * FROM analysis_user_config")}
    plan, unchanged = [], 0
    for user in users:
        row = existing.get(user["id"])
        try:
            previous = json.loads(row["data"]) if row else {}
        except (TypeError, ValueError):
            raise MigrationError("invalid_personal_config") from None
        if not isinstance(previous, dict) or (row is not None and (type(row["revision"]) is not int or row["revision"] < 0)):
            raise MigrationError("invalid_personal_config")
        principal = user["username"] == username
        initial = {**defaults,
                   "api_base_url": _text(values, "ANALYSIS_API_BASE_URL") if principal else "",
                   "model": _text(values, "ANALYSIS_MODEL") if principal else "",
                   "proxy_url": legacy_proxy if principal else ""}
        merged = {**initial, **previous}  # Explicit false, zero, null and future keys remain explicit.
        _proxy(merged["proxy_url"], "invalid_personal_config")
        inherited_key = _text(values, "ANALYSIS_API_KEY") if principal else ""
        key = row["api_key"] if row is not None and row["api_key"] is not None else inherited_key
        if not isinstance(key, str):
            raise MigrationError("invalid_personal_config")
        if row is not None and merged == previous and key == row["api_key"]:
            unchanged += 1
            continue
        plan.append({"user_id": user["id"], "data": merged, "api_key": key,
                     "revision": row["revision"] + 1 if row is not None else 1, "created": row is None})
    return len(users), unchanged, plan


def _backup(source_path, backup_path):
    """The caller holds the source write lock; a second reader backs up pre-write data."""
    created = False
    destination = None
    try:
        destination = Path(backup_path).resolve()
        if destination == Path(source_path).resolve() or not destination.parent.is_dir():
            raise MigrationError("backup_unavailable")
        descriptor = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        created = True
        os.close(descriptor)
        deadline = time.monotonic() + 30
        def progress(status, remaining, total):
            if time.monotonic() > deadline:
                raise MigrationError("backup_unavailable")
        with closing(_connect(source_path, writable=False)) as source, closing(sqlite3.connect(destination)) as saved:
            source.backup(saved, pages=256, progress=progress, sleep=0.01)
            if saved.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise MigrationError("backup_unavailable")
        destination.chmod(0o600)
    except FileExistsError:
        raise MigrationError("backup_exists") from None
    except MigrationError:
        if created and destination is not None:
            destination.unlink(missing_ok=True)
        raise
    except (OSError, ValueError, sqlite3.Error):
        if created and destination is not None:
            destination.unlink(missing_ok=True)
        raise MigrationError("backup_unavailable") from None


def migrate(base: Settings, legacy=None, *, apply=False, backup_path=None):
    """Freeze old effective personal values, without enabling work or resetting audits.

    Pass legacy={} to explicitly ignore the process environment. A deployment
    without retired variables is a no-op; this function is never called by the
    runtime startup path. Actual profile changes increment its optimistic revision.
    """
    if type(apply) is not bool:
        raise MigrationError("invalid_migration_request")
    supplied = read_legacy_environment() if legacy is None else legacy
    if not isinstance(supplied, Mapping):
        raise MigrationError("invalid_legacy_environment")
    values = {name: value for name, value in supplied.items() if name in LEGACY_NAMES}
    report = {"mode": "apply" if apply else "preview", "legacy_detected": bool(values),
              "users_considered": 0, "profiles_created": 0, "profiles_updated": 0,
              "profiles_unchanged": 0, "backup_created": False, "applied": False}
    if not values:
        return report
    try:
        with closing(_connect(base.database_path, writable=apply)) as db:
            try:
                db.execute("PRAGMA foreign_keys=ON")
                if not apply:
                    db.execute("PRAGMA query_only=ON")
                db.execute("BEGIN IMMEDIATE" if apply else "BEGIN")
                _schema(db)
                count, unchanged, plan = _plan(db, base.admin_username, values)
                report.update(users_considered=count, profiles_unchanged=unchanged,
                              profiles_created=sum(row["created"] for row in plan),
                              profiles_updated=sum(not row["created"] for row in plan))
                if apply and plan:
                    if backup_path is not None:
                        _backup(base.database_path, backup_path)
                        report["backup_created"] = True
                    now = datetime.now(timezone.utc).isoformat()
                    for row in plan:
                        db.execute("""INSERT INTO analysis_user_config(user_id,revision,data,api_key,updated_at) VALUES(?,?,?,?,?)
                            ON CONFLICT(user_id) DO UPDATE SET revision=excluded.revision,data=excluded.data,
                            api_key=excluded.api_key,updated_at=excluded.updated_at""",
                                   (row["user_id"], row["revision"], json.dumps(row["data"], ensure_ascii=False, sort_keys=True),
                                    row["api_key"], now))
                    db.commit()
                    report["applied"] = True
                else:
                    db.rollback()
            except BaseException:
                db.rollback()
                raise
    except MigrationError:
        raise
    except (OSError, TypeError, ValueError, sqlite3.Error):
        raise MigrationError("migration_failed") from None
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description="Preview or explicitly migrate retired analysis environment settings into personal profiles.")
    parser.add_argument("--database", type=Path, help="Existing initialized application database")
    parser.add_argument("--env-file", type=Path, help="Optional private legacy dotenv file; explicit process values take priority")
    parser.add_argument("--backup", type=Path, help="Create a new private SQLite recovery copy before changed profiles are written")
    parser.add_argument("--apply", action="store_true", help="Apply the previewed migration; default is read-only")
    args = parser.parse_args(argv)
    try:
        from ..settings import get_settings
        base = get_settings()
        if args.database is not None:
            base = replace(base, database_path=args.database.resolve())
        result = migrate(base, read_legacy_environment(args.env_file), apply=args.apply, backup_path=args.backup)
    except MigrationError as error:
        print(json.dumps({"error": error.code}), file=sys.stderr)
        return 2
    except (OSError, ValueError, RuntimeError, sqlite3.Error):
        print(json.dumps({"error": "migration_failed"}), file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
