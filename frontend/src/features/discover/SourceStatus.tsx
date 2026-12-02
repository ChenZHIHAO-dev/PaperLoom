import { useCallback, useEffect, useId, useRef, useState } from "react";
import { Database, RefreshCw, ChevronDown } from "lucide-react";
import { useAuth } from "../auth/AuthProvider";
import { usePreferences } from "../settings/preferences";
import { ApiError } from "../../shared/api";
import type { SourceStatus as Status } from "../../shared/types";
import { loadSourceStatus, refreshSources } from "./api";
const activeStates = ["queued", "running"];
export function SourceStatus({ onUpdated }: { onUpdated: () => void }) {
  const { locale, tr } = usePreferences();
  const { user } = useAuth();
  const [data, setData] = useState<Status | null>(null);
  const [unavailable, setUnavailable] = useState(false);
  const [polling, setPolling] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const previousActive = useRef(false);
  const [expanded, setExpanded] = useState(false);
  const detailId = useId();
  const read = useCallback(async () => {
    try {
      const next = await loadSourceStatus();
      setData(next);
      setUnavailable(false);
      const active = !!next.job && activeStates.includes(next.job.status);
      if (previousActive.current && !active) onUpdated();
      previousActive.current = active;
      setPolling(active);
    } catch {
      setUnavailable(true);
    }
  }, [onUpdated]);
  useEffect(() => {
    void read();
  }, [read, user?.id, user?.role]);
  useEffect(() => {
    if (!polling) return;
    const timer = setInterval(() => void read(), 2500);
    return () => clearInterval(timer);
  }, [polling, read]);
  async function update() {
    setPending(true);
    setError("");
    try {
      await refreshSources();
      previousActive.current = true;
      setPolling(true);
      await read();
    } catch (e) {
      setError(
        e instanceof ApiError && e.status === 429
          ? tr(
              "更新请求较频繁，请稍后再试。",
              "Refresh is on cooldown. Please try again later.",
            )
          : tr(
              "更新未启动，请检查来源状态后重试。",
              "Refresh could not start. Check the source status and retry.",
            ),
      );
    } finally {
      setPending(false);
    }
  }
  function stamp(value: string | null) {
    if (!value) return tr("尚未同步", "Not synced");
    const date = new Date(value);
    return Number.isNaN(date.valueOf())
      ? value
      : date.toLocaleString(locale === "zh" ? "zh-CN" : "en-GB", {
          month: "short",
          day: "numeric",
          hour: "2-digit",
          minute: "2-digit",
        });
  }
  if (unavailable && !data)
    return (
      <div className="source-status unavailable">
        <Database size={15} />
        <span>{tr("来源状态暂不可用", "Source status unavailable")}</span>
        <button className="text-button" onClick={() => void read()}>
          {tr("重试", "Retry")}
        </button>
      </div>
    );
  if (!data)
    return (
      <div className="source-status">
        <Database size={15} />
        <span>{tr("读取来源状态…", "Loading source status…")}</span>
      </div>
    );
  const successes = data.sources
    .map((source) => source.last_sync)
    .filter((value): value is string => !!value)
    .map((value) => new Date(value).valueOf())
    .filter(Number.isFinite);
  const latest = successes.length
    ? stamp(new Date(Math.max(...successes)).toISOString())
    : tr("尚未同步", "Not synced");
  return (
    <section
      className="source-status-panel"
      aria-label={tr("数据来源与更新", "Sources and updates")}
    >
      <div className="source-status">
        <Database size={15} />
        <strong>
          {tr(
            `已入库 ${data.total_records} 篇`,
            `${data.total_records} papers`,
          )}
        </strong>
        <span className="source-latest">{latest}</span>
      </div>
      <div className="source-status-actions">
        <button
          className="source-disclosure"
          aria-expanded={expanded}
          aria-controls={detailId}
          onClick={() => setExpanded(!expanded)}
        >
          {tr("来源与更新", "Sources")}
          <ChevronDown size={14} />
        </button>
        {user?.role === "admin" && (
          <button
            className="source-refresh"
            disabled={pending || polling || !data.refresh_available}
            onClick={() => void update()}
            title={
              !data.refresh_available && !polling
                ? tr("更新正在冷却，请稍后再试。", "Refresh is on cooldown.")
                : undefined
            }
          >
            <RefreshCw size={14} className={polling ? "spin" : ""} />
            <span>
              {pending || polling
                ? tr("更新中…", "Updating…")
                : tr("更新来源", "Refresh")}
            </span>
          </button>
        )}
      </div>
      {expanded && (
        <div id={detailId} className="source-expanded">
          <p>
            {tr(
              `来源接入 ${data.live_records} 篇，初始样例 ${data.seed_records} 篇。`,
              `${data.live_records} imported papers and ${data.seed_records} initial sample records.`,
            )}
          </p>
          {data.sources.map((source) => (
            <a
              className="source-row"
              key={source.id}
              href={source.url}
              target="_blank"
              rel="noreferrer"
            >
              <strong>{source.name}</strong>
              <span>
                {source.status === "running"
                  ? tr("同步中", "Syncing")
                  : source.status === "error"
                    ? tr("最近更新失败", "Last update failed")
                    : stamp(source.last_sync)}
              </span>
              <span>
                {source.records} {tr("条", "records")}
              </span>
              {(source.channel || source.warning) && (
                <span className="source-channel">
                  {source.channel}
                  {source.warning ? ` · ${source.warning}` : ""}
                </span>
              )}
            </a>
          ))}
        </div>
      )}
      {error && (
        <p className="source-message" role="alert">
          {error}
        </p>
      )}
      {data.job &&
        !activeStates.includes(data.job.status) &&
        data.job.errors.length > 0 &&
        user?.role === "admin" && (
          <p className="source-message">
            {tr(
              "部分来源未能更新，已保留已有文献。",
              "Some sources could not be updated. Existing papers were preserved.",
            )}
          </p>
        )}
    </section>
  );
}
