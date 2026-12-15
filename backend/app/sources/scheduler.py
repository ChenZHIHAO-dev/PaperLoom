"""持久化的单进程采集调度；短租约防止重复触发，分页断点仍归采集模块。

容器运行期间由生命周期线程轮询。重启后读取原配置及到期时间，不依赖浏览器
保持打开；每轮受原预算限制，未完成范围续跑，完成后再等待配置的增量间隔。
"""

import json
import threading
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..db import connect
from .adapters import SOURCES
from .config import IngestionConfig
from .platforms import PLATFORM_SOURCES, source_availability


def utcnow():
    return datetime.now(timezone.utc)


def stamp():
    return utcnow().isoformat()


def default_config():
    """默认覆盖登记且已配置的来源，不把缺少密钥的平台伪装成已接入。"""
    from ..topics.catalog import TOPICS
    available = [source_id for source_id in SOURCES
                 if source_id not in PLATFORM_SOURCES or source_availability(source_id)["enabled"]]
    return IngestionConfig(sources=available, research_topics=[topic["id"] for topic in TOPICS])


class ScheduleConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool = False
    interval_minutes: int = Field(default=360, ge=15, le=10080, strict=True)
    config: IngestionConfig

    @model_validator(mode="after")
    def rolling_scope(self):
        if self.config.mode != "incremental" or self.config.date_from or self.config.date_to:
            raise ValueError("Schedules require incremental mode with an open rolling date range.")
        if self.enabled and not self.config.research_topics:
            raise ValueError("Select at least one research direction for scheduled collection.")
        return self


