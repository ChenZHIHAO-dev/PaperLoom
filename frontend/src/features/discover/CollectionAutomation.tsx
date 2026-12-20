import { useCallback, useEffect, useId, useRef, useState } from "react";
import { ApiError } from "../../shared/api";
import { expandTopicIds } from "../../shared/topics";
import type { CollectionSchedule, IngestionConfig, PublicationBackfillStatus, SourceStatus as Status, Topic } from "../../shared/types";
import { usePreferences } from "../settings/preferences";
import { loadCollectionSchedule, loadPublicationBackfillStatus, refreshPublicationMetadata, runCollectionSchedule, saveCollectionSchedule, savePublicationVerificationInterval, toggleCollectionSchedule, togglePublicationVerification } from "./api";
import { candidateLimit, collectionScope } from "./ingestionConfig";
import { PublicationDiagnostics } from "./PublicationDiagnostics";

export function CollectionAutomation({
  draftConfig,
  topics,
  sources,
  onLoadConfig,
  onChangeLimit,
  onChanged,
}: {
  draftConfig: IngestionConfig;
  topics: Topic[];
  sources: Status["sources"];
  onLoadConfig: (value: IngestionConfig) => void;
  onChangeLimit: (value: number | null) => void;
  onChanged: () => void;
}) {
  const { locale, tr } = usePreferences();
  const [schedule, setSchedule] = useState<CollectionSchedule | null>(null);
  const [publications, setPublications] =
    useState<PublicationBackfillStatus | null>(null);
  const [intervalMinutes, setIntervalMinutes] = useState(360);
  const [publicationRetryDays, setPublicationRetryDays] = useState("7");
  const [publicationIntervalError, setPublicationIntervalError] = useState("");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [loadError, setLoadError] = useState(false);
  const [message, setMessage] = useState("");
  const dirty = useRef(false);
  const publicationRetryDirty = useRef(false);
  const pendingAction = useRef(false);
  const live = useRef(true);
  const readSequence = useRef(0);
  const publicationIntervalErrorId = useId();
  const wasBackfilling = useRef(false);
  const changed = useRef(onChanged);
  changed.current = onChanged;
  const publicationSchedule = publications?.schedule;

  const read = useCallback(async () => {
    if (pendingAction.current) return;
    const request = ++readSequence.current;
    const results = await Promise.allSettled([
      loadCollectionSchedule(),
      loadPublicationBackfillStatus(),
    ]);
    if (
      !live.current ||
      pendingAction.current ||
      request !== readSequence.current
    )
      return;
    const [scheduled, publication] = results;
    setLoadError(
      scheduled.status === "rejected" || publication.status === "rejected",
    );
    if (scheduled.status === "fulfilled") {
      setSchedule(scheduled.value);
      if (!dirty.current) {
        setIntervalMinutes(scheduled.value.interval_minutes);
      }
    }
    if (publication.status === "fulfilled") {
      if (wasBackfilling.current && !publication.value.running)
        changed.current();
      wasBackfilling.current = publication.value.running;
      setPublications(publication.value);
      if (publication.value.schedule && !publicationRetryDirty.current)
        setPublicationRetryDays(
          String(publication.value.schedule.retry_interval_days),
        );
    }
  }, []);

  useEffect(() => {
    live.current = true;
    void read();
    const timer = setInterval(() => void read(), 10000);
    return () => {
      live.current = false;
      ++readSequence.current;
      clearInterval(timer);
    };
  }, [read]);

  function stamp(value?: string | null) {
    if (!value) return tr("暂无", "Not yet");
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
  function directionLabel(id: string) {
    const topic = topics.find((item) => item.id === id);
    return topic ? (locale === "zh" ? topic.label_zh : topic.label_en) : id;
  }

  async function perform(
    action:
      | "save"
      | "toggle"
      | "run"
      | "publications"
      | "publication-toggle"
      | "publication-save",
  ) {
    const collectionAction =
      action === "save" || action === "toggle" || action === "run";
    const publicationScheduleAction =
      action === "publication-toggle" || action === "publication-save";
    if (
      pendingAction.current ||
      (collectionAction && !schedule) ||
      (publicationScheduleAction && !publications?.schedule)
    )
      return;
    const retryDays = Number(publicationRetryDays);
    if (
      action === "publication-save" &&
      (!Number.isInteger(retryDays) || retryDays < 1 || retryDays > 365)
    ) {
      setPublicationIntervalError(
        tr(
          "复查间隔需为1至365之间的整数天。",
          "Use a whole-day retry interval from 1 to 365.",
        ),
      );
      return;
    }
    if (action === "save" && !draftConfig.sources.length) {
      setError(
        tr("请至少选择一个论文来源。", "Select at least one paper source."),
      );
      return;
    }
    if (action === "save" && (!Number.isInteger(candidateLimit(draftConfig)) || candidateLimit(draftConfig) < 1 || candidateLimit(draftConfig) > 2000)) {
      setError(tr("候选论文数需为1至2000之间的整数。", "Use a whole-number candidate limit from 1 to 2000."));
      return;
    }
    if (
      action === "save" &&
      draftConfig.max_new_papers != null &&
      (!Number.isInteger(draftConfig.max_new_papers) ||
        draftConfig.max_new_papers < 1 ||
        draftConfig.max_new_papers > 10000)
    ) {
      setError(
        tr(
          "新增上限需为1至10000之间的整数，或留空不限制。",
          "Use a whole-number new-paper limit from 1 to 10000, or leave it blank for no limit.",
        ),
      );
      return;
    }
    if (action === "save" && !draftConfig.research_topics?.length) {
      setError(
        tr(
          "请先在“采集范围”中选择至少一个方向。",
          "Select at least one direction in the Scope panel.",
        ),
      );
      return;
    }
    if (
      action === "save" &&
      (!Number.isInteger(intervalMinutes) ||
        intervalMinutes < 15 ||
        intervalMinutes > 10080)
    ) {
      setError(
        tr(
          "采集间隔需为15至10080之间的整数分钟。",
          "Use a whole-minute interval from 15 to 10080.",
        ),
      );
      return;
    }
    pendingAction.current = true;
    setBusy(action);
    ++readSequence.current;
    setError("");
    setMessage("");
    try {
      if (action === "save") {
        const result = await saveCollectionSchedule({
          enabled: schedule!.enabled,
          interval_minutes: intervalMinutes,
          config: {
            ...collectionScope(draftConfig),
            mode: "incremental",
            date_from: undefined,
            date_to: undefined,
          },
        });
        if (!live.current) return;
        dirty.current = false;
        setSchedule(result);
        setIntervalMinutes(result.interval_minutes);
        setMessage(
          tr(
            "采集间隔与范围已保存为滚动增量，不固定日期；定时开关保持原设置。",
            "Saved the interval and scope as rolling increments without fixed dates. The schedule switch is unchanged.",
          ),
        );
      } else if (action === "toggle") {
        const result = await toggleCollectionSchedule(!schedule!.enabled);
        if (!live.current) return;
        setSchedule(result);
        setMessage(
          result.enabled
            ? tr(
                "已开启定时采集，使用已保存的范围和间隔；草稿保持不变。",
                "Scheduled collection is enabled using the saved scope and interval. The draft is unchanged.",
              )
            : tr(
                "已关闭定时采集，当前批次会继续完成；已保存配置和草稿保持不变。",
                "Scheduled collection is disabled; the current batch will finish. Saved settings and the draft are unchanged.",
              ),
        );
      } else if (action === "publication-toggle") {
        const result = await togglePublicationVerification(
          !publications!.schedule!.enabled,
        );
        if (!live.current) return;
        setPublications((value) =>
          value ? { ...value, schedule: result } : value,
        );
        setMessage(
          result.enabled
            ? tr(
                "自动发表核验已开启，按已保存的复查间隔检查现有预印本。采集设置和未保存草稿保持不变。",
                "Automatic publication verification is enabled for existing preprints using the saved retry interval. Collection settings and unsaved drafts are unchanged.",
              )
            : tr(
                "自动发表核验已关闭，当前批次继续完成；手动补全仍可使用。采集设置和未保存草稿保持不变。",
                "Automatic publication verification is disabled. The current batch can finish, and manual backfill remains available. Collection settings and unsaved drafts are unchanged.",
              ),
        );
      } else if (action === "publication-save") {
        const result = await savePublicationVerificationInterval(retryDays);
        if (!live.current) return;
        publicationRetryDirty.current = false;
        setPublicationIntervalError("");
        setPublicationRetryDays(String(result.retry_interval_days));
        setPublications((value) =>
          value ? { ...value, schedule: result } : value,
        );
        setMessage(
          tr(
            `未解决记录的复查间隔已保存为${result.retry_interval_days}天，自动发表核验开关保持原设置。`,
            `Saved a ${result.retry_interval_days}-day retry interval for unresolved records. The automatic verification switch is unchanged.`,
          ),
        );
      } else if (action === "run") {
        await runCollectionSchedule();
        if (!live.current) return;
        setMessage(
          tr(
            "已请求运行保存的配置；定时开关保持原设置。",
            "Requested a run of the saved configuration; its schedule setting is unchanged.",
          ),
        );
      } else {
        const result = await refreshPublicationMetadata();
        if (!live.current) return;
        wasBackfilling.current = true;
        setPublications((value) =>
          value ? { ...value, running: true } : value,
        );
        setMessage(
          result.status === "running"
            ? tr(
                "发表信息补全正在运行。",
                "Publication backfill is already running.",
              )
            : tr(
                "已排队补全一批现有论文的发表信息。",
                "Queued a batch of existing papers for publication backfill.",
              ),
        );
      }
      pendingAction.current = false;
      changed.current();
      await read();
    } catch (e) {
      if (!live.current) return;
      setError(
        e instanceof ApiError && (e.status === 401 || e.status === 403)
          ? tr(
              "当前会话没有管理权限，请重新登录后重试。",
              "This session does not have administrator access. Sign in again and retry.",
            )
          : action === "publication-toggle"
            ? tr(
                "未能确认自动发表核验开关状态，请刷新状态后重试。",
                "Could not confirm the automatic publication verification switch. Refresh its status and retry.",
              )
            : action === "publication-save"
              ? tr(
                  "复查间隔未能保存，请检查天数或刷新状态后重试。",
                  "The retry interval could not be saved. Check the number of days or refresh status and retry.",
                )
              : action === "toggle"
                ? tr(
                    "未能确认定时开关状态，请刷新状态后重试。",
                    "Could not confirm the schedule switch state. Refresh its status and retry.",
                  )
                : e instanceof ApiError && e.status === 422
                  ? tr(
                      "设置无效，请检查来源、方向和采集间隔。",
                      "Invalid settings. Check sources, directions and the interval.",
                    )
                  : e instanceof ApiError && e.status === 409
                    ? tr(
                        "已有任务运行，请等待完成后重试。",
                        "A job is already active. Retry after it finishes.",
                      )
                    : tr(
                        "操作未完成，请刷新状态后重试。",
                        "The operation did not finish. Refresh the status and retry.",
                      ),
      );
    } finally {
      pendingAction.current = false;
      if (live.current) setBusy("");
    }
  }

  return (
    <section className="collection-automation" aria-label={tr("定时采集与发表信息", "Scheduled collection and publication metadata")}>
      <div className="source-section-heading">
        <h2>{tr("定时增量采集", "Scheduled incremental collection")}</h2>
        <button className="button secondary automation-toggle" type="button" role="switch" aria-checked={schedule?.enabled ?? false}
          aria-label={schedule?.enabled ? tr("关闭定时采集", "Disable scheduled collection") : tr("开启定时采集", "Enable scheduled collection")}
          disabled={!!busy || !schedule} onClick={() => void perform("toggle")}>
          {busy === "toggle" ? tr("更新中…", "Updating…") : schedule?.enabled ? tr("定时采集：已开启", "Collection schedule: on") : tr("定时采集：已关闭", "Collection schedule: off")}
        </button>
      </div>
      {!schedule && <p className="ingestion-help" role="status">{tr("读取定时设置…", "Loading schedule…")}</p>}
      {schedule?.running && <p className="automation-running" role="status">{tr("当前采集批次正在执行", "The current collection batch is running")}</p>}
      <div className="automation-settings">
        <label className="automation-interval">{tr("采集间隔（分钟）", "Interval (minutes)")}
          <input type="number" min={15} max={10080} step={1} value={intervalMinutes} disabled={!!busy || !schedule}
            onChange={(event) => { dirty.current = true; setIntervalMinutes(Number(event.target.value)); }} />
        </label>
        <label className="automation-interval">{tr("每轮最多新增论文数（全部来源）", "New papers per cycle (all sources)")}
          <input type="number" min={1} max={10000} step={1} value={draftConfig.max_new_papers ?? ""} placeholder={tr("留空不限制", "Blank for no limit")}
            disabled={!!busy} onChange={(event) => onChangeLimit(event.target.value === "" ? null : Number(event.target.value))} />
        </label>
      </div>
      <div className="automation-actions">
        <button className="button secondary" type="button" disabled={!!busy || !schedule} onClick={() => void perform("save")}>{busy === "save" ? tr("保存中…", "Saving…") : tr("保存间隔与采集范围", "Save interval and scope")}</button>
        <button className="button secondary" type="button" disabled={!!busy || !schedule || schedule.running} onClick={() => void perform("run")}>{busy === "run" ? tr("启动中…", "Starting…") : tr("立即运行已保存配置", "Run saved configuration now")}</button>
      </div>
      {schedule && <>
        <dl className="automation-times">
          <div><dt>{tr("下次执行", "Next run")}</dt><dd>{schedule.enabled ? stamp(schedule.next_run_at) : tr("未安排", "Not scheduled")}</dd></div>
          <div><dt>{tr("最近执行", "Last run")}</dt><dd>{stamp(schedule.last_run_at)}</dd></div>
        </dl>
        <details className="saved-collection-scope">
          <summary>{tr("已保存采集范围", "Saved collection scope")}</summary>
          <dl className="saved-scope-values">
            <div><dt>{tr("来源", "Sources")}</dt><dd>{schedule.config.sources.map((id) => sources.find((source) => source.id === id)?.name || id).join(", ")}</dd></div>
            <div><dt>{tr("研究方向", "Research directions")}</dt><dd>{schedule.config.research_topics?.length ? expandTopicIds(schedule.config.research_topics).map(directionLabel).join(", ") : tr("未选择", "None selected")}</dd></div>
            <div><dt>{schedule.config.max_candidates == null ? tr("旧每来源候选预算", "Legacy per-source candidate budget") : tr("每轮最多候选论文数", "Maximum candidates per run")}</dt><dd>{candidateLimit(schedule.config)}</dd></div>
            <div><dt>{tr("新增上限", "New-paper limit")}</dt><dd>{schedule.config.max_new_papers ?? tr("不限制", "No limit")}</dd></div>
          </dl>
          <button className="button secondary" type="button" disabled={!!busy} onClick={() => { onLoadConfig(schedule.config); setMessage(tr("已载入保存的范围，可在“采集范围”页修改。", "Loaded the saved scope. Edit it in Scope.")); }}>{tr("载入已保存配置", "Load saved configuration")}</button>
        </details>
        {schedule.last_error && <p className="source-message" role="alert">{schedule.last_error}</p>}
      </>}
      <section className="publication-backfill" aria-label={tr("发表信息补全", "Publication metadata backfill")}>
        <div className="source-section-heading">
          <h3>{tr("发表信息补全", "Publication metadata backfill")}</h3>
          <button className="button secondary" type="button" aria-label={tr("补全一批现有论文", "Backfill a batch of existing papers")}
            disabled={!!busy || !publications || publications.running || publications.eligible_ready === 0} onClick={() => void perform("publications")}>
            {publications?.running || busy === "publications" ? tr("补全中…", "Backfilling…") : publications?.eligible_ready === 0 ? (publications.eligible_blocked || 0) > 0 ? tr("等待来源恢复", "Waiting for providers") : tr("暂无到期论文", "No papers due") : tr("补全一批现有论文", "Backfill a batch")}
          </button>
        </div>
        <div className="publication-automation-controls">
          <button className="button secondary automation-toggle" type="button" role="switch" aria-checked={publicationSchedule?.enabled ?? false}
            aria-label={publicationSchedule?.enabled ? tr("关闭自动发表核验", "Disable automatic verification") : tr("开启自动发表核验", "Enable automatic verification")}
            disabled={!!busy || !publicationSchedule} onClick={() => void perform("publication-toggle")}>
            {busy === "publication-toggle" ? tr("更新中…", "Updating…") : publicationSchedule?.enabled ? tr("自动重试：已开启", "Automatic retry: on") : tr("自动重试：已关闭", "Automatic retry: off")}
          </button>
          <label className="automation-interval">{tr("未解决记录复查间隔（天）", "Unresolved retry interval (days)")}
            <input type="number" min={1} max={365} step={1} value={publicationRetryDays} disabled={!!busy || !publicationSchedule}
              aria-invalid={!!publicationIntervalError} aria-describedby={publicationIntervalError ? publicationIntervalErrorId : undefined}
              onChange={(event) => { publicationRetryDirty.current = true; setPublicationRetryDays(event.target.value); setPublicationIntervalError(""); }} />
          </label>
          <button className="button secondary" type="button" disabled={!!busy || !publicationSchedule} onClick={() => void perform("publication-save")}>{busy === "publication-save" ? tr("保存中…", "Saving…") : tr("保存复查间隔", "Save retry interval")}</button>
        </div>
        {publicationIntervalError && <p className="source-message" role="alert" id={publicationIntervalErrorId}>{publicationIntervalError}</p>}
        {publications?.running && <p className="automation-running" role="status">{tr("当前核验批次正在执行", "The current verification batch is running")}</p>}
        {publications && !publicationSchedule && <p className="source-message" role="status">{tr("自动发表核验设置暂不可用", "Automatic verification settings are unavailable")}</p>}
        {publicationSchedule && <p className="ingestion-help">{tr("下次自动核验", "Next automatic verification")}: {publicationSchedule.enabled ? publicationSchedule.next_check_at ? stamp(publicationSchedule.next_check_at) : tr("暂无到期记录", "No records due") : tr("未安排", "Not scheduled")}</p>}
        {publications ? <PublicationDiagnostics status={publications} stamp={stamp} /> : <p className="ingestion-help" role="status">{tr("读取发表核验状态…", "Loading verification status…")}</p>}
      </section>
      {loadError && <p className="source-message" role="alert">{tr("部分自动采集状态暂不可用。", "Some automation status is unavailable.")} <button className="text-button" type="button" onClick={() => void read()}>{tr("重试", "Retry")}</button></p>}
      {error && <p className="source-message" role="alert">{error} <button className="text-button" type="button" disabled={!!busy} onClick={() => void read()}>{tr("刷新状态", "Refresh status")}</button></p>}
      {message && <p className="source-message" role="status">{message}</p>}
    </section>
  );
}
