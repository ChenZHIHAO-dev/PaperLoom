"""旧环境配置升级只使用隔离 SQLite 和虚构凭据，不连接应用或模型。"""
import json
import os
import sqlite3
from contextlib import closing
from types import SimpleNamespace

import pytest

from app.analysis.config_migration import LEGACY_NAMES, MigrationError, main, migrate, read_legacy_environment


KEY = "fixture-legacy-key-must-never-be-printed"
PERSONAL_KEY = "fixture-personal-key-must-not-be-overwritten"
MODEL = "fixture-private-legacy-model"
URL = "https://private-model.fixture.invalid/v1"
PROXY = "http://127.0.0.1:17890"
LEGACY = {
    "ANALYSIS_API_BASE_URL": URL, "ANALYSIS_MODEL": MODEL, "ANALYSIS_API_KEY": KEY,
    "ANALYSIS_DAILY_REQUESTS": "30", "ANALYSIS_TIMEOUT_SECONDS": "900",
    "ANALYSIS_THINKING": "true", "ANALYSIS_JSON_MODE": "prompt", "ANALYSIS_STREAM": "true",
    "ANALYSIS_MAX_OUTPUT_TOKENS": "", "ANALYSIS_OUTPUT_TOKEN_PARAMETER": "max_tokens",
    "ANALYSIS_PROXY_URL": PROXY,
}


@pytest.fixture
def catalog(tmp_path):
    path = tmp_path / "existing # personal.sqlite3"
    with closing(sqlite3.connect(path)) as db:
        db.executescript("""PRAGMA foreign_keys=ON;
            CREATE TABLE users(id INTEGER PRIMARY KEY,username TEXT NOT NULL,role TEXT NOT NULL);
            INSERT INTO users VALUES(1,'legacy-admin','admin');
            INSERT INTO users VALUES(2,'ordinary-user','user');
            INSERT INTO users VALUES(3,'another-admin','admin');
            INSERT INTO users VALUES(4,'explicit-clear-user','user');
            CREATE TABLE analysis_user_config(user_id INTEGER PRIMARY KEY REFERENCES users(id),
                revision INTEGER NOT NULL,data TEXT NOT NULL,api_key TEXT,updated_at TEXT NOT NULL);
            CREATE TABLE paper_analysis_jobs(id TEXT PRIMARY KEY,status TEXT,result TEXT);
            CREATE TABLE analysis_call_reservations(id TEXT PRIMARY KEY,job_id TEXT,status TEXT,day TEXT);
            CREATE TABLE analysis_managed_tasks(id TEXT PRIMARY KEY,user_id INTEGER,status TEXT);
            CREATE TABLE library(user_id INTEGER,paper_id TEXT,note TEXT);
            INSERT INTO paper_analysis_jobs VALUES('old-success','completed','{"private":"KEEP-OLD-RESULT"}');
            INSERT INTO paper_analysis_jobs VALUES('old-failure','failed',NULL);
            INSERT INTO analysis_call_reservations VALUES('old-charge','old-failure','failed','2026-12-14');
            INSERT INTO analysis_managed_tasks VALUES('pending-control',2,'queued');
            INSERT INTO library VALUES(2,'paper-fixture','KEEP-PRIVATE-NOTE');""")
        db.commit()
    return SimpleNamespace(database_path=path, admin_username="legacy-admin")


def dump(base):
    with closing(sqlite3.connect(base.database_path)) as db:
        return "\n".join(db.iterdump())


def profiles(base):
    with closing(sqlite3.connect(base.database_path)) as db:
        db.row_factory = sqlite3.Row
        return {row["user_id"]: {**dict(row), "data": json.loads(row["data"])}
                for row in db.execute("SELECT * FROM analysis_user_config ORDER BY user_id")}


