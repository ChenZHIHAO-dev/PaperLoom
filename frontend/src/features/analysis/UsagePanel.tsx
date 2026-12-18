import { useState } from "react";
import { usePreferences } from "../settings/preferences";
import { numberLabel } from "./copy";
import type { ManagementOverview, UsageScope, UsageAmounts, UsageSnapshot } from "./types";

function knownAmount(value: number, row: UsageAmounts, locale: string) {
  return value === 0 && row.requests > 0 && row.usage_known_requests === 0 ? "—" : numberLabel(value, locale);
}

export function UsagePanel({ usage, budget, scope, onScope, dateFrom, dateTo, onRange }: {
  usage: UsageSnapshot | null;
  budget: ManagementOverview["budget"] | null;
  scope: UsageScope;
  onScope: (value: UsageScope) => void;
  dateFrom: string;
  dateTo: string;
  onRange: (from: string, to: string) => void;
}) {
  const { locale, tr } = usePreferences();
  const [from, setFrom] = useState(dateFrom);
  const [to, setTo] = useState(dateTo);
  const [error, setError] = useState("");
  function apply(event: React.FormEvent) {
    event.preventDefault();
    if (from && to && from > to) {
      setError(tr("开始日期不能晚于结束日期。", "The start date cannot be after the end date."));
      return;
    }
    setError("");
    onRange(from, to);
  }
  const columns = [tr("请求次数", "Requests"), tr("输入 token", "Input tokens"), tr("输出 token", "Output tokens"), tr("合计 token", "Total tokens"), tr("用量未知请求", "Unknown usage")];
  function cells(row: UsageAmounts) {
    return <><td>{numberLabel(row.requests, locale)}</td><td>{knownAmount(row.input_tokens, row, locale)}</td><td>{knownAmount(row.output_tokens, row, locale)}</td><td>{knownAmount(row.total_tokens, row, locale)}</td><td>{numberLabel(row.usage_unknown_requests, locale)}</td></>;
  }
  return (
    <div className="analysis-usage-panel">
      <div className="analysis-section-heading"><div><h3>{tr("我的 token 用量", "My token usage")}</h3><p>{tr("汇总当前选定任务类型的已记录请求和 token，不包含其他用户。", "Recorded requests and tokens for the selected task type; other users are excluded.")}</p></div></div>
      {budget && <p className="analysis-help analysis-current-budget">{tr(`额度日 ${budget.day}（UTC）：今日已占用 ${numberLabel(budget.used, locale)} / ${numberLabel(budget.limit, locale)}，未发送预留 ${numberLabel(budget.reserved, locale)}，进行中 ${numberLabel(budget.in_flight, locale)}。每日北京时间08:00重置。`, `Allowance day ${budget.day} (UTC): used or reserved ${numberLabel(budget.used, locale)} / ${numberLabel(budget.limit, locale)}; reserved, not sent ${numberLabel(budget.reserved, locale)}; in flight ${numberLabel(budget.in_flight, locale)}. Resets at 00:00 UTC / 08:00 Beijing time.`)}</p>}
      <label className="analysis-field analysis-usage-scope"><span>{tr("请求类型", "Request type")}</span><select value={scope} onChange={(event) => onScope(event.target.value as UsageScope)}><option value="all">{tr("全部个人请求", "All my requests")}</option><option value="personal">{tr("全文优先分析", "Full-text first")}</option><option value="private">{tr("历史私人任务", "Legacy private")}</option><option value="chat">{tr("AI 对话", "AI chat")}</option><option value="translation">{tr("论文翻译", "Paper translation")}</option></select></label>
      <form className="analysis-usage-range" onSubmit={apply}>
        <label className="analysis-field"><span>{tr("开始日期（UTC）", "From (UTC)")}</span><input type="date" value={from} max={to || undefined} onChange={(event) => setFrom(event.target.value)} /></label>
        <label className="analysis-field"><span>{tr("结束日期（UTC）", "Through (UTC)")}</span><input type="date" value={to} min={from || undefined} onChange={(event) => setTo(event.target.value)} /></label>
        <div className="analysis-actions"><button className="button secondary" type="submit">{tr("查看统计", "View usage")}</button><button className="analysis-text-button" type="button" onClick={() => { setFrom(""); setTo(""); setError(""); onRange("", ""); }}>{tr("全部时间", "All time")}</button></div>
      </form>
      {error && <p className="analysis-error" role="alert">{error}</p>}
      {!usage ? <p className="analysis-help" role="status">{tr("正在读取用量…", "Loading usage…")}</p> : <>
        <div className="analysis-stat-grid">
          <div><span>{tr("实际请求", "Actual requests")}</span><strong>{numberLabel(usage.requests, locale)}</strong></div>
          <div><span>{tr("输入 token", "Input tokens")}</span><strong>{knownAmount(usage.input_tokens, usage, locale)}</strong></div>
          <div><span>{tr("输出 token", "Output tokens")}</span><strong>{knownAmount(usage.output_tokens, usage, locale)}</strong></div>
          <div><span>{tr("合计 token", "Total tokens")}</span><strong>{knownAmount(usage.total_tokens, usage, locale)}</strong></div>
        </div>
        <p className="analysis-help">{tr(`${numberLabel(usage.usage_known_requests, locale)} 次有用量记录，${numberLabel(usage.usage_unknown_requests, locale)} 次用量未知；另有 ${numberLabel(usage.reserved_requests, locale)} 次尚未发送的预留。`, `${numberLabel(usage.usage_known_requests, locale)} requests have usage records and ${numberLabel(usage.usage_unknown_requests, locale)} have unknown usage; ${numberLabel(usage.reserved_requests, locale)} requests are reserved but not sent.`)}</p>
        <p className="analysis-help">{tr("token 合计只累计服务商已返回的用量，未知不计作零。实际费用以服务商账单为准。", "Token totals include only usage reported by the provider; unknown usage is not treated as zero. The provider's bill determines the actual charge.")}</p>
        <h4>{tr("按日期", "By day")}</h4>
        {usage.daily.length ? <div className="analysis-table-wrap"><table className="analysis-usage-table"><caption className="sr-only">{tr("按UTC日期的请求与token用量", "Requests and tokens by UTC day")}</caption><thead><tr><th>{tr("日期（UTC）", "Day (UTC)")}</th>{columns.map((column) => <th key={column}>{column}</th>)}</tr></thead><tbody>{usage.daily.map((row) => <tr key={row.day}><th scope="row">{row.day}</th>{cells(row)}</tr>)}</tbody></table></div> : <p className="analysis-help">{tr("所选范围暂无请求记录。", "No requests are recorded in this range.")}</p>}
        <h4>{tr("按模型", "By model")}</h4>
        {usage.models.length ? <div className="analysis-table-wrap"><table className="analysis-usage-table"><caption className="sr-only">{tr("按模型的请求与token用量", "Requests and tokens by model")}</caption><thead><tr><th>{tr("模型", "Model")}</th>{columns.map((column) => <th key={column}>{column}</th>)}</tr></thead><tbody>{usage.models.map((row, index) => <tr key={`${row.model}:${index}`}><th scope="row">{row.model || tr("未记录模型", "Model not recorded")}</th>{cells(row)}</tr>)}</tbody></table></div> : <p className="analysis-help">{tr("暂无模型用量记录。", "No model usage is recorded.")}</p>}
      </>}
    </div>
  );
}
