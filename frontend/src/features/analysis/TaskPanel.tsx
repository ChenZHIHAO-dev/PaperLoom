import { useId, useState } from "react";
import { ChevronLeft, ChevronRight, ExternalLink, ListFilter, Plus, RefreshCw, Search, X } from "lucide-react";
import { usePreferences } from "../settings/preferences";
import { dateLabel, numberLabel, scopeLabel, stageLabel, statusLabel } from "./copy";
import type { ManagedTask, TaskFilters, TaskGroup, TaskGroups, TaskListScope, TaskPage } from "./types";

export const emptyTaskFilters: TaskFilters = { q: "", date_from: "", date_to: "" };

export function TaskPanel({ scope, filters, group, groups, tasks, loading, onScope, onFilters, onGroup, onPage, onInspect, onAction, onCreate }: {
  scope: TaskListScope;
  filters: TaskFilters;
  group: TaskGroup;
  groups: TaskGroups | null;
  tasks: TaskPage | null;
  loading: boolean;
  onScope: (value: TaskListScope) => void;
  onFilters: (value: TaskFilters) => void;
  onGroup: (value: TaskGroup) => void;
  onPage: (offset: number) => void;
  onInspect: (task: ManagedTask) => void;
  onAction: (task: ManagedTask, action: "regenerate" | "cancel") => void;
  onCreate: () => void;
}) {
  const { locale, tr } = usePreferences();
  const groupId = useId();
  const groupLabels = [["active", tr("进行中", "In progress")], ["success", tr("成功", "Succeeded")], ["failed", tr("失败", "Failed")], ["other", tr("已取消及其他", "Cancelled / other")]] as const;
  const [draft, setDraft] = useState(filters);
  const [error, setError] = useState("");
  function apply(event: React.FormEvent) {
    event.preventDefault();
    if (draft.date_from && draft.date_to && draft.date_from > draft.date_to) {
      setError(tr("开始日期不能晚于结束日期。", "The start date cannot be after the end date."));
      return;
    }
    setError("");
    onFilters({ ...draft, q: draft.q.trim() });
  }
  return (
    <div className="analysis-task-panel">
      <div className="analysis-section-heading">
        <div><h3>{tr("我的分析任务", "My analysis tasks")}</h3><p>{tr("新生成的解读仅本人可读，历史公共解读保留原可见性。关闭页面不会中止已开始的请求。", "New readings are private to your account; legacy public readings retain their visibility. Closing this page does not stop a started request.")}</p></div>
        <button className="button primary" type="button" onClick={onCreate}><Plus size={16} aria-hidden="true" />{tr("新建单篇分析", "Analyze a paper")}</button>
      </div>
      <div className="analysis-task-groups" role="tablist" aria-label={tr("按结果查看任务", "Tasks by outcome")} onKeyDown={(event) => {
        if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
        const index = groupLabels.findIndex(([key]) => key === group);
        const next = event.key === "Home" ? 0 : event.key === "End" ? groupLabels.length - 1 : (index + (event.key === "ArrowRight" ? 1 : -1) + groupLabels.length) % groupLabels.length;
        event.preventDefault();
        onGroup(groupLabels[next][0]);
        document.getElementById(`${groupId}-${groupLabels[next][0]}`)?.focus();
      }}>{groupLabels.map(([key, label]) => <button key={key} id={`${groupId}-${key}`} type="button" role="tab" aria-selected={group === key} tabIndex={group === key ? 0 : -1} aria-controls={`${groupId}-panel`} onClick={() => onGroup(key)}><span>{label}</span><strong>{numberLabel(groups?.[key], locale)}</strong></button>)}</div>
      <div role="tabpanel" id={`${groupId}-panel`} aria-labelledby={`${groupId}-${group}`}>
      <form className="analysis-task-filters" onSubmit={apply}>
        <label className="analysis-field analysis-task-search"><span>{tr("搜索论文或任务", "Search papers or tasks")}</span><input type="search" value={draft.q} maxLength={200} placeholder={tr("题名、论文 ID 或任务 ID", "Title, paper ID or task ID")} onChange={(event) => setDraft({ ...draft, q: event.target.value })} /></label>
        <label className="analysis-field"><span>{tr("任务类型", "Task type")}</span><select value={scope} onChange={(event) => onScope(event.target.value as TaskListScope)}><option value="all">{tr("全部个人任务", "All my tasks")}</option><option value="personal">{tr("全文优先分析", "Full-text first")}</option><option value="private">{tr("历史私人任务", "Legacy private")}</option></select></label>
        <label className="analysis-field"><span>{tr("创建日期从（UTC）", "Created from (UTC)")}</span><input type="date" value={draft.date_from} max={draft.date_to || undefined} onChange={(event) => setDraft({ ...draft, date_from: event.target.value })} /></label>
        <label className="analysis-field"><span>{tr("创建日期至（UTC）", "Created through (UTC)")}</span><input type="date" value={draft.date_to} min={draft.date_from || undefined} onChange={(event) => setDraft({ ...draft, date_to: event.target.value })} /></label>
        <div className="analysis-actions analysis-filter-actions"><button className="button secondary" type="submit"><Search size={16} aria-hidden="true" />{tr("应用筛选", "Apply filters")}</button><button className="analysis-text-button" type="button" onClick={() => { setDraft(emptyTaskFilters); setError(""); onFilters(emptyTaskFilters); onScope("all"); }}>{tr("重置", "Reset")}</button></div>
      </form>
      {error && <p className="analysis-error" role="alert">{error}</p>}
      <div className="analysis-list-summary" role="status"><span><ListFilter size={15} aria-hidden="true" />{tasks ? tr(`共 ${numberLabel(tasks.total, locale)} 个任务`, tasks.total === 1 ? "1 task" : `${numberLabel(tasks.total, locale)} tasks`) : tr("正在读取任务…", "Loading tasks…")}</span>{loading && tasks && <span>{tr("正在刷新…", "Refreshing…")}</span>}</div>
      {tasks && tasks.items.length === 0 && <div className="analysis-empty"><h4>{tr("没有符合条件的任务", "No matching tasks")}</h4><p>{tr("调整筛选条件，或选择一篇已入库论文创建分析。", "Adjust the filters or select an indexed paper to create an analysis.")}</p></div>}
      {tasks && tasks.items.length > 0 && <ol className="analysis-task-list" data-task-group={group}>{tasks.items.map((task) => (
        <li className="analysis-task-card" key={`${task.scope}:${task.id}`} data-task-id={task.id} data-task-scope={task.scope}>
          <div className="analysis-task-card-main">
            <div className="analysis-task-heading"><button className="analysis-task-title" type="button" onClick={() => onInspect(task)}>{task.title || task.paper_id}</button><span className={`analysis-status-pill analysis-state-${task.status}`}>{statusLabel(task.status, tr)}</span></div>
            <p className="analysis-task-subtitle"><span>{task.model || tr("模型未记录", "Model not recorded")}</span><span>{scopeLabel(task.material_scope, tr)}</span>{task.scope === "private" && <span>{tr("历史私人任务", "Legacy private task")}</span>}{task.visibility === "shared" && <span>{tr("历史公共解读", "Legacy public reading")}</span>}</p>
            <p className="analysis-task-time"><time dateTime={task.created_at}>{dateLabel(task.created_at, locale)}</time>{stageLabel(task.stage, tr) && <span>{stageLabel(task.stage, tr)}</span>}<span>{task.usage_known ? `${numberLabel(task.total_tokens, locale)} tokens` : tr("用量未报告", "Usage not reported")}</span></p>
          </div>
          <div className="analysis-task-card-actions">
            {task.status === "completed" && <a className="button secondary" href={`/?paper=${encodeURIComponent(task.paper_id)}`} target="_blank" rel="noreferrer"><ExternalLink size={14} aria-hidden="true" />{task.scope === "personal" ? tr("查看解读", "View reading") : tr("查看论文", "View paper")}</a>}
            <button className="analysis-text-button" type="button" onClick={() => onInspect(task)}>{tr("查看详情", "Details")}</button>
            {task.can_regenerate && <button className="button secondary" type="button" onClick={() => onAction(task, "regenerate")}><RefreshCw size={14} aria-hidden="true" />{tr("重新生成", "Regenerate")}</button>}
            {task.can_cancel && <button className="button secondary" type="button" onClick={() => onAction(task, "cancel")}><X size={14} aria-hidden="true" />{tr("取消待执行", "Cancel pending")}</button>}
          </div>
        </li>
      ))}</ol>}
      {tasks && tasks.total > 0 && <nav className="analysis-pagination" aria-label={tr("分析任务分页", "Analysis task pagination")}><p>{tr(`显示 ${tasks.offset + 1}–${tasks.offset + tasks.items.length} / ${tasks.total}`, `${tasks.offset + 1}–${tasks.offset + tasks.items.length} of ${tasks.total}`)}</p><div><button className="button secondary" type="button" disabled={tasks.offset === 0 || loading} onClick={() => onPage(Math.max(0, tasks.offset - tasks.limit))}><ChevronLeft size={16} aria-hidden="true" />{tr("上一页", "Previous")}</button><button className="button secondary" type="button" disabled={!tasks.has_more || loading} onClick={() => onPage(tasks.next_offset ?? tasks.offset + tasks.limit)}>{tr("下一页", "Next")}<ChevronRight size={16} aria-hidden="true" /></button></div></nav>}
      </div>
    </div>
  );
}