def put_profile(base, user_id, data, key=None, revision=7):
    with closing(sqlite3.connect(base.database_path)) as db:
        db.execute("INSERT INTO analysis_user_config VALUES(?,?,?,?,?)",
                   (user_id, revision, json.dumps(data), key, "2026-12-01T00:00:00+00:00"))
        db.commit()


def unrelated(base):
    with closing(sqlite3.connect(base.database_path)) as db:
        return {table: db.execute("SELECT * FROM " + table).fetchall() for table in (
            "users", "paper_analysis_jobs", "analysis_call_reservations", "analysis_managed_tasks", "library")}


def assert_safe(value):
    text = json.dumps(value)
    assert not any(secret in text for secret in (KEY, PERSONAL_KEY, MODEL, URL, PROXY))


def test_empty_legacy_is_a_real_noop_even_with_process_values(catalog, monkeypatch, tmp_path):
    monkeypatch.setenv("ANALYSIS_API_KEY", KEY)
    before = dump(catalog)
    backup = tmp_path / "not-needed.sqlite3"
    for apply in (False, True):
        result = migrate(catalog, {}, apply=apply, backup_path=backup)
        assert not result["legacy_detected"] and not result["applied"]
        assert result["profiles_created"] == result["profiles_updated"] == 0
    assert dump(catalog) == before and not backup.exists()
    assert profiles(catalog) == {}


def test_preview_has_no_database_or_backup_writes_and_only_reports_counts(catalog, tmp_path):
    before = dump(catalog)
    backup = tmp_path / "preview-does-not-create.sqlite3"
    report = migrate(catalog, LEGACY, backup_path=backup)
    assert report["mode"] == "preview" and report["legacy_detected"] and not report["applied"]
    assert report["users_considered"] == report["profiles_created"] == 4
    assert report["profiles_updated"] == report["profiles_unchanged"] == 0
    assert dump(catalog) == before and not backup.exists()
    assert_safe(report)


def test_apply_inherits_credentials_and_proxy_only_for_original_maintainer(catalog):
    before = unrelated(catalog)
    report = migrate(catalog, LEGACY, apply=True)
    assert report["applied"] and report["profiles_created"] == 4
    values = profiles(catalog)
    assert values[1]["api_key"] == KEY
    assert values[1]["data"]["api_base_url"] == URL and values[1]["data"]["model"] == MODEL
    assert values[1]["data"]["proxy_url"] == PROXY
    for owner in (2, 3, 4):
        assert values[owner]["api_key"] == ""
        assert values[owner]["data"]["api_base_url"] == values[owner]["data"]["model"] == ""
        assert values[owner]["data"]["proxy_url"] == ""
    for value in values.values():
        assert value["revision"] == 1 and value["data"]["enabled"] is False
        assert value["data"]["daily_requests"] == 30 and value["data"]["thinking"] is True
        assert value["data"]["output_token_parameter"] == "max_tokens"
    assert unrelated(catalog) == before
    assert_safe(report)


def test_existing_personal_overrides_and_explicit_key_clears_win_over_legacy(catalog):
    put_profile(catalog, 1, {"api_base_url": "https://personal.fixture.invalid/v1", "model": "own-model",
                           "daily_requests": 50, "enabled": True, "stream": False,
                           "thinking": False, "max_output_tokens": 25000,
                           "output_token_parameter": "max_completion_tokens", "future": {"preserve": "value"}},
                PERSONAL_KEY)
    put_profile(catalog, 2, {"daily_requests": 4, "enabled": False, "proxy_url": "http://own-proxy.fixture.invalid:8080"}, "")
    put_profile(catalog, 4, {"daily_requests": 50, "enabled": True}, "")
    before = unrelated(catalog)
    report = migrate(catalog, LEGACY, apply=True)
    values = profiles(catalog)
    assert values[1]["api_key"] == PERSONAL_KEY
    assert values[1]["data"]["model"] == "own-model" and values[1]["data"]["daily_requests"] == 50
    assert values[1]["data"]["enabled"] and not values[1]["data"]["stream"] and not values[1]["data"]["thinking"]
    assert values[1]["data"]["max_output_tokens"] == 25000
    assert values[1]["data"]["future"] == {"preserve": "value"}
    assert values[1]["data"]["output_token_parameter"] == "max_completion_tokens"
    assert values[2]["api_key"] == values[4]["api_key"] == ""
    assert values[2]["data"]["proxy_url"] == "http://own-proxy.fixture.invalid:8080"
    assert values[4]["data"]["daily_requests"] == 50 and values[4]["data"]["enabled"]
    assert values[1]["revision"] == values[2]["revision"] == values[4]["revision"] == 8
    assert unrelated(catalog) == before
    assert_safe(report)


