import { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, Clock3, RefreshCw } from "lucide-react";
import type { ConferenceList, DeadlineSync } from "../../shared/types";
import { ApiError } from "../../shared/api";
import { Dialog } from "../../shared/Dialog";
import { useAuth } from "../auth/AuthProvider";
import { usePreferences } from "../settings/preferences";
import { refreshDeadlineSources } from "./api";
import { syncFinished, syncNoticeForStatus } from "./syncState";

const providers = [
  "community",
  "official_icml",
  "official_mlsys",
  "official_iclr",
] as const;
export function DeadlineSyncStatus({
  sync,
  warning,
  busy,
  coverage,
  onReload,
}: {
  sync?: DeadlineSync;
  warning: boolean;
  busy: boolean;
  coverage?: ConferenceList["coverage"];
  onReload: () => void;
}) {
  const { tr, locale } = usePreferences();
  const { user } = useAuth();
  const [open, setOpen] = useState(false),
    [sending, setSending] = useState(false);
  const [notice, setNotice] = useState<
    "queued" | "running" | "cooldown" | "failed" | "forbidden" | null
  >(null);
  const [polling, setPolling] = useState(false);
  const previousAttempt = useRef<string | null | undefined>(undefined);
  const observedRunning = useRef(false);
  const inFlight = useRef(false);
  const close = useCallback(() => setOpen(false), []);
  const format = (raw?: string | null) =>
    raw
      ? new Date(raw).toLocaleString(locale === "zh" ? "zh-CN" : "en-GB", {
          year: "numeric",
          month: "2-digit",
          day: "2-digit",
          hour: "2-digit",
          minute: "2-digit",
        })
      : tr("尚无记录", "No record");
  const abnormal =
    warning ||
    ["degraded", "interrupted", "error"].includes(sync?.status || "");
  const running = sync?.status === "running";
  const checked = sync?.last_success
    ? new Date(sync.last_success).toLocaleDateString(
        locale === "zh" ? "zh-CN" : "en-GB",
        { month: "2-digit", day: "2-digit" },
      )
    : null;
  useEffect(() => {
    if (polling && sync?.status === "running") observedRunning.current = true;
    if (
      polling &&
      syncFinished(
        sync?.status,
        sync?.last_attempt,
        previousAttempt.current,
        observedRunning.current,
      )
    ) {
      setPolling(false);
      setNotice(null);
    }
  }, [sync?.status, sync?.last_attempt, polling]);
  useEffect(() => {
    if (!open || (!polling && !running)) return;
    let count = 0;
    const timer = setInterval(() => {
      onReload();
      if (++count >= 30) {
        clearInterval(timer);
        setPolling(false);
      }
    }, 2000);
    return () => clearInterval(timer);
  }, [open, polling, running, onReload]);
  async function synchronize() {
    if (inFlight.current) return;
    inFlight.current = true;
    setSending(true);
    setNotice(null);
    previousAttempt.current = sync?.last_attempt;
    observedRunning.current = false;
    try {
      await refreshDeadlineSources();
      setNotice(syncNoticeForStatus(202));
      setPolling(true);
      onReload();
    } catch (error) {
      const result = syncNoticeForStatus(
        error instanceof ApiError ? error.status : 0,
      );
      setNotice(result);
      if (result === "running") {
        setPolling(true);
        onReload();
      }
    } finally {
      inFlight.current = false;
      setSending(false);
    }
  }
  const statusName = (value?: string) =>
    ({
      ok: tr("正常", "OK"),
      error: tr("失败", "Failed"),
      running: tr("同步中", "Running"),
      interrupted: tr("已中断", "Interrupted"),
      never: tr("未检查", "Not checked"),
    })[value || "never"] || tr("未检查", "Not checked");
  const message =
    notice &&
    {
      queued: tr("同步已加入队列。", "Synchronization queued."),
      running: tr(
        "已有同步任务正在运行。",
        "A synchronization is already running.",
      ),
      cooldown: tr(
        "同步过于频繁，请至少一分钟后重试。",
        "Please wait at least one minute before retrying.",
      ),
      forbidden: tr(
        "需要管理员权限，请检查登录状态。",
        "Administrator access is required; check the session.",
      ),
      failed: tr(
        "同步请求未成功，请重试。",
        "The synchronization request failed. Please retry.",
      ),
    }[notice];
  return (
    <>
      <button
        className={`deadline-sync-chip ${abnormal ? "is-warning" : ""}`}
        onClick={() => setOpen(true)}
        aria-label={tr("查看来源同步状态", "View source synchronization")}
        title={tr("来源同步状态", "Source synchronization")}
      >
        {abnormal ? (
          <AlertTriangle size={15} aria-hidden="true" />
        ) : running ? (
          <RefreshCw size={15} aria-hidden="true" />
        ) : (
          <Clock3 size={15} aria-hidden="true" />
        )}
        {abnormal
          ? tr("同步异常", "Sync issue")
          : running
            ? tr("同步中", "Syncing")
            : checked
              ? tr(`${checked} 校准`, `${checked} checked`)
              : tr("待校准", "Not checked")}
      </button>
      {open && (
        <Dialog
          onClose={close}
          label={tr("来源同步状态", "Source synchronization")}
          className="deadline-sync-dialog"
        >
          <header className="deadline-sync-heading">
            <h2>{tr("来源同步状态", "Source synchronization")}</h2>
          </header>
          <div className="deadline-sync-body">
            {warning && (
              <p role="alert">
                {tr(
                  "列表读取失败，当前保留上次结果。",
                  "The list could not be reloaded; previous results are retained.",
                )}
              </p>
            )}
            <dl className="deadline-sync-global">
              {[
                [tr("最近尝试", "Last attempt"), sync?.last_attempt],
                [tr("最近成功", "Last success"), sync?.last_success],
                [tr("下次检查", "Next check"), sync?.next_check],
              ].map(([label, date]) => (
                <div key={label}>
                  <dt>{label}</dt>
                  <dd>{format(date)}</dd>
                </div>
              ))}
            </dl>
            <p className="deadline-sync-zone">
              {tr(
                "检查时间按浏览器本地时区显示。",
                "Check times use the browser's local timezone.",
              )}
            </p>
            <div className="deadline-sync-sources">
              {providers.map((id) => {
                const source = sync?.provider_status?.[id];
                return (
                  <section key={id} className="deadline-sync-source">
                    <header>
                      <strong>{id}</strong>
                      <span className="deadline-source-state">
                        {statusName(source?.status)}
                      </span>
                    </header>
                    <dl>
                      <div>
                        <dt>{tr("最近尝试", "Last attempt")}</dt>
                        <dd>{format(source?.last_attempt)}</dd>
                      </div>
                      <div>
                        <dt>{tr("最近成功", "Last success")}</dt>
                        <dd>{format(source?.last_success)}</dd>
                      </div>
                    </dl>
                    {source?.error_class && (
                      <p className="deadline-sync-error">
                        {source.error_class}
                      </p>
                    )}
                    {source?.status === "error" && !source.error_class && (
                      <p className="deadline-sync-error">
                        {tr("错误类型未记录", "Error category not recorded")}
                      </p>
                    )}
                  </section>
                );
              })}
            </div>
            {coverage && (
              <p className="deadline-sync-zone">
                {tr(
                  `当前视角：官网 ${coverage.official} · 社区 ${coverage.community} · 待核验 ${coverage.unknown}`,
                  `Current scope: official ${coverage.official} · community ${coverage.community} · unconfirmed ${coverage.unknown}`,
                )}
              </p>
            )}
            {message && (
              <p
                role={
                  notice === "failed" || notice === "forbidden"
                    ? "alert"
                    : "status"
                }
              >
                {message}
              </p>
            )}
            <div className="deadline-sync-actions">
              <button
                className="button secondary"
                disabled={busy}
                onClick={onReload}
              >
                {tr("重新读取列表", "Reload list")}
              </button>
              {user?.role === "admin" && (
                <button
                  className="button primary"
                  disabled={sending || running || polling}
                  onClick={synchronize}
                >
                  {sending
                    ? tr("正在提交…", "Submitting…")
                    : tr("立即同步来源", "Synchronize sources now")}
                </button>
              )}
            </div>
          </div>
        </Dialog>
      )}
    </>
  );
}
