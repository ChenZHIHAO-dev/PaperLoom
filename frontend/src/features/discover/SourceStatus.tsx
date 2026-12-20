import { useCallback, useEffect, useId, useRef, useState } from "react";
import { Database, RefreshCw, SlidersHorizontal } from "lucide-react";
import { Dialog } from "../../shared/Dialog";
import "./source-dialog.css";
import { useAuth } from "../auth/AuthProvider";
import { usePreferences } from "../settings/preferences";
import { ApiError } from "../../shared/api";
import { expandTopicIds, visibleTopics } from "../../shared/topics";
import type {
  IngestionConfig,
  SourceStatus as Status,
  Topic,
} from "../../shared/types";
import { loadSourceStatus, loadTopics, refreshSources, resumeSourceJob } from "./api";
import { CollectionAutomation } from "./CollectionAutomation";
import { candidateLimit, collectionScope, defaults, terms } from "./ingestionConfig";

const activeStates = ["queued", "running"];

export function SourceStatus({ onUpdated }: { onUpdated: () => void }) {
  const { locale, tr } = usePreferences();
  const { user } = useAuth();
  const [data, setData] = useState<Status | null>(null);
  const [unavailable, setUnavailable] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [expanded, setExpanded] = useState(false);
  const closeSources = useCallback(() => setExpanded(false), []);
  const [panel, setPanel] = useState("sources");
  const [draftError, setDraftError] = useState("");
  const [config, setConfig] = useState<IngestionConfig>(defaults);
  const [keywords, setKeywords] = useState("");
  const [excluded, setExcluded] = useState("");
  const [topics, setTopics] = useState<Topic[]>([]);
  const [presetsUnavailable, setPresetsUnavailable] = useState(false);
  const previousActive = useRef(false);
  const sequence = useRef(0);
  const detailId = useId();
  const active = !!data?.job && activeStates.includes(data.job.status);
  const admin = user?.role === "admin";
  useEffect(() => {
    setExpanded(false);
    setConfig(defaults);
    setKeywords("");
    setExcluded("");
    setDraftError("");
  }, [user?.id, user?.role]);
  const presets = topics.filter((topic) => topic.acquisition_preset);
  useEffect(() => {
    let live = true;
    loadTopics()
      .then((value) => {
        if (live) {
          setTopics(visibleTopics(value));
          setPresetsUnavailable(false);
        }
      })
      .catch(() => {
        if (live) setPresetsUnavailable(true);
      });
    return () => {
      live = false;
    };
  }, []);
  const read = useCallback(async () => {
    const request = ++sequence.current;
    try {
      const next = await loadSourceStatus();
      if (request !== sequence.current) return;
      const running = !!next.job && activeStates.includes(next.job.status);
      if (previousActive.current && !running) onUpdated();
      previousActive.current = running;
      setData(next);
      setUnavailable(false);
    } catch {
      if (request === sequence.current) setUnavailable(true);
    }
  }, [onUpdated]);
  useEffect(() => {
    setError("");
    setMessage("");
    setPanel("sources");
    setPending(false);
    void read();
    return () => {
      ++sequence.current;
    };
  }, [read, user?.id, user?.role]);
  useEffect(() => {
    if (!active && !(admin && expanded)) return;
    const timer = setInterval(() => void read(), active ? 2500 : 10000);
    return () => clearInterval(timer);
  }, [active, admin, expanded, read]);

  async function update(resume = false, custom = false) {
    if (custom && (!Number.isInteger(candidateLimit(config)) || candidateLimit(config) < 1 || candidateLimit(config) > 2000)) {
      setDraftError(tr("候选论文数需为1至2000之间的整数。", "Use a whole-number candidate limit from 1 to 2000."));
      return;
    }
    if (custom && !config.sources.length) {
      setDraftError(
        tr("请至少选择一个论文来源。", "Select at least one paper source."),
      );
      return;
    }
    if (custom && !config.research_topics?.length) {
      setDraftError(
        tr(
          "请至少选择一个研究方向。",
          "Select at least one research direction.",
        ),
      );
      return;
    }
    setDraftError("");
    setPending(true);
    setError("");
    setMessage("");
    try {
      const requestConfig = {
        ...collectionScope(config),
        keywords: terms(keywords),
        exclude_keywords: terms(excluded),
      };
      const result =
        resume && data?.job
          ? await resumeSourceJob(data.job.id)
          : await refreshSources(custom ? requestConfig : undefined);
      previousActive.current = activeStates.includes(result.status);
      if (!previousActive.current)
        setMessage(
          tr(
            "已复用最近任务；未重复请求来源。",
            "Reused the recent job without repeating upstream requests.",
          ),
        );
      await read();
    } catch (e) {
      setError(
        e instanceof ApiError && e.status === 422
          ? tr(
              "采集配置无效，请检查来源、研究方向、日期和数量范围。",
              "Invalid scope. Check sources, research directions, dates and limits.",
            )
          : e instanceof ApiError && e.status === 409
            ? tr(
                "已有其他任务运行，或该任务不能继续。请刷新状态。",
                "Another job is active, or this job cannot resume. Refresh its status.",
              )
            : e instanceof ApiError && e.status === 429
              ? tr(
                  "请求过于频繁，请稍后重试。",
                  "Too many requests. Please retry later.",
                )
              : tr(
                  "采集未能启动，请检查来源状态后重试。",
                  "Could not start collection. Check source status and retry.",
                ),
      );
      await read();
    } finally {
      setPending(false);
    }
  }
  function selectPreset(id: string, selected: boolean) {
    const researchTopics = selected
      ? [...new Set([...(config.research_topics || []), id])]
      : (config.research_topics || []).filter((value) => value !== id);
    setConfig({
      ...config,
      research_topics: researchTopics,
    });
  }
  function stamp(value?: string | null) {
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
  function state(status: string) {
    const names: Record<string, [string, string]> = {
      queued: ["等待采集", "Queued"],
      running: ["采集中", "Collecting"],
      completed: ["范围采集完成", "Scope complete"],
      paused: ["已到本轮上限，可继续", "Budget reached; can continue"],
      degraded: [
        "来源降级，原范围未完成",
        "Degraded; original scope incomplete",
      ],
      partial: ["部分完成，可重试", "Partial; retry available"],
      failed: ["采集失败", "Failed"],
      interrupted: ["任务中断，可继续", "Interrupted; can continue"],
      archived: ["已归档", "Archived"],
      limited: [
        "已达新增上限，等待下一轮",
        "New-paper limit reached; next cycle required",
      ],
    };
    return names[status] ? tr(...names[status]) : status;
  }
  function filterLabel(reason: string) {
    const names: Record<string, [string, string]> = {
      outside_categories: ["分类范围外", "Outside categories"],
      outside_window: ["时间窗外", "Outside window"],
      missing_publication_date: ["缺少发表日期", "Missing publication date"],
      excluded_keyword: ["命中排除词", "Excluded keyword"],
      keyword_not_matched: ["未命中包含词", "No include keyword"],
      research_topic_not_matched: [
        "未匹配采集方向",
        "No research direction match",
      ],
    };
    return names[reason] ? tr(...names[reason]) : reason;
  }
  if (!data)
    return (
      <div className="source-status">
        <Database size={15} />
        <span>
          {unavailable
            ? tr("来源状态暂不可用", "Source status unavailable")
            : tr("读取来源状态…", "Loading source status…")}
        </span>
        {unavailable && (
          <button className="text-button" onClick={() => void read()}>
            {tr("重试", "Retry")}
          </button>
        )}
      </div>
    );
  const job = data.job;
  const jobStatus = job
    ? job.config || job.status === "archived"
      ? state(job.status)
      : tr("旧版更新任务已结束", "Legacy refresh finished")
    : "";
  const canResume = job?.status !== "archived" && !!job?.resumable;
  const latest = data.sources
    .map((s) => s.last_sync)
    .filter((s): s is string => !!s)
    .sort()
    .at(-1);
  const stats = job?.stats;
  const counts: [string, string, number][] = stats
    ? [
        ["累计抓取", "Total fetched", stats.fetched],
        ["累计新增", "Total new", stats.inserted],
        ["累计更新", "Total updated", stats.updated],
        ["累计未变化", "Total unchanged", stats.unchanged],
        ["累计旧版跳过", "Total older skipped", stats.older_skipped],
        ["累计过滤", "Total filtered", stats.filtered],
        ["累计无效", "Total invalid", stats.invalid],
        ["累计缺少摘要", "Total missing abstract", stats.missing_abstract],
        ["累计批次", "Total batches", stats.pages],
        ["累计失败事件", "Total failures", stats.failed],
        ["累计因新增上限暂缓", "Total deferred by new-paper limit", stats.deferred ?? 0],
      ]
    : [];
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
        <span className="source-latest">
          {active && job ? jobStatus : stamp(latest)}
        </span>
      </div>
      <div className="source-status-actions">
        <button
          className="button secondary source-disclosure"
          type="button"
          aria-haspopup="dialog"
          aria-expanded={expanded}
          aria-controls={expanded ? detailId : undefined}
          onClick={() => setExpanded(true)}
        >
          <SlidersHorizontal size={16} aria-hidden="true" />
          {tr("来源与采集", "Sources & collection")}
        </button>
      </div>
      {(error || unavailable) && (
        <p className="source-message" role="alert">
          {error ||
            tr(
              "状态暂时无法刷新，下面是上次结果。",
              "Could not refresh status; showing the last result.",
            )}
        </p>
      )}
      {message && (
        <p className="source-message" role="status">
          {message}
        </p>
      )}
      {job && !active && (
        <p
          className={`source-job-status ${job.status === "completed" ? "" : "source-message"}`}
          role="status"
        >
          {jobStatus}
          {stats
            ? job.status === "archived"
              ? tr(
                  ` · 历史新增 ${stats.inserted}，历史更新 ${stats.updated}`,
                  ` · Historically ${stats.inserted} new, ${stats.updated} updated`,
                )
              : tr(
                  ` · 新增 ${stats.inserted}，更新 ${stats.updated}`,
                  ` · ${stats.inserted} new, ${stats.updated} updated`,
                )
            : ""}
        </p>
      )}
      {expanded && (
        <Dialog
          onClose={closeSources}
          label={tr("来源与采集", "Sources & collection")}
          className="source-dialog"
        >
          <header className="source-dialog-header">
            <h2>{tr("来源与采集", "Sources & collection")}</h2>

            <nav
              className="source-dialog-tabs"
              aria-label={tr("采集设置分区", "Collection sections")}
            >
              {[
                ["sources", tr("数据来源", "Sources")],
                ...(admin
                  ? [
                      ["scope", tr("采集范围", "Scope")],
                      ["automation", tr("计划与核验", "Automation")],
                    ]
                  : []),
                ["activity", tr("运行记录", "Activity")],
              ].map(([key, label]) => (
                <button
                  key={key}
                  aria-pressed={panel === key}
                  onClick={() => setPanel(key)}
                >
                  {label}
                </button>
              ))}
            </nav>
          </header>
          <div id={detailId} className="source-expanded source-dialog-body">
            <div className="source-dialog-overview">
              <span>
                <strong>{data.total_records}</strong> {tr("篇论文", "papers")}
              </span>
              <span>
                {data.sources.length} {tr("个来源", "sources")}
              </span>
            </div>
            {(error || unavailable) && (
              <p className="source-message" role="alert">
                {error ||
                  tr(
                    "状态暂不可用，请重试。",
                    "Status unavailable. Please retry.",
                  )}
              </p>
            )}
            {message && (
              <p className="source-message" role="status">
                {message}
              </p>
            )}
            <div hidden={panel !== "sources"}>
              <p>
                {tr(
                  `来源接入 ${data.live_records} 篇，初始样例 ${data.seed_records} 篇。`,
                  `${data.live_records} imported papers and ${data.seed_records} initial sample records.`,
                )}
              </p>
              <p>
                {tr(
                  "顶部“已入库”是当前论文数量。同一论文可对应多个采集来源，各来源条数可能重叠。",
                  "The headline paper count describes the current catalog. A paper may have multiple acquisition sources, so individual source counts can overlap.",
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
                      ? tr("采集中", "Collecting")
                      : source.status === "error"
                        ? tr("最近采集失败", "Last attempt failed")
                        : source.status === "degraded"
                          ? tr("降级结果", "Degraded result")
                          : !source.enabled
                            ? tr("需要配置", "Setup required")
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
            <div hidden={panel !== "automation"}>
              {admin && (
                <CollectionAutomation
                  key={user?.id}
                  draftConfig={{
                    ...collectionScope(config),
                    keywords: terms(keywords),
                    exclude_keywords: terms(excluded),
                  }}
                  topics={topics}
                  sources={data.sources}
                  onLoadConfig={(value) => {
                    setConfig(collectionScope(value));
                    setKeywords(value.keywords.join(", "));
                    setExcluded(value.exclude_keywords.join(", "));
                  }}
                  onChangeLimit={(value) =>
                    setConfig((previous) => ({
                      ...previous,
                      max_new_papers: value,
                    }))
                  }
                  onChanged={() => {
                    void read();
                    onUpdated();
                  }}
                />
              )}
            </div>
            <div hidden={panel !== "activity"}>
              <div className="source-job-actions">
                {admin && (
                  <button
                    className="button secondary source-refresh"
                    disabled={pending || active}
                    title={
                      canResume
                        ? tr(
                            "继续原任务的来源和研究方向，保留已有断点。",
                            "Resume the original sources and directions from saved checkpoints.",
                          )
                        : tr(
                            "使用服务器已保存的统一采集配置。",
                            "Use the unified collection scope saved on the server.",
                          )
                    }
                    onClick={() => void update(canResume)}
                  >
                    <RefreshCw size={14} className={active ? "spin" : ""} />
                    <span>
                      {pending || active
                        ? tr("采集中…", "Collecting…")
                        : canResume
                          ? tr("继续任务", "Continue job")
                          : tr("按已保存配置更新", "Refresh saved scope")}
                    </span>
                  </button>
                )}

                <button className="text-button" onClick={() => void read()}>
                  {tr("刷新状态", "Refresh status")}
                </button>
              </div>
              {!job && <p>{tr("暂无采集任务。", "No collection job yet.")}</p>}
              {job && (
                <div className="ingestion-result">
                  <h2>
                    {job.status === "archived"
                      ? tr("已归档采集任务", "Archived collection job")
                      : tr("最近采集任务", "Latest collection job")}
                  </h2>
                  <p>
                    {jobStatus} · {stamp(job.started_at)}
                  </p>
                  {!job.config && (
                    <p className="ingestion-help">
                      {tr(
                        `旧版任务记录接收 ${job.imported} 条（含已有记录更新），未记录新增等分类统计。`,
                        `This legacy job accepted ${job.imported} records, including existing updates; classified counts were not recorded.`,
                      )}
                    </p>
                  )}
                  {job.window_start && (
                    <p>
                      {tr("任务时间窗", "Job window")}:{" "}
                      {stamp(job.window_start)} — {stamp(job.window_end)}
                    </p>
                  )}
                  {job.config && (
                    <p>
                      {tr("来源", "Sources")}:{" "}
                      {job.config.sources
                        .map(
                          (id) =>
                            data.sources.find((s) => s.id === id)?.name || id,
                        )
                        .join(", ")}{" "}
                      · {tr("模式", "Mode")}:{" "}
                      {job.config.mode === "backfill"
                        ? tr("历史补采", "Backfill")
                        : tr("增量采集", "Incremental")}
                    </p>
                  )}
                  {!!job.config?.research_topics?.length && (
                    <p>
                      {tr("采集方向", "Collection directions")}:{" "}
                      {expandTopicIds(job.config.research_topics)
                        .map((id) => {
                          const topic = topics.find((value) => value.id === id);
                          return topic
                            ? locale === "zh"
                              ? topic.label_zh
                              : topic.label_en
                            : id;
                        })
                        .join(", ")}
                    </p>
                  )}
                  <dl className="ingestion-counts">
                    {counts.map(([zh, en, count]) => (
                      <div key={en}>
                        <dt>{tr(zh, en)}</dt>
                        <dd>{count}</dd>
                      </div>
                    ))}
                  </dl>
                  {job.config?.max_new_papers != null && (
                    <p className="ingestion-help">
                      {tr(
                        `本轮新增 ${job.stats?.inserted ?? 0} / ${job.config.max_new_papers} 篇。达到上限后，本轮不再自动续跑；下一定时轮次继续剩余范围。`,
                        `New this cycle: ${job.stats?.inserted ?? 0} / ${job.config.max_new_papers}. The limit stops this cycle's automatic continuation; the next scheduled cycle continues the remaining scope.`,
                      )}
                    </p>
                  )}
                  {job.checkpoints &&
                    Object.entries(job.checkpoints).map(([id, cp]) => (
                      <p className="ingestion-checkpoint" key={id}>
                        {data.sources.find((s) => s.id === id)?.name || id}:{" "}
                        {tr(
                          `已处理 ${cp.offset} 条 / ${cp.pages ?? "—"} 批`,
                          `${cp.offset} records / ${cp.pages ?? "—"} batches`,
                        )}
                        {cp.total != null
                          ? ` (${tr("来源结果数", "source results")}: ${cp.total})`
                          : ""}{" "}
                        ·{" "}
                        {cp.complete
                          ? cp.coverage === "bounded_sample"
                            ? tr("本轮选定样本完成", "Selected sample complete")
                            : cp.coverage === "finite_catalog" ||
                                cp.coverage === "catalog_snapshot"
                              ? tr(
                                  "所选目录快照扫描完成",
                                  "Selected catalog snapshot scanned",
                                )
                              : tr("已完成", "Complete")
                          : tr("尚未完成", "Incomplete")}
                        {cp.filter_reasons &&
                          Object.keys(cp.filter_reasons).length > 0 && (
                            <span>
                              <br />
                              {tr("过滤原因", "Filter reasons")}:{" "}
                              {Object.entries(cp.filter_reasons)
                                .map(
                                  ([reason, count]) =>
                                    `${filterLabel(reason)} ${count}`,
                                )
                                .join(" · ")}
                            </span>
                          )}
                      </p>
                    ))}
                  {job.errors.length > 0 && (
                    <ul className="source-errors">
                      {job.errors.map((value, index) => (
                        <li key={index}>{value}</li>
                      ))}
                    </ul>
                  )}
                </div>
              )}
            </div>
            <div hidden={panel !== "scope"}>

              {admin && (
                <form
                  className="ingestion-form"
                  onSubmit={(event) => {
                    event.preventDefault();
                    void update(false, true);
                  }}
                >
                  <h2>{tr("配置采集范围", "Collection scope")}</h2>

                  <fieldset>
                    <legend>{tr("论文来源", "Paper sources")}</legend>
                    <div className="ingestion-sources">
                      {data.sources.map((source) => (
                        <label key={source.id}>
                          <input
                            type="checkbox"
                            checked={config.sources.includes(source.id)}
                            disabled={!source.enabled}
                            onChange={(e) =>
                              setConfig({
                                ...config,
                                sources: e.target.checked
                                  ? [...config.sources, source.id]
                                  : config.sources.filter(
                                      (id) => id !== source.id,
                                    ),
                              })
                            }
                          />
                          {source.name}
                          {!source.enabled
                            ? tr("（需配置）", " (setup required)")
                            : ""}
                        </label>
                      ))}
                    </div>
                  </fieldset>
                  {presets.length > 0 && (
                    <fieldset className="ingestion-presets">
                      <legend>
                        {tr(
                          "统一研究方向（所有来源，可多选）",
                          "Research directions (all sources, select any)",
                        )}
                      </legend>
                      <div className="ingestion-preset-options">
                        {presets.map((topic) => (
                          <label key={topic.id} className="ingestion-subtopic">
                            <input
                              type="checkbox"
                              checked={
                                config.research_topics?.includes(topic.id) ||
                                false
                              }
                              onChange={(event) =>
                                selectPreset(topic.id, event.target.checked)
                              }
                            />
                            <span>
                              {locale === "zh"
                                ? topic.label_zh
                                : topic.label_en}
                            </span>
                          </label>
                        ))}
                      </div>
                      <div className="automation-actions">
                        <button
                          className="text-button"
                          type="button"
                          onClick={() => {
                            setConfig({
                              ...config,
                              research_topics: presets.map((topic) => topic.id),
                            });
                          }}
                        >
                          {tr(
                            "选择全部研究方向",
                            "Select all research directions",
                          )}
                        </button>
                        <button
                          className="text-button"
                          type="button"
                          onClick={() =>
                            setConfig({ ...config, research_topics: [] })
                          }
                        >
                          {tr("清空方向", "Clear directions")}
                        </button>
                      </div>

                    </fieldset>
                  )}
                  {presetsUnavailable && (
                    <p className="source-message" role="status">
                      {tr(
                        "研究方向暂不可用，请稍后重试；已保存的定时配置不受影响。",
                        "Research directions are unavailable. Retry later; the saved schedule is unaffected.",
                      )}
                    </p>
                  )}
                  <div className="ingestion-fields">
                    <label>
                      {tr("采集模式", "Collection mode")}
                      <select
                        value={config.mode}
                        onChange={(e) =>
                          setConfig({
                            ...config,
                            mode: e.target.value as IngestionConfig["mode"],
                          })
                        }
                      >
                        <option value="incremental">
                          {tr(
                            "增量：跟踪来源更新",
                            "Incremental: source updates",
                          )}
                        </option>
                        <option value="backfill">
                          {tr(
                            "历史：补采所选时间范围",
                            "Backfill: selected date range",
                          )}
                        </option>
                      </select>
                    </label>
                    <label>
                      {tr("开始日期（可选）", "Start date (optional)")}
                      <input
                        type="date"
                        value={config.date_from || ""}
                        onChange={(e) =>
                          setConfig({
                            ...config,
                            date_from: e.target.value || undefined,
                          })
                        }
                      />
                    </label>
                    <label>
                      {tr("结束日期（可选）", "End date (optional)")}
                      <input
                        type="date"
                        value={config.date_to || ""}
                        onChange={(e) =>
                          setConfig({
                            ...config,
                            date_to: e.target.value || undefined,
                          })
                        }
                      />
                    </label>
                    <label>
                      {tr("每轮最多候选论文数", "Maximum candidates per run")}
                      <input type="number" min={1} max={2000} step={1} required value={candidateLimit(config)}
                        onChange={(event) => setConfig({ ...config, max_candidates: Number(event.target.value) })} />
                    </label>

                    <label>
                      {tr(
                        "每轮最多新增论文数（全部来源）",
                        "New papers per cycle (all sources)",
                      )}
                      <input
                        type="number"
                        min={1}
                        max={10000}
                        step={1}
                        value={config.max_new_papers ?? ""}
                        placeholder={tr("留空不限制", "Blank for no limit")}
                        onChange={(event) =>
                          setConfig({
                            ...config,
                            max_new_papers:
                              event.target.value === ""
                                ? null
                                : Number(event.target.value),
                          })
                        }
                      />
                    </label>
                    <label>
                      {tr(
                        "包含关键词（任一匹配）",
                        "Include keywords (match any)",
                      )}
                      <input
                        value={keywords}
                        onChange={(e) => setKeywords(e.target.value)}
                        placeholder={tr(
                          "逗号分隔，可留空",
                          "Comma separated; optional",
                        )}
                      />
                    </label>
                    <label>
                      {tr(
                        "排除关键词（任一匹配）",
                        "Exclude keywords (match any)",
                      )}
                      <input
                        value={excluded}
                        onChange={(e) => setExcluded(e.target.value)}
                        placeholder={tr(
                          "逗号分隔，可留空",
                          "Comma separated; optional",
                        )}
                      />
                    </label>
                  </div>

                  <button
                    className="button secondary"
                    disabled={pending || active}
                    type="submit"
                  >
                    {tr("按配置开始采集", "Start collection with this scope")}
                  </button>
                  {draftError && (
                    <p className="source-message" role="alert">
                      {draftError}
                    </p>
                  )}
                </form>
              )}
            </div>
          </div>
        </Dialog>
      )}
    </section>
  );
}