def test_repeated_migration_changes_neither_revision_timestamp_nor_frozen_defaults(catalog):
    migrate(catalog, LEGACY, apply=True)
    before = dump(catalog)
    changed_legacy = {**LEGACY, "ANALYSIS_API_KEY": "changed-process-key", "ANALYSIS_MODEL": "changed-process-model",
                      "ANALYSIS_DAILY_REQUESTS": "999", "ANALYSIS_PROXY_URL": "http://changed.fixture.invalid:99"}
    report = migrate(catalog, changed_legacy, apply=True)
    assert not report["applied"] and report["profiles_unchanged"] == 4
    assert report["profiles_created"] == report["profiles_updated"] == 0
    assert dump(catalog) == before


def test_already_materialized_profile_remains_byte_identical_on_repeat(catalog):
    migrate(catalog, LEGACY, apply=True)
    with closing(sqlite3.connect(catalog.database_path)) as db:
        db.execute("UPDATE analysis_user_config SET revision=37,updated_at='unchanged-timestamp'")
        db.commit()
    before = dump(catalog)
    report = migrate(catalog, LEGACY, apply=True)
    assert report["profiles_unchanged"] == 4 and dump(catalog) == before


def test_legacy_global_switch_and_obsolete_input_cap_do_not_enable_personal_work(catalog):
    legacy = {"ANALYSIS_ENABLED": "true", "ANALYSIS_MAX_CHARS": "obsolete-unused-value",
              "ANALYSIS_AUTO_REVIEW": "true", "ANALYSIS_WORKFLOW": "legacy_review"}
    migrate(catalog, legacy, apply=True)
    for row in profiles(catalog).values():
        value = row["data"]
        assert value["enabled"] is False and value["daily_requests"] == 20
        assert value["timeout_seconds"] == 900 and value["stream"] is True
        assert value["thinking"] is None and value["json_mode"] == "json_object"
        assert value["max_output_tokens"] is None and value["output_token_parameter"] == "max_completion_tokens"
        assert "max_chars" not in value and "workflow" not in value and "auto_review" not in value


@pytest.mark.parametrize("name,raw,field,expected", [
    ("ANALYSIS_DAILY_REQUESTS", "0", "daily_requests", 1),
    ("ANALYSIS_DAILY_REQUESTS", "3000", "daily_requests", 1000),
    ("ANALYSIS_TIMEOUT_SECONDS", "0", "timeout_seconds", 5),
    ("ANALYSIS_TIMEOUT_SECONDS", "5000", "timeout_seconds", 3600),
    ("ANALYSIS_MAX_OUTPUT_TOKENS", "0", "max_output_tokens", None),
    ("ANALYSIS_MAX_OUTPUT_TOKENS", "20000", "max_output_tokens", 8000),
    ("ANALYSIS_STREAM", "false", "stream", False),
    ("ANALYSIS_THINKING", "false", "thinking", False),
    ("ANALYSIS_OUTPUT_TOKEN_PARAMETER", "formerly-used-fallback", "output_token_parameter", "max_completion_tokens"),
])
def test_old_effective_bounds_and_options_are_frozen(catalog, name, raw, field, expected):
    migrate(catalog, {name: raw}, apply=True)
    assert all(row["data"][field] == expected for row in profiles(catalog).values())