class ScheduleToggle(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool = Field(strict=True)


def toggle_schedule(path, enabled):
    """只修改已保存计划的开关；关闭不受草稿、失效密钥或活动租约阻挡。"""
    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM source_schedule WHERE id=1").fetchone()
        if enabled:
            config = IngestionConfig.model_validate_json(row["config"], context={"stored_schedule": True})
            if not config.research_topics or config.mode != "incremental" or config.date_from or config.date_to:
                raise HTTPException(422, detail={"code": "invalid_schedule_scope", "message": "Save a rolling scope with research directions before enabling the schedule."})
            for source_id in config.sources:
                if source_id in PLATFORM_SOURCES and not source_availability(source_id)["enabled"]:
                    raise HTTPException(422, detail={"code": "source_not_configured", "message": source_availability(source_id)["warning"]})
        next_run = (row["next_run_at"] or stamp()) if enabled else None
        if bool(row["enabled"]) != enabled:
            db.execute("UPDATE source_schedule SET enabled=?,next_run_at=?,updated_at=? WHERE id=1",
                       (int(enabled), next_run, stamp()))
    return get_schedule(path)


def initialize(path):
    with connect(path) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS source_schedule (
            id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER NOT NULL,
            interval_minutes INTEGER NOT NULL, config TEXT NOT NULL,
            next_run_at TEXT, last_run_at TEXT, last_job_id TEXT, last_error TEXT,
            lease_token TEXT, lease_until TEXT, updated_at TEXT NOT NULL
        )""")
        db.execute("""INSERT OR IGNORE INTO source_schedule
            (id,enabled,interval_minutes,config,updated_at) VALUES(1,0,360,?,?)""",
            (default_config().model_dump_json(), stamp()))
        # 仅迁移下一轮的设置；已冻结的任务配置、断点和具体查询计划保持原样。
        row = db.execute("SELECT config FROM source_schedule WHERE id=1").fetchone()
        canonical = IngestionConfig.model_validate_json(row["config"], context={"stored_schedule": True}).model_dump_json()
        if canonical != row["config"]:
            db.execute("UPDATE source_schedule SET config=? WHERE id=1", (canonical,))


def get_schedule(path):
    with connect(path) as db:
        row = db.execute("SELECT * FROM source_schedule WHERE id=1").fetchone()
    result = dict(row)
    result["enabled"] = bool(result["enabled"])
    result["config"] = IngestionConfig.model_validate_json(result["config"], context={"stored_schedule": True}).model_dump(mode="json")
    result["running"] = bool(row["lease_until"] and row["lease_until"] > stamp())
    # 租约令牌属于调度协调状态，不进入公开接口。
    return {key: value for key, value in result.items()
            if key not in {"id", "lease_token", "lease_until"}}


def save_schedule(path, value):
    for source_id in value.config.sources:
        if source_id in PLATFORM_SOURCES and not source_availability(source_id)["enabled"]:
            raise HTTPException(422, detail={"code": "source_not_configured",
                "message": source_availability(source_id)["warning"]})
    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM source_schedule WHERE id=1").fetchone()
        changed = row["config"] != value.config.model_dump_json()
        # 配置修改对下一轮生效；不改变已经冻结并运行中的任务。
        next_run = stamp() if value.enabled and (not row["enabled"] or changed) else row["next_run_at"]
        if value.enabled and row["enabled"] and not changed and row["interval_minutes"] != value.interval_minutes:
            next_run = (utcnow() + timedelta(minutes=value.interval_minutes)).isoformat()
        if value.enabled and not next_run:
            next_run = stamp()
        db.execute("""UPDATE source_schedule SET enabled=?,interval_minutes=?,config=?,
            next_run_at=?,updated_at=?,last_error=NULL WHERE id=1""",
            (int(value.enabled), value.interval_minutes, value.config.model_dump_json(),
             next_run if value.enabled else None, stamp()))
    return get_schedule(path)


def _claim(path, force=False):
    current = utcnow()
    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM source_schedule WHERE id=1").fetchone()
        if not row["enabled"] and not force:
            return None
        if row["lease_until"] and row["lease_until"] > current.isoformat():
            return None
        if not force and row["next_run_at"] and row["next_run_at"] > current.isoformat():
            return None
        token = uuid.uuid4().hex
        db.execute("UPDATE source_schedule SET lease_token=?,lease_until=?,last_run_at=?,last_error=NULL WHERE id=1",
            (token, (current + timedelta(minutes=2)).isoformat(), current.isoformat()))
    return token, IngestionConfig.model_validate_json(row["config"], context={"stored_schedule": True})


def _release(path, token, error=None, continuation=False, limited=False):
    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM source_schedule WHERE id=1").fetchone()
        delay = row["interval_minutes"] if limited else 5 if error else 1 if continuation else row["interval_minutes"]
        next_run = (utcnow() + timedelta(minutes=delay)).isoformat() if row["enabled"] else None
        db.execute("""UPDATE source_schedule SET lease_token=NULL,lease_until=NULL,
            next_run_at=?,last_error=? WHERE id=1 AND lease_token=?""", (next_run, error, token))


def _finish_cycle(app, token, job_id):
    """只结算采集计划，发表核验由其独立开关和到期队列派发。"""
    path = app.state.settings.database_path
    from .ingestion import get_job
    try:
        job = get_job(path, job_id)
        errors = job.get("errors") or []
        _release(path, token, " ".join(errors)[:500] or None, job["resumable"], job["status"] == "limited")
    except Exception:
        _release(path, token, "Collection cycle could not finish; saved collection data is retained.")


def dispatch(app, force=False):
    """领取到期配置并复用／续跑其任务，不与管理员手动采集争抢活动任务。"""
    from .service import begin_refresh
    from .ingestion import get_job, resume
    path = app.state.settings.database_path
    claimed = _claim(path, force)
    if not claimed:
        return None
    token, config = claimed
    try:
        result = begin_refresh(app, config=config)
        job = get_job(path, result["job_id"])
        if job["resumable"]:
            result = resume(app, job["id"])
        with connect(path) as db:
            db.execute("UPDATE source_schedule SET last_job_id=? WHERE id=1 AND lease_token=?",
                       (result["job_id"], token))
        scheduler = getattr(app.state, "source_scheduler", None)
        if scheduler is not None:
            scheduler.owned_token = token
        app.state.source_executor.submit(_finish_cycle, app, token, result["job_id"])
        return result
    except HTTPException as error:
        detail = error.detail if isinstance(error.detail, dict) else {}
        _release(path, token, detail.get("message", "Scheduled collection is temporarily unavailable."))
        if force:
            raise
    except Exception:
        _release(path, token, "Scheduled collection could not start; retry after five minutes.")
        if force:
            raise HTTPException(503, detail={"code": "schedule_unavailable", "message": "Scheduled collection could not start."})
    return None


class Scheduler:
    """轮询线程只派发任务和续租；网络工作归单独执行器，关闭可立即唤醒。"""
    def __init__(self, app):
        self.app = app
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self.run, name="paperloom-scheduler", daemon=True)
        self.owned_token = None
        self.next_publication_check = utcnow()

    def tick(self):
        path = self.app.state.settings.database_path
        if self.owned_token:
            with connect(path) as db:
                row = db.execute("SELECT lease_token FROM source_schedule WHERE id=1").fetchone()
                if row[0] == self.owned_token:
                    db.execute("UPDATE source_schedule SET lease_until=? WHERE id=1 AND lease_token=?",
                        ((utcnow() + timedelta(minutes=2)).isoformat(), self.owned_token))
                    return
            self.owned_token = None
        result = dispatch(self.app)
        if result:
            with connect(path) as db:
                self.owned_token = db.execute("SELECT lease_token FROM source_schedule WHERE id=1").fetchone()[0]
        else:
            self.backfill_publications()

    def backfill_publications(self):
        """按独立开关清理到期核验队列，采集计划关闭不阻止核验。"""
        from ..papers.enrichment import enrich_catalog, get_enrichment_status
        from ..papers.publication_schedule import get_schedule as publication_schedule
        path = self.app.state.settings.database_path
        if utcnow() < self.next_publication_check or not publication_schedule(path)["enabled"]:
            return
        self.next_publication_check = utcnow() + timedelta(minutes=1)
        future = getattr(self.app.state, "publication_future", None)
        if future is not None and not future.done():
            return
        with connect(path) as db:
            if db.execute("SELECT 1 FROM source_jobs WHERE status IN ('queued','running') LIMIT 1").fetchone():
                return
        state = get_enrichment_status(path)
        if not state.get("running") and state.get("eligible_ready", state.get("eligible", 0)):
            def run_if_still_enabled():
                # 排队后关闭不能让尚未开始的自动任务继续执行；运行中的批次完成。
                if publication_schedule(path)['enabled']:
                    return enrich_catalog(path, limit=25)
            self.app.state.publication_future = self.app.state.source_executor.submit(run_if_still_enabled)

    def run(self):
        while not self.stop_event.is_set():
            try:
                self.tick()
            except Exception:
                # 保存可见故障而不让一次数据库争用终止长期调度。
                try:
                    with connect(self.app.state.settings.database_path) as db:
                        db.execute("UPDATE source_schedule SET last_error=? WHERE id=1",
                                   ("Scheduler polling failed; it will retry.",))
                except Exception:
                    pass
            self.stop_event.wait(20)

    def start(self):
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        self.thread.join(timeout=5)
