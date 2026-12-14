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
  CollectionSchedule,
  PublicationBackfillStatus,
} from "../../shared/types";
import {
  loadSourceStatus,
  loadTopics,
  refreshSources,
  resumeSourceJob,
  loadCollectionSchedule,
  saveCollectionSchedule,
  toggleCollectionSchedule,
  runCollectionSchedule,
  loadPublicationBackfillStatus,
  savePublicationVerificationInterval,
  togglePublicationVerification,
  refreshPublicationMetadata,
} from "./api";

const activeStates = ["queued", "running"];
const defaults: IngestionConfig = {
  sources: ["arxiv", "usenix_osdi25"],
  mode: "incremental",
  page_size: 50,
  max_pages: 3,
  keywords: [],
  exclude_keywords: [],
  research_topics: [],
};
const terms = (text: string) =>
  text
    .split(/[,，]/)
    .map((v) => v.trim())
    .filter(Boolean);
const collectionScope = (value: IngestionConfig): IngestionConfig => ({
  ...value,
  // 平台类别由后端按统一方向映射，不把旧版单平台类别带入新配置。
  categories: undefined,
  research_topics: expandTopicIds(value.research_topics),
});

function PublicationDiagnostics({
  status,
  stamp,
}: {
  status: PublicationBackfillStatus;
  stamp: (value?: string | null) => string;
}) {
  const { tr } = usePreferences();
  const stats = status.last_stats;
  const blocked =
    status.eligible_ready === 0 && (status.eligible_blocked || 0) > 0;
  const lookupCounts: [string, string, number][] = status.lookup_outcomes
    ? [
        [
          "已找到可靠关联",
          "Reliable link found",
          status.lookup_outcomes.matched,
        ],
        [
          "查询完成、未自动关联",
          "Query completed, no automatic link",
          status.lookup_outcomes.no_match,
        ],
        ["查询未完成", "Query incomplete", status.lookup_outcomes.incomplete],
        ["尚未检查", "Not checked", status.lookup_outcomes.not_checked],
      ]
    : [];
  const batchCounts: [string, string, number | undefined][] = stats
    ? [
        ["尝试检查", "Attempted", stats.checked],
        ["关联发表记录", "Linked", stats.verified ?? stats.linked],
        ["候选待核对", "Needs review", stats.review_required],
        ["本轮未关联", "Not linked this run", stats.unknown],
      ]
    : [];
  function outcomeLabel(value?: string | null) {
    const labels: Record<string, [string, string]> = {
      success: ["查询成功", "Query succeeded"],
      matched: ["查询成功，取得候选记录", "Query succeeded with candidates"],
      verified: ["查询成功，已核验关联", "Query succeeded and linked"],
      no_match: ["查询成功，未找到匹配", "Query succeeded without a match"],
      no_matches: ["查询成功，未找到匹配", "Query succeeded without a match"],
      failed: ["查询失败", "Query failed"],
      error: ["查询失败", "Query failed"],
      skipped: ["已暂缓查询", "Query deferred"],
      cooldown: ["冷却等待", "Waiting for cooldown"],
      blocked: ["查询暂停", "Query paused"],
    };
    return value && labels[value]
      ? tr(...labels[value])
      : tr("尚无查询结果", "No query result yet");
  }
  function issueText(code?: string | null, message?: string | null) {
    const text = `${code || ""} ${message || ""}`.toLowerCase();
    if (/challenge|captcha/.test(text))
      return tr(
        "来源返回访问验证页面，自动查询已暂停，等待冷却后重试。",
        "The provider returned an access verification page. Automatic queries are paused until the cooldown ends.",
      );
    if (/429|rate.?limit|retry.?later/.test(text))
      return tr(
        "来源限制了请求频率，等待冷却后再查询。",
        "The provider limited request frequency. Queries will resume after cooldown.",
      );
    if (
      /401|403|unauthor|forbidden|access.?denied|credential|auth.?required/.test(
        text,
      )
    )
      return tr(
        "来源拒绝访问或需要授权，暂停查询以避免重复失败。",
        "The provider denied access or requires authorization. Queries are paused to avoid repeated failures.",
      );
    if (
      /timeout|timed.?out|network|unavailable|connection|http.?5\d\d/.test(text)
    )
      return tr(
        "来源连接或服务暂不可用，保留已有信息并等待重试。",
        "The provider connection or service is unavailable. Saved information is retained while waiting to retry.",
      );
    if (/invalid|malformed|content.?type|size.?limit|response|parse/.test(text))
      return tr(
        "来源响应未通过格式校验，本次结果未用于关联。",
        "The provider response did not pass validation and was not used to link a publication.",
      );
    if (code === "provider_http_error")
      return tr(
        "来源拒绝了本次查询，等待冷却后重试，已有信息保持不变。",
        "The provider rejected this query. Retry after cooldown; saved information is unchanged.",
      );
    return tr(
      "部分书目查询未完成，已有发表信息已保留；请查看来源状态和重试时间。",
      "Some bibliographic queries did not finish. Saved publication information is retained; review the provider state and retry time.",
    );
  }
  return (
    <div className="publication-diagnostics">
      <p className="ingestion-help">
        {tr(
          `预印本核验范围 ${status.total} 篇：已关联 ${status.linked} 篇，尚未关联 ${status.pending} 篇。`,
          `${status.total} preprints in the verification scope: ${status.linked} linked and ${status.pending} not yet linked.`,
        )}
      </p>
      {status.lookup_outcomes && (
        <div className="publication-lookup-counts">
          <h4>
            {tr(
              "最近查询结果（每篇只计一次）",
              "Latest query outcomes (one per paper)",
            )}
          </h4>
          <dl className="publication-batch-counts">
            {lookupCounts.map(([zh, en, count]) => (
              <div key={en}>
                <dt>{tr(zh, en)}</dt>
                <dd>{count}</dd>
              </div>
            ))}
          </dl>
          <p className="ingestion-help">
            {tr(
              "四项互不重叠，合计为核验范围内的预印本数量。未自动关联包含无匹配或候选待核对，不能据此判断是否发表；查询未完成包含来源失败或冷却等待。",
              "These four groups do not overlap and sum to the preprint verification scope. No automatic link includes no-match results and candidates requiring review; it does not establish publication status. Incomplete queries include provider failures or cooldowns.",
            )}
          </p>
        </div>
      )}
      <p className="ingestion-help">
        {tr(
          `其中 ${status.checked} 篇留有检查记录，包含已关联、候选待核对、无匹配或查询未完成的论文。`,
          `${status.checked} have a check record, including linked papers, candidates for review, no-match results and unfinished queries.`,
        )}
      </p>
      {status.eligible_ready !== undefined ? (
        <p className="ingestion-help">
          {tr(
            `当前到期队列：可检查 ${status.eligible_ready} 篇，等待来源恢复 ${status.eligible_blocked || 0} 篇。`,
            `Currently due: ${status.eligible_ready} ready for checking and ${status.eligible_blocked || 0} waiting for a provider to recover.`,
          )}
        </p>
      ) : status.eligible !== undefined ? (
        <p className="ingestion-help">
          {tr(
            `当前到复查时间 ${status.eligible} 篇。`,
            `${status.eligible} currently due for checking.`,
          )}
        </p>
      ) : null}
      {blocked && (
        <p className="publication-retry-note" role="status">
          {tr(
            "重试暂缓：当前所需书目来源处于冷却或暂停状态。下方列出原因与重试时间，恢复后可继续补全。",
            "Retries are deferred because the required bibliographic providers are cooling down or paused. The reasons and retry times are listed below; backfill can continue when they recover.",
          )}
        </p>
      )}
      <p className="ingestion-help">
        {tr("最近执行", "Last run")}: {stamp(status.last_run_at)}
      </p>
      {stats && (
        <div className="publication-batch">
          <h4>{tr("最近一批论文结果", "Latest batch paper results")}</h4>
          <dl className="publication-batch-counts">
            {batchCounts.map(([zh, en, count]) =>
              count !== undefined ? (
                <div key={en}>
                  <dt>{tr(zh, en)}</dt>
                  <dd>{count}</dd>
                </div>
              ) : null,
            )}
          </dl>
          {(stats.errors || 0) > 0 && (
            <p className="ingestion-help">
              {tr(
                `其中 ${stats.errors} 篇遇到至少一个书目来源异常，与上述结果可能重叠，不能追加计入论文数量。`,
                `${stats.errors} of these papers encountered at least one provider issue. This overlaps the results above and is not an additional paper count.`,
              )}
            </p>
          )}
          {(stats.skipped || 0) > 0 && (
            <p className="ingestion-help">
              {tr(
                `另有 ${stats.skipped} 篇未进入本批检查，未计入本批尝试检查数。`,
                `${stats.skipped} other papers were skipped and are excluded from this batch's attempted count.`,
              )}
            </p>
          )}
        </div>
      )}
      {!!status.providers?.length && (
        <div className="publication-providers">
          <h4>{tr("书目来源状态", "Bibliographic provider status")}</h4>
          <p className="ingestion-help">
            {tr(
              "查询成功但无匹配，与来源失败或冷却等待分别记录。以下是来源累计调用计数，同篇论文可能查询多个来源，不能与论文数相加。",
              "Successful queries without a match are separate from provider failures and cooldowns. These are cumulative provider-call counters; a paper can query multiple providers, so they cannot be added to paper counts.",
            )}
          </p>
          <ul className="publication-provider-list">
            {status.providers.map((provider) => (
              <li key={provider.id}>
                <div className="publication-provider-heading">
                  <strong>{provider.name}</strong>
                  <span>
                    {provider.status === "ready"
                      ? tr("可查询", "Ready")
                      : provider.status === "cooldown"
                        ? tr("冷却等待", "Cooldown")
                        : tr("暂停查询", "Paused")}
                  </span>
                </div>
                <p>
                  {tr("最近结果", "Latest result")}:{" "}
                  {outcomeLabel(provider.last_outcome)}
                </p>
                {(provider.error_code || provider.status !== "ready") && (
                  <p>{issueText(provider.error_code, provider.message)}</p>
                )}
                {provider.retry_at ? (
                  <p>
                    {tr("可重试时间", "Retry from")}: {stamp(provider.retry_at)}
                  </p>
                ) : (provider.cooldown_seconds || 0) > 0 ? (
                  <p>
                    {tr(
                      `约 ${Math.ceil(provider.cooldown_seconds! / 60)} 分钟后可重试。`,
                      `Retry in about ${Math.ceil(provider.cooldown_seconds! / 60)} minutes.`,
                    )}
                  </p>
                ) : null}
                {provider.requests !== undefined && (
                  <p className="publication-provider-counts">
                    {tr(
                      `请求 ${provider.requests} 次，成功 ${provider.successes || 0} 次（其中无匹配 ${provider.no_matches || 0} 次），失败 ${provider.failures || 0} 次，暂缓 ${provider.skipped || 0} 次。`,
                      `${provider.requests} requests, ${provider.successes || 0} successes (including ${provider.no_matches || 0} without a match), ${provider.failures || 0} failures and ${provider.skipped || 0} deferred queries.`,
                    )}
                  </p>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
      {status.last_error && (
        <p className="source-message" role="alert">
          {issueText(null, status.last_error)}
        </p>
      )}
    </div>
  );
}

function CollectionAutomation({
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
  const scheduleHelpId = useId();
  const publicationScheduleHelpId = useId();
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
      setSchedule({
        ...scheduled.value,
        config: collectionScope(scheduled.value.config),
      });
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
        setSchedule({ ...result, config: collectionScope(result.config) });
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
        setSchedule({ ...result, config: collectionScope(result.config) });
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
    <section
      className="collection-automation"
      aria-label={tr(
        "定时采集与发表信息",
        "Scheduled collection and publication metadata",
      )}
    >
      <h2>{tr("定时增量采集", "Scheduled incremental collection")}</h2>
      {schedule ? (
        <>
          <div className="automation-control">
            <p className="automation-state">
              <strong>
                {schedule.enabled
                  ? tr("定时已开启", "Schedule enabled")
                  : tr("定时已关闭", "Schedule disabled")}
              </strong>
              {schedule.enabled && (
                <>
                  {" "}
                  ·{" "}
                  {tr(
                    `每${schedule.interval_minutes}分钟`,
                    `Every ${schedule.interval_minutes} minutes`,
                  )}
                </>
              )}
              {schedule.running && (
                <span className="automation-running">
                  {tr("当前批次正在执行", "Current batch is running")}
                </span>
              )}
            </p>
            <button
              className="button secondary automation-toggle"
              type="button"
              disabled={!!busy}
              aria-pressed={schedule.enabled}
              aria-describedby={scheduleHelpId}
              onClick={() => void perform("toggle")}
            >
              {busy === "toggle"
                ? schedule.enabled
                  ? tr("正在关闭…", "Disabling…")
                  : tr("正在开启…", "Enabling…")
                : schedule.enabled
                  ? tr("关闭定时采集", "Disable scheduled collection")
                  : tr("开启定时采集", "Enable scheduled collection")}
            </button>
          </div>
          <p className="ingestion-help" id={scheduleHelpId}>
            {tr(
              "开关立即生效，不保存草稿。关闭后，当前批次完成，后续批次停止。后端容器需持续运行。",
              "The switch applies immediately without saving drafts. Turning it off lets the current batch finish and stops future batches. The backend container must remain running.",
            )}
          </p>
          <dl className="automation-times">
            <div>
              <dt>{tr("下次执行", "Next run")}</dt>
              <dd>
                {schedule.enabled
                  ? stamp(schedule.next_run_at)
                  : tr("未安排", "Not scheduled")}
              </dd>
            </div>
            <div>
              <dt>{tr("最近执行", "Last run")}</dt>
              <dd>{stamp(schedule.last_run_at)}</dd>
            </div>
          </dl>
          <p className="ingestion-help">
            {tr("已保存新增上限", "Saved new-paper limit")}:{" "}
            {schedule.config.max_new_papers ?? tr("不限制", "No limit")}
          </p>
          <p className="ingestion-help">
            {tr("已保存来源", "Saved sources")}:{" "}
            {schedule.config.sources
              .map(
                (id) => sources.find((source) => source.id === id)?.name || id,
              )
              .join(", ")}
          </p>
          <p className="ingestion-help">
            {tr("已保存方向", "Saved directions")}:{" "}
            {schedule.config.research_topics?.length
              ? expandTopicIds(schedule.config.research_topics)
                  .map(directionLabel)
                  .join(", ")
              : tr("未选择", "None selected")}
          </p>
          {schedule.last_error && (
            <p className="source-message" role="alert">
              {schedule.last_error}
            </p>
          )}
        </>
      ) : (
        <p className="ingestion-help">
          {tr("读取定时设置…", "Loading schedule…")}
        </p>
      )}
      <div className="automation-settings">
        <label className="automation-interval">
          {tr("采集间隔（分钟）", "Interval (minutes)")}
          <input
            type="number"
            min={15}
            max={10080}
            step={1}
            value={intervalMinutes}
            disabled={!!busy || !schedule}
            onChange={(event) => {
              dirty.current = true;
              setIntervalMinutes(Number(event.target.value));
            }}
          />
        </label>
      </div>
      <p className="ingestion-help">
        {tr(
          "保存使用“采集范围”分区中的来源、方向和预算，改为滚动增量，不保留手动日期。未完成范围自动续跑；发表核验由独立开关控制。",
          "Saving uses the sources, directions and budget in the Scope panel as rolling increments without fixed dates. Unfinished scopes resume automatically. Publication verification has its own switch.",
        )}
      </p>
      <label className="automation-interval">
        {tr(
          "每轮最多新增论文数（全部来源）",
          "New papers per cycle (all sources)",
        )}
        <input
          type="number"
          min={1}
          max={10000}
          step={1}
          value={draftConfig.max_new_papers ?? ""}
          placeholder={tr("留空不限制", "Blank for no limit")}
          disabled={!!busy}
          onChange={(event) =>
            onChangeLimit(
              event.target.value === "" ? null : Number(event.target.value),
            )
          }
        />
      </label>
      <p className="ingestion-help">
        {tr(
          "新增上限跨全部来源及自动续跑批次累计；更新、重复和过滤不占名额。达到上限后等待采集间隔，下一轮从保留的进度继续。留空不限制；保存后生效，开关保持不变。",
          "The new-paper limit spans all sources and continuation batches. Updates, duplicates and filtered records do not consume it. At the limit, collection waits for its interval, then continues from saved progress with a fresh allowance. Blank means no limit; saving applies the draft without changing the switch.",
        )}
      </p>
      <div className="automation-actions">
        <button
          className="button secondary"
          type="button"
          disabled={!!busy || !schedule}
          onClick={() => void perform("save")}
        >
          {busy === "save"
            ? tr("保存中…", "Saving…")
            : tr("保存间隔与采集范围", "Save interval and scope")}
        </button>
        <button
          className="text-button"
          type="button"
          disabled={!!busy || !schedule}
          onClick={() => {
            if (schedule) {
              onLoadConfig(schedule.config);
              setMessage(
                tr(
                  "已载入保存的范围，可在“采集范围”页查看或修改。",
                  "Loaded the saved scope. Review or edit it in Scope.",
                ),
              );
            }
          }}
        >
          {tr("载入已保存配置", "Load saved configuration")}
        </button>
        <button
          className="text-button"
          type="button"
          disabled={!!busy || !schedule || schedule.running}
          onClick={() => void perform("run")}
        >
          {busy === "run"
            ? tr("启动中…", "Starting…")
            : tr("立即运行已保存配置", "Run saved configuration now")}
        </button>
      </div>

      <div className="publication-backfill">
        <h3>{tr("发表信息补全", "Publication metadata backfill")}</h3>
        <div className="publication-automation-controls">
          <div className="automation-control">
            <p className="automation-state">
              <strong>
                {publicationSchedule
                  ? publicationSchedule.enabled
                    ? tr(
                        "自动发表核验：已开启",
                        "Automatic publication verification: enabled",
                      )
                    : tr(
                        "自动发表核验：已关闭",
                        "Automatic publication verification: disabled",
                      )
                  : publications
                    ? tr(
                        "自动发表核验设置暂不可用",
                        "Automatic verification settings unavailable",
                      )
                    : tr(
                        "读取自动发表核验设置…",
                        "Loading automatic verification settings…",
                      )}
              </strong>
              {publications?.running && (
                <span className="automation-running">
                  {tr(
                    "当前核验批次正在执行",
                    "Current verification batch is running",
                  )}
                </span>
              )}
            </p>
            <button
              className="button secondary automation-toggle"
              type="button"
              disabled={!!busy || !publicationSchedule}
              aria-pressed={publicationSchedule?.enabled ?? false}
              aria-describedby={publicationScheduleHelpId}
              onClick={() => void perform("publication-toggle")}
            >
              {busy === "publication-toggle"
                ? publicationSchedule?.enabled
                  ? tr("正在关闭…", "Disabling…")
                  : tr("正在开启…", "Enabling…")
                : publicationSchedule?.enabled
                  ? tr("关闭自动发表核验", "Disable automatic verification")
                  : tr("开启自动发表核验", "Enable automatic verification")}
            </button>
          </div>
          <dl className="automation-times">
            <div>
              <dt>
                {tr("下次自动核验最早时间", "Next automatic eligibility")}
              </dt>
              <dd>
                {publicationSchedule?.enabled
                  ? publicationSchedule.next_check_at
                    ? stamp(publicationSchedule.next_check_at)
                    : tr("暂无到期记录", "No records due")
                  : tr("未安排", "Not scheduled")}
              </dd>
            </div>
          </dl>
          <div className="automation-settings publication-interval-actions">
            <label className="automation-interval">
              {tr(
                "未解决记录复查间隔（天）",
                "Unresolved retry interval (days)",
              )}
              <input
                type="number"
                min={1}
                max={365}
                step={1}
                value={publicationRetryDays}
                disabled={!!busy || !publicationSchedule}
                aria-invalid={!!publicationIntervalError}
                aria-describedby={`${publicationScheduleHelpId}${publicationIntervalError ? ` ${publicationIntervalErrorId}` : ""}`}
                onChange={(event) => {
                  publicationRetryDirty.current = true;
                  setPublicationRetryDays(event.target.value);
                  setPublicationIntervalError("");
                }}
              />
            </label>
            <button
              className="button secondary"
              type="button"
              disabled={!!busy || !publicationSchedule}
              onClick={() => void perform("publication-save")}
            >
              {busy === "publication-save"
                ? tr("保存中…", "Saving…")
                : tr("保存复查间隔", "Save retry interval")}
            </button>
          </div>
          {publicationIntervalError && (
            <p
              className="source-message"
              role="alert"
              id={publicationIntervalErrorId}
            >
              {publicationIntervalError}
            </p>
          )}
          <p className="ingestion-help" id={publicationScheduleHelpId}>
            {tr(
              `此设置检查已入库预印本的会议／期刊发表信息，与论文采集开关、arXiv增量频率和网络重试分别控制。未检查记录每批至多25篇，与是否打开阅读无关。未关联、候选待核对或查询出错的记录每${publicationSchedule?.retry_interval_days ?? 7}天复查，已可靠关联的记录每30天复查；来源冷却仍可能顺延请求。`,
              `This checks conference or journal publication information for existing preprints, independently of paper collection, arXiv increments and network retries. Previously unchecked records are processed in batches of up to 25 whether or not they have been opened. Unresolved records, review candidates and query failures are rechecked every ${publicationSchedule?.retry_interval_days ?? 7} days; reliable links are rechecked every 30 days. Provider cooldowns may defer requests further.`,
            )}
          </p>
          <p className="ingestion-help">
            {tr(
              "开关立即生效，保留采集设置和未保存草稿；保存复查间隔只更新天数。关闭自动核验后仍可手动补全，手动操作也遵守每篇论文的复查时间和来源冷却。自动核验需要后端容器持续运行，到期后分批执行。",
              "The switch applies immediately and preserves collection settings and unsaved drafts. Saving the interval changes only the number of days. Manual backfill remains available when automatic verification is off and respects per-paper retry times and provider cooldowns. Automatic verification requires the backend container to remain running and processes due records in batches.",
            )}
          </p>
        </div>
        <p className="ingestion-help">
          {tr(
            "对已有论文查询书目来源，核对标识、题名与作者后关联会议／期刊和发表年份。每次处理至多25篇待检查记录，未查到不代表未发表；歧义保留待核对。",
            "Queries bibliographic sources for existing papers and checks identifiers, titles and authors before linking venue/journal and publication year. Up to 25 eligible records per run; no match does not mean unpublished, and ambiguous matches require review.",
          )}
        </p>
        {publications && (
          <PublicationDiagnostics status={publications} stamp={stamp} />
        )}
        <button
          className="button secondary"
          type="button"
          disabled={
            !!busy ||
            !publications ||
            publications.running ||
            publications.eligible_ready === 0
          }
          onClick={() => void perform("publications")}
        >
          {publications?.running || busy === "publications"
            ? tr("补全中…", "Backfilling…")
            : publications?.eligible_ready === 0
              ? (publications.eligible_blocked || 0) > 0
                ? tr("等待书目来源恢复", "Waiting for bibliographic providers")
                : tr("暂无到期论文", "No papers currently due")
              : tr("补全一批现有论文", "Backfill a batch of existing papers")}
        </button>
      </div>
      {loadError && (
        <p className="source-message" role="alert">
          {tr(
            "部分自动采集状态暂不可用。",
            "Some automation status is unavailable.",
          )}{" "}
          <button
            className="text-button"
            type="button"
            onClick={() => void read()}
          >
            {tr("重试", "Retry")}
          </button>
        </p>
      )}
      {error && (
        <p className="source-message" role="alert">
          {error}{" "}
          <button
            className="text-button"
            type="button"
            disabled={!!busy}
            onClick={() => void read()}
          >
            {tr("刷新状态", "Refresh status")}
          </button>
        </p>
      )}
      {message && (
        <p className="source-message" role="status">
          {message}
        </p>
      )}
    </section>
  );
}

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
  const presets = topics.filter((topic) => topic.acquisition_preset);
  const selectedPresets = presets.filter((topic) =>
    config.research_topics?.includes(topic.id),
  );
  const presetKeywords = [
    ...new Set(
      selectedPresets.flatMap(
        (topic) => topic.acquisition_preset?.keywords || [],
      ),
    ),
  ];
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
      archived: ["已归档（开发样本）", "Archived (development sample)"],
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
        ["抓取", "Fetched", stats.fetched],
        ["新增", "New", stats.inserted],
        ["更新", "Updated", stats.updated],
        ["未变化", "Unchanged", stats.unchanged],
        ["旧版跳过", "Older skipped", stats.older_skipped],
        ["过滤", "Filtered", stats.filtered],
        ["无效", "Invalid", stats.invalid],
        ["缺少摘要", "Missing abstract", stats.missing_abstract],
        ["批次", "Batches", stats.pages],
        ["失败事件", "Failures", stats.failed],
        ["因新增上限暂缓", "Deferred by new-paper limit", stats.deferred ?? 0],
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
          className="source-disclosure"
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
            <p>
              {tr(
                "管理论文来源、采集范围和运行记录。",
                "Manage paper sources, collection scope and activity.",
              )}
            </p>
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
                    className="source-refresh"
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
                  <p className="ingestion-help">
                    {job.status === "archived"
                      ? tr(
                          "该任务已归档，不能继续；以下是归档前的历史累计统计。当前保留的论文数量以上方“已入库”为准。",
                          "This job is archived and cannot resume. The counters below are historical totals from before archival; use the headline count for papers currently retained.",
                        )
                      : tr(
                          "任务计数记录执行时的累计结果，不等于当前库内论文数量；当前数量以上方“已入库”为准。",
                          "Job counters describe cumulative execution results, not the current catalog size. Use the headline count for papers currently retained.",
                        )}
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
              <p className="collection-budget-note">
                {tr(
                  "预算限制每个来源本轮检查的候选数量。继续任务会读取后续候选；目前未设置每日总配额。高引用、Best Paper 与 Oral 筛选待完善。",
                  "The budget limits candidates checked per source in one round. Resuming reads subsequent candidates; no daily total quota is configured. Citation, Best Paper and Oral filters are not available yet.",
                )}
              </p>
              {admin && (
                <form
                  className="ingestion-form"
                  onSubmit={(event) => {
                    event.preventDefault();
                    void update(false, true);
                  }}
                >
                  <h2>{tr("配置采集范围", "Collection scope")}</h2>
                  <p className="ingestion-help">
                    {tr(
                      "所有选中的来源共用下方研究方向、日期和采集预算，平台类别由程序自动映射。任务运行时仍可编辑下一轮草稿；手动开始或保存定时设置后生效。",
                      "All selected sources share the directions, dates and collection budget below; platform categories are mapped automatically. Edit the next scope while a job runs, then start it manually or save it to the schedule.",
                    )}
                  </p>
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
                      <p className="ingestion-help">
                        {tr(
                          "多个方向按任一匹配，所有选中来源都遵守这些方向；手动包含词和排除词作为额外条件。选择方向不会改变来源勾选。",
                          "Directions match any and apply to every selected source. Manual include and exclude terms are additional conditions. Choosing directions does not change source selection.",
                        )}
                      </p>
                      {presetKeywords.length > 0 && (
                        <p className="ingestion-preset-keywords">
                          {tr("主题词示例", "Example direction terms")}:{" "}
                          {presetKeywords.join(", ")}
                        </p>
                      )}
                      <p className="ingestion-help">
                        {tr(
                          "方向是应用内分类，按题名、摘要和标签匹配，并映射到支持检索的平台查询。各平台分页保存进度；固定论文集来源扫描已注册届次的指定目录，完成后复查变化，不代表覆盖所有年份。OpenReview按研究方向通过官方API检索明确接收／发表的记录，覆盖受查询和候选预算限制。",
                          "Directions are application categories matched against titles, abstracts and tags, and mapped to platform queries where supported. Paging saves progress. Fixed proceedings sources scan selected catalogs for registered editions and recheck for changes, without covering all years. OpenReview retrieves explicitly accepted or published records by research direction through its official API; coverage is bounded by the queries and candidate budget.",
                        )}
                      </p>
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
                      {tr("每来源每页候选条数", "Candidates per source page")}
                      <input
                        type="number"
                        min={1}
                        max={100}
                        required
                        value={config.page_size}
                        onChange={(e) =>
                          setConfig({
                            ...config,
                            page_size: Number(e.target.value),
                          })
                        }
                      />
                    </label>
                    <label>
                      {tr(
                        "每来源本轮最多页数",
                        "Page budget per source per run",
                      )}
                      <input
                        type="number"
                        min={1}
                        max={20}
                        required
                        value={config.max_pages}
                        onChange={(e) =>
                          setConfig({
                            ...config,
                            max_pages: Number(e.target.value),
                          })
                        }
                      />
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
                  <p className="ingestion-help">
                    {tr(
                      "默认回扫最近30天，完成后重叠回扫已保存的增量进度；AAAI首次增量会扫描所选论文集。arXiv按更新／首投日期；Crossref按出版方登记更新／发表日期，IEEE增量按入库日、历史按发表年份粗筛；固定论文集目录按已注册届次的快照扫描，不受日期窗限制。OpenReview按研究方向检索官方接收／发表记录。每页条数和页数是候选预算，过滤或重复后新增数可能较少。",
                      "The default lookback is 30 days, with overlap after completed increments; the first AAAI increment scans the selected proceedings. arXiv uses update/submission dates; Crossref uses publisher-update/publication dates. IEEE increments use insertion dates; backfill uses a coarse publication-year range. Fixed proceedings scan registered-edition snapshots without date filtering. OpenReview searches official accepted/published records by research direction. Page sizes and budgets count candidates, not guaranteed new records.",
                    )}
                  </p>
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