@pytest.mark.parametrize("changes", [
    {"ANALYSIS_DAILY_REQUESTS": KEY}, {"ANALYSIS_TIMEOUT_SECONDS": KEY},
    {"ANALYSIS_MAX_OUTPUT_TOKENS": "-1"}, {"ANALYSIS_THINKING": KEY},
    {"ANALYSIS_JSON_MODE": KEY}, {"ANALYSIS_API_KEY": {"secret": KEY}},
])
def test_invalid_legacy_values_roll_back_and_never_escape_in_errors(catalog, changes):
    before = dump(catalog)
    with pytest.raises(MigrationError) as caught:
        migrate(catalog, {**LEGACY, **changes}, apply=True)
    assert caught.value.code == "invalid_legacy_environment"
    assert KEY not in str(caught.value) and URL not in str(caught.value)
    assert dump(catalog) == before


def test_malformed_personal_record_prevents_all_profile_changes(catalog):
    with closing(sqlite3.connect(catalog.database_path)) as db:
        db.execute("INSERT INTO analysis_user_config VALUES(4,3,?,NULL,'old')", ('{"secret":"' + KEY,))
        db.commit()
    before = dump(catalog)
    with pytest.raises(MigrationError) as caught:
        migrate(catalog, LEGACY, apply=True)
    assert caught.value.code == "invalid_personal_config" and KEY not in str(caught.value)
    assert dump(catalog) == before


def test_write_failure_rolls_back_earlier_users_and_keeps_optional_recovery(catalog, tmp_path):
    with closing(sqlite3.connect(catalog.database_path)) as db:
        db.execute("""CREATE TRIGGER reject_third_profile BEFORE INSERT ON analysis_user_config
            WHEN NEW.user_id=3 BEGIN SELECT RAISE(ABORT,'PRIVATE-SQLITE-DETAIL'); END""")
        db.commit()
    before = dump(catalog)
    recovery = tmp_path / "failed-write-recovery.sqlite3"
    with pytest.raises(MigrationError) as caught:
        migrate(catalog, LEGACY, apply=True, backup_path=recovery)
    assert caught.value.code == "migration_failed" and "PRIVATE-SQLITE-DETAIL" not in str(caught.value)
    assert dump(catalog) == before
    with closing(sqlite3.connect(recovery)) as saved:
        assert saved.execute("SELECT COUNT(*) FROM analysis_user_config").fetchone()[0] == 0


def test_optional_backup_contains_pre_write_profiles_and_all_old_records(catalog, tmp_path):
    put_profile(catalog, 1, {"daily_requests": 50}, None, revision=12)
    before = dump(catalog)
    backup = tmp_path / "recovery # before migration.sqlite3"
    report = migrate(catalog, LEGACY, apply=True, backup_path=backup)
    assert report["applied"] and report["backup_created"]
    with closing(sqlite3.connect(backup)) as saved:
        assert "\n".join(saved.iterdump()) == before
        assert saved.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert profiles(catalog)[1]["revision"] == 13
    assert_safe(report)


def test_recovery_includes_committed_wal_records_before_profile_changes(catalog, tmp_path):
    backup = tmp_path / "wal-recovery.sqlite3"
    with closing(sqlite3.connect(catalog.database_path)) as live:
        assert live.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
        live.execute("INSERT INTO library VALUES(4,'wal-paper','COMMITTED-WAL-NOTE')")
        live.commit()
        before = dump(catalog)
        report = migrate(catalog, LEGACY, apply=True, backup_path=backup)
        assert report["backup_created"] and report["applied"]
        with closing(sqlite3.connect(backup)) as saved:
            assert "\n".join(saved.iterdump()) == before
            assert saved.execute("SELECT note FROM library WHERE paper_id='wal-paper'").fetchone()[0] == "COMMITTED-WAL-NOTE"
        assert live.execute("SELECT COUNT(*) FROM analysis_user_config").fetchone()[0] == 4


