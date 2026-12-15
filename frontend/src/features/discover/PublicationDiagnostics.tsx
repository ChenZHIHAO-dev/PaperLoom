import type { PublicationBackfillStatus } from "../../shared/types";
import { usePreferences } from "../settings/preferences";

export function PublicationDiagnostics({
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
  const cooling = status.providers?.filter((provider) => provider.status === "cooldown").length || 0;
  const paused = status.providers?.filter((provider) => provider.status === "blocked").length || 0;
  return (
    <div className="publication-diagnostics">
      <p className="publication-record-summary">{tr(
        `预印本 ${status.total} · 已关联 ${status.linked} · 未关联 ${status.pending} · 检查记录 ${status.checked}`,
        `Preprints ${status.total} · linked ${status.linked} · unlinked ${status.pending} · checked ${status.checked}`,
      )}</p>
      {status.lookup_outcomes && <div className="publication-lookup-counts">
        <h4>{tr("最近查询（每篇一次）", "Latest query (one per paper)")}</h4>
        <dl className="publication-batch-counts">{lookupCounts.map(([zh, en, count]) => <div key={en}><dt>{tr(zh, en)}</dt><dd>{count}</dd></div>)}</dl>
      </div>}
      <dl className="publication-status-line">
        <div><dt>{tr("最近执行", "Last run")}</dt><dd>{stamp(status.last_run_at)}</dd></div>
        {(status.eligible_ready !== undefined || status.eligible !== undefined) && <div><dt>{tr("到期待检查", "Due and ready")}</dt><dd>{status.eligible_ready ?? status.eligible}</dd></div>}
        {!!status.eligible_blocked && <div><dt>{tr("等待来源恢复", "Waiting for providers")}</dt><dd>{status.eligible_blocked}</dd></div>}
      </dl>
      {blocked && <p className="publication-retry-note" role="status">{tr(
        `${status.eligible_blocked || 0} 篇等待书目来源恢复，当前没有可检查论文。`,
        `${status.eligible_blocked || 0} papers are waiting for bibliographic providers; none are currently ready.`,
      )}</p>}
      {stats && <details className="publication-batch-details">
        <summary>{tr("最近一批", "Latest batch")} · {tr(`检查 ${stats.checked ?? 0} 篇`, `${stats.checked ?? 0} papers checked`)}</summary>
        <dl className="publication-batch-counts">{batchCounts.map(([zh, en, count]) => count !== undefined && <div key={en}><dt>{tr(zh, en)}</dt><dd>{count}</dd></div>)}</dl>
        {!!stats.errors && <p className="ingestion-help">{tr(`来源异常 ${stats.errors} 篇（与本批结果重叠）`, `${stats.errors} papers had provider issues (overlapping the batch results)`)}</p>}
        {!!stats.skipped && <p className="ingestion-help">{tr(`本批跳过 ${stats.skipped} 篇`, `${stats.skipped} papers skipped in this batch`)}</p>}
      </details>}
      {!!status.providers?.length && <details className="publication-provider-details">
        <summary><span>{tr("书目来源明细", "Provider details")}</span><span className="publication-provider-summary">{tr(`${status.providers.length} 个来源 · 冷却 ${cooling} · 暂停 ${paused}`, `${status.providers.length} providers · cooldown ${cooling} · paused ${paused}`)}</span></summary>
        <ul className="publication-provider-list">{status.providers.map((provider) => <li key={provider.id}>
          <div className="publication-provider-heading"><strong>{provider.name}</strong><span>{provider.status === "ready" ? tr("可查询", "Ready") : provider.status === "cooldown" ? tr("冷却等待", "Cooldown") : tr("暂停查询", "Paused")}</span></div>
          <p>{tr("最近结果", "Latest result")}: {outcomeLabel(provider.last_outcome)}</p>
          {(provider.error_code || provider.status !== "ready") && <p>{issueText(provider.error_code, provider.message)}</p>}
          {provider.retry_at ? <p>{tr("可重试时间", "Retry from")}: {stamp(provider.retry_at)}</p> : (provider.cooldown_seconds || 0) > 0 && <p>{tr(`约 ${Math.ceil(provider.cooldown_seconds! / 60)} 分钟后可重试。`, `Retry in about ${Math.ceil(provider.cooldown_seconds! / 60)} minutes.`)}</p>}
          {provider.requests !== undefined && <p className="publication-provider-counts">{tr(
            `请求 ${provider.requests} · 成功 ${provider.successes || 0}（无匹配 ${provider.no_matches || 0}）· 失败 ${provider.failures || 0} · 暂缓 ${provider.skipped || 0}`,
            `Requests ${provider.requests} · successes ${provider.successes || 0} (no match ${provider.no_matches || 0}) · failures ${provider.failures || 0} · deferred ${provider.skipped || 0}`,
          )}</p>}
        </li>)}</ul>
      </details>}
      {status.last_error && <p className="source-message" role="alert">{issueText(null, status.last_error)}</p>}
    </div>
  );
}
