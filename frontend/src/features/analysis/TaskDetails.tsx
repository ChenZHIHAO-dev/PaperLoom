import { ExternalLink } from "lucide-react";
import { usePreferences } from "../settings/preferences";
import { dateLabel, numberLabel, reasonLabel, scopeLabel, stageLabel, statusLabel } from "./copy";
import type { ManagedTaskDetail } from "./types";

export function TaskDetails({ task }: { task: ManagedTaskDetail }) {
  const { locale, tr } = usePreferences();
  return (
    <div className="analysis-task-details">
      <h3>{task.title || task.paper_id}</h3>
      <dl className="analysis-detail-grid">
        <div><dt>{tr("状态", "State")}</dt><dd>{statusLabel(task.status, tr)}{stageLabel(task.stage, tr) && ` · ${stageLabel(task.stage, tr)}`}</dd></div>
        <div><dt>{tr("模型", "Model")}</dt><dd>{task.model || "—"}</dd></div>
        <div><dt>{tr("解读可见性", "Reading visibility")}</dt><dd>{task.visibility === "shared" ? tr("历史公共解读", "Legacy public reading") : tr("仅本人", "Only me")}</dd></div>
        <div><dt>{tr("材料范围", "Material scope")}</dt><dd>{scopeLabel(task.material_scope, tr)}{task.source_format && ` · ${task.source_format.toUpperCase()}`}</dd></div>
        <div><dt>{tr("创建时间", "Created")}</dt><dd>{dateLabel(task.created_at, locale)}</dd></div>
        <div><dt>{tr("更新时间", "Updated")}</dt><dd>{dateLabel(task.updated_at, locale)}</dd></div>
        <div><dt>{tr("任务 ID", "Task ID")}</dt><dd><code>{task.id}</code></dd></div>
        {task.parent_job_id && <div className="analysis-detail-wide"><dt>{tr("关联原任务", "Previous task")}</dt><dd><code>{task.parent_job_id}</code></dd></div>}
      </dl>
      {task.error_code && <p className="analysis-notice">{reasonLabel(task.error_code, tr)}</p>}
      <a className="analysis-paper-link" href={`/?paper=${encodeURIComponent(task.paper_id)}`} target="_blank" rel="noreferrer">{tr("打开论文", "Open paper")}<ExternalLink size={14} aria-hidden="true" /></a>
      <h4>{tr("模型请求记录", "Model request records")}</h4>
      {task.attempts.length ? <div className="analysis-table-wrap"><table className="analysis-usage-table"><caption className="sr-only">{tr("本任务的模型请求及已记录 token", "Model requests and reported tokens for this task")}</caption><thead><tr><th>{tr("请求", "Request")}</th><th>{tr("状态", "State")}</th><th>{tr("输入", "Input")}</th><th>{tr("输出", "Output")}</th><th>{tr("合计", "Total")}</th></tr></thead><tbody>{task.attempts.map((attempt, index) => <tr key={`${attempt.index}:${index}`}><th scope="row">{attempt.index + 1}</th><td>{statusLabel(attempt.status, tr)}</td><td>{numberLabel(attempt.input_tokens, locale)}</td><td>{numberLabel(attempt.output_tokens, locale)}</td><td>{numberLabel(attempt.total_tokens, locale)}{!attempt.usage_known && <span className="analysis-cell-note">{tr("用量未完整报告", "Usage not fully reported")}</span>}</td></tr>)}</tbody></table></div> : <p className="analysis-help">{tr("尚无模型请求记录。", "No model request is recorded yet.")}</p>}
      <p className="analysis-help">{tr("未报告的用量以“—”显示。失败或中断的已发请求可能计费，历史记录会保留。", "Unreported usage is shown as “—”. Sent requests that fail or are interrupted may be billed; their records are retained.")}</p>
    </div>
  );
}