@pytest.mark.parametrize("same_as_source", [False, True])
def test_backup_never_overwrites_an_existing_file_or_the_database(catalog, tmp_path, same_as_source):
    backup = catalog.database_path if same_as_source else tmp_path / "existing-recovery.sqlite3"
    if not same_as_source:
        backup.write_bytes(b"keep-existing-recovery")
    before_file, before_db = backup.read_bytes(), dump(catalog)
    with pytest.raises(MigrationError):
        migrate(catalog, LEGACY, apply=True, backup_path=backup)
    assert backup.read_bytes() == before_file and dump(catalog) == before_db


def test_missing_or_uninitialized_database_is_never_created_or_initialized(tmp_path):
    missing = tmp_path / "must-not-be-created.sqlite3"
    base = SimpleNamespace(database_path=missing, admin_username="legacy-admin")
    with pytest.raises(MigrationError) as caught:
        migrate(base, LEGACY, apply=True)
    assert caught.value.code == "database_unavailable" and not missing.exists()
    with closing(sqlite3.connect(missing)):
        pass
    with pytest.raises(MigrationError) as caught:
        migrate(base, LEGACY, apply=True)
    assert caught.value.code == "database_not_initialized"
    with closing(sqlite3.connect(missing)) as db:
        assert db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall() == []


def test_dotenv_file_read_preserves_process_precedence_without_mutating_environment(tmp_path):
    path = tmp_path / "legacy.env"
    path.write_text(f'ANALYSIS_API_KEY="{KEY}"\nANALYSIS_MODEL=file-model\nANALYSIS_DAILY_REQUESTS=30\nADMIN_PASSWORD=do-not-read\n', encoding="utf-8")
    before = dict(os.environ)
    found = read_legacy_environment(path, environ={"ANALYSIS_API_KEY": PERSONAL_KEY,
                                                 "ANALYSIS_MODEL": MODEL, "ADMIN_PASSWORD": "do-not-copy"})
    assert found == {"ANALYSIS_API_KEY": PERSONAL_KEY, "ANALYSIS_MODEL": MODEL, "ANALYSIS_DAILY_REQUESTS": "30"}
    assert dict(os.environ) == before and KEY in path.read_text(encoding="utf-8")


def test_cli_is_preview_by_default_and_uses_only_safe_json_output(catalog, tmp_path, monkeypatch, capsys):
    for name in LEGACY_NAMES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ADMIN_USERNAME", catalog.admin_username)
    monkeypatch.setenv("ADMIN_PASSWORD", "fixture-only-cli-password")
    source = tmp_path / "legacy-private.env"
    source.write_text("\n".join(f"{name}={value}" for name, value in LEGACY.items()), encoding="utf-8")
    before = dump(catalog)
    arguments = ["--database", str(catalog.database_path), "--env-file", str(source)]
    assert main(arguments) == 0
    output = capsys.readouterr()
    report = json.loads(output.out)
    assert report["mode"] == "preview" and not report["applied"]
    assert_safe(report)
    assert not output.err and dump(catalog) == before
    assert main([*arguments, "--apply"]) == 0
    output = capsys.readouterr()
    assert json.loads(output.out)["applied"]
    assert_safe(output.out)
    assert not output.err


def test_cli_error_has_no_raw_value_url_or_database_error(catalog, monkeypatch, capsys):
    for name in LEGACY_NAMES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ADMIN_USERNAME", catalog.admin_username)
    monkeypatch.setenv("ADMIN_PASSWORD", "fixture-only-cli-password")
    monkeypatch.setenv("ANALYSIS_DAILY_REQUESTS", KEY)
    before = dump(catalog)
    assert main(["--database", str(catalog.database_path), "--apply"]) == 2
    output = capsys.readouterr()
    assert output.out == "" and json.loads(output.err) == {"error": "invalid_legacy_environment"}
    assert KEY not in output.err and URL not in output.err and dump(catalog) == before


@pytest.mark.parametrize("proxy", [
    "http://proxy-user:proxy-secret@proxy.fixture.invalid:8080",
    "http://proxy-user@proxy.fixture.invalid:8080",
    "https://proxy.fixture.invalid:8080?token=proxy-secret",
    "https://proxy.fixture.invalid:8080#proxy-secret",
    "http://proxy.fixture.invalid:8080/private-token",
    "socks5://proxy.fixture.invalid:1080",
    "http://proxy.fixture.invalid:0",
    "http://proxy.fixture.invalid:65536",
    "http://proxy.fixture.invalid:invalid",
    "http://[invalid-ipv6",
    "http://proxy.fixture.invalid:8080\n",
])
def test_unsafe_legacy_proxy_rejects_preview_and_apply_without_leaking_or_writing(catalog, tmp_path, proxy):
    before = dump(catalog)
    backup = tmp_path / "not-created-for-invalid-proxy.sqlite3"
    for apply in (False, True):
        with pytest.raises(MigrationError) as caught:
            migrate(catalog, {**LEGACY, "ANALYSIS_PROXY_URL": proxy}, apply=apply, backup_path=backup)
        assert caught.value.code == "invalid_legacy_environment"
        assert proxy not in str(caught.value) and "proxy-secret" not in str(caught.value)
        assert_safe(str(caught.value))
        assert dump(catalog) == before and not backup.exists()


@pytest.mark.parametrize("proxy", [
    "https://private-user:private-key@proxy.fixture.invalid",
    "https://proxy.fixture.invalid?access_token=private-key",
    "https://proxy.fixture.invalid#private-key",
    "https://proxy.fixture.invalid/private-key",
    "http://proxy.fixture.invalid:0",
    None,
])
def test_unsafe_existing_personal_proxy_blocks_entire_migration_without_exposing_secret(catalog, proxy):
    put_profile(catalog, 4, {"enabled": True, "daily_requests": 50, "proxy_url": proxy}, PERSONAL_KEY)
    before = dump(catalog)
    for apply in (False, True):
        with pytest.raises(MigrationError) as caught:
            migrate(catalog, LEGACY, apply=apply)
        assert caught.value.code == "invalid_personal_config"
        assert "private-key" not in str(caught.value) and "proxy.fixture.invalid" not in str(caught.value)
        assert dump(catalog) == before


@pytest.mark.parametrize("proxy", [
    "http://127.0.0.1:17890", "http://[::1]:17890/", "https://proxy.fixture.invalid/", "",
])
def test_safe_legacy_proxy_is_frozen_only_for_original_admin(catalog, proxy):
    migrate(catalog, {**LEGACY, "ANALYSIS_PROXY_URL": proxy}, apply=True)
    values = profiles(catalog)
    assert values[1]["data"]["proxy_url"] == proxy
    assert all(values[owner]["data"]["proxy_url"] == "" for owner in (2, 3, 4))


def test_cli_unsafe_proxy_returns_only_fixed_error(catalog, monkeypatch, capsys):
    for name in LEGACY_NAMES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ADMIN_USERNAME", catalog.admin_username)
    monkeypatch.setenv("ADMIN_PASSWORD", "fixture-only-cli-password")
    monkeypatch.setenv("ANALYSIS_PROXY_URL", "http://proxy-user:private-key@proxy.fixture.invalid:0?token=private-key")
    before = dump(catalog)
    assert main(["--database", str(catalog.database_path), "--apply"]) == 2
    output = capsys.readouterr()
    assert output.out == "" and json.loads(output.err) == {"error": "invalid_legacy_environment"}
    assert "private-key" not in output.err and "proxy.fixture.invalid" not in output.err
    assert dump(catalog) == before
