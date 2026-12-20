import { useCallback, useEffect, useId, useRef, useState } from "react";
import { BarChart3, ListTodo, Settings2, SlidersHorizontal, ToggleLeft, ToggleRight } from "lucide-react";
import { ApiError } from "../../shared/api";
import { Dialog } from "../../shared/Dialog";
import { usePreferences } from "../settings/preferences";
import { ActionDialog } from "./ActionDialog";
import { ModelConfigForm, useModelConfigDraft } from "./ModelConfigForm";
import { PaperPicker } from "./PaperPicker";
import { emptyTaskFilters, TaskPanel } from "./TaskPanel";
import { TaskDetails } from "./TaskDetails";
import { UsagePanel } from "./UsagePanel";
import { readConfig, readOverview, readTask, readTasks, readUsage, setAutomation } from "./api";
import { managementError, numberLabel } from "./copy";
import { useManagementEvents, useManagementResource } from "./useManagementUpdates";
import type { ActionRequest, ActionResult, AvailablePaper, ConfigSnapshot, ManagedTask, TaskFilters, TaskGroup, TaskGroups, TaskListScope, UsageScope } from "./types";

type Panel = "tasks" | "config" | "usage";

function resultGroup(task: ManagedTask): TaskGroup {
  if (task.status === "completed") return "success";
  if (task.status === "failed" || task.status === "interrupted") return "failed";
  return task.status === "cancelled" || task.status === "superseded" ? "other" : "active";
}

export function ManagementSession({ onExpired, openModelConfig, onModelConfigClose }: {
  onExpired: () => void;
  openModelConfig?: boolean;
  onModelConfigClose?: () => void;
}) {
  const { locale, tr } = usePreferences();
  const helpId = useId();
  const { versions, connection, reconnect, initialFallback, sessionCheck } = useManagementEvents(onExpired);
  const initialVersion = initialFallback ? "initial" : null;
  const [panel, setPanel] = useState<Panel | null>(openModelConfig ? "config" : null);
  useEffect(() => { if (openModelConfig) setPanel("config"); }, [openModelConfig]);
  const [scope, setScope] = useState<TaskListScope>("all");
  const [group, setGroup] = useState<TaskGroup>("active");
  const [filters, setFilters] = useState<TaskFilters>(emptyTaskFilters);
  const [offset, setOffset] = useState(0);
  const [usageScope, setUsageScope] = useState<UsageScope>("all");
  const [usageFrom, setUsageFrom] = useState("");
  const [usageTo, setUsageTo] = useState("");
  const [groupCache, setGroupCache] = useState<{ key: string; counts: TaskGroups } | null>(null);
  const [revisionTransition, setRevisionTransition] = useState<{ from: number; to: number } | null>(null);
  const [configBusy, setConfigBusy] = useState(false);
  const [automationBusy, setAutomationBusy] = useState(false);
  const [automationPreview, setAutomationPreview] = useState<number | null>(null);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [action, setAction] = useState<ActionRequest | null>(null);
  const [detailTarget, setDetailTarget] = useState<ManagedTask | null>(null);
  const [message, setMessage] = useState<"enabled" | "disabled" | "created" | "cancelled" | "duplicate" | null>(null);
  const [error, setError] = useState<Error | null>(null);
  const automationPending = useRef<AbortController | null>(null);
  const actionAnchor = useRef<HTMLElement | null>(null);
  const taskDialog = useRef<HTMLDivElement>(null);
  useEffect(() => () => automationPending.current?.abort(), []);

  const overview = useManagementResource(true, versions?.overview ?? initialVersion, "", readOverview, onExpired);
  const config = useManagementResource(panel === "config", versions?.config ?? initialVersion, "", readConfig, onExpired);
  const filtersKey = JSON.stringify([scope, filters]);
  const taskQuery = JSON.stringify([scope, filters, group, offset]);
  const loadTasks = useCallback((signal: AbortSignal) => readTasks(scope, filters, group, offset, signal), [scope, filters, group, offset]);
  const tasks = useManagementResource(panel === "tasks", versions?.tasks ?? initialVersion, taskQuery, loadTasks, onExpired);
  const loadUsage = useCallback((signal: AbortSignal) => readUsage(usageScope, usageFrom, usageTo, signal), [usageScope, usageFrom, usageTo]);
  const usage = useManagementResource(panel === "usage", versions?.usage ?? initialVersion, JSON.stringify([usageScope, usageFrom, usageTo]), loadUsage, onExpired);
  const loadDetail = useCallback((signal: AbortSignal) => detailTarget ? readTask(detailTarget.scope, detailTarget.id, signal) : Promise.reject(new Error("missing_task")), [detailTarget]);
  const detail = useManagementResource(panel === "tasks" && !!detailTarget, versions?.tasks ?? initialVersion, JSON.stringify([detailTarget?.scope, detailTarget?.id]), loadDetail, onExpired);
  const [draft, setDraft] = useModelConfigDraft(config.value, revisionTransition);
  const checkSession = overview.invalidate;
  useEffect(() => { if (sessionCheck > 0) checkSession(); }, [sessionCheck, checkSession]);

  useEffect(() => {
    const page = tasks.value;
    if (!page) return;
    setGroupCache((previous) => previous?.key === filtersKey && JSON.stringify(previous.counts) === JSON.stringify(page.groups) ? previous : { key: filtersKey, counts: page.groups });
    if (offset > 0 && !page.items.length) setOffset(page.total > 0 ? Math.floor((page.total - 1) / page.limit) * page.limit : 0);
  }, [tasks.value, filtersKey, offset]);

  const closePanel = useCallback(() => {
    if (configBusy) return;
    setPanel(null);
    setPickerOpen(false);
    setAction(null);
    setDetailTarget(null);
    if (panel === "config") onModelConfigClose?.();
  }, [configBusy, panel, onModelConfigClose]);
  const closePicker = useCallback(() => setPickerOpen(false), []);
  const closeDetail = useCallback(() => setDetailTarget(null), []);
  const closeAutomation = useCallback(() => { if (!automationPending.current) setAutomationPreview(null); }, []);
  const restoreActionFocus = useCallback(() => {
    requestAnimationFrame(() => {
      const anchor = actionAnchor.current;
      if (anchor?.isConnected) anchor.focus();
      else taskDialog.current?.querySelector<HTMLElement>('[role="tab"][aria-selected="true"]')?.focus();
    });
  }, []);
  const closeAction = useCallback(() => { setAction(null); restoreActionFocus(); }, [restoreActionFocus]);

  async function changeAutomation(enabled: boolean, revision: number) {
    if (automationPending.current) return;
    const controller = new AbortController();
    automationPending.current = controller;
    setAutomationBusy(true);
    setError(null);
    setMessage(null);
    try {
      const value = await setAutomation(enabled, revision, controller.signal);
      if (controller.signal.aborted) return;
      if (config.value) config.accept(value);
      if (overview.value) overview.accept({ ...overview.value, budget: value.budget, automation: { enabled: value.config.enabled, ready: !!(value.config.api_base_url && value.config.model && value.config.has_api_key), revision: value.revision } });
      setRevisionTransition({ from: revision, to: value.revision });
      setMessage(enabled ? "enabled" : "disabled");
      overview.invalidate();
    } catch (failure) {
      if (controller.signal.aborted) return;
      if (failure instanceof ApiError && failure.status === 401) onExpired();
      else setError(failure instanceof ApiError ? new ApiError(failure.status, "") : new Error("request_failed"));
      overview.invalidate();
    } finally {
      automationPending.current = null;
      setAutomationBusy(false);
      setAutomationPreview(null);
    }
  }

  function configSaved(value: ConfigSnapshot) {
    config.accept(value);
    overview.invalidate();
  }
  function completedAction(value: ActionResult) {
    setAction(null);
    setScope(value.job.scope);
    setGroup(resultGroup(value.job));
    setFilters(emptyTaskFilters);
    setOffset(0);
    setPanel("tasks");
    setError(null);
    setMessage(value.duplicate ? "duplicate" : value.action === "cancel" ? "cancelled" : "created");
    overview.invalidate();
    tasks.invalidate();
    detail.invalidate();
    usage.invalidate();
    restoreActionFocus();
  }
  function openPicker() {
    actionAnchor.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setPickerOpen(true);
  }
  function choosePaper(paper: AvailablePaper) {
    setPickerOpen(false);
    setAction({ scope: "personal", action: "generate", paper_id: paper.id });
  }
  function openAction(task: ManagedTask, next: "regenerate" | "cancel") {
    actionAnchor.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setAction({ scope: task.scope, action: next, job_id: task.id });
  }
  const overviewValue = overview.value;
  const automation = overviewValue?.automation;
  const panelTitle = panel === "tasks" ? tr("任务列表", "Tasks") : panel === "config" ? tr("模型配置", "Model configuration") : tr("用量统计", "Usage");
  const groups = groupCache?.key === filtersKey ? groupCache.counts : scope === "all" && !filters.q && !filters.date_from && !filters.date_to ? overviewValue?.groups ?? null : null;
  const feedback = message === "enabled" ? tr("已开启我的自动分析。", "Your automatic analysis is enabled.")
    : message === "disabled" ? tr("已关闭自动创建任务，现有任务保留。", "Automatic task creation is disabled; existing tasks remain.")
    : message === "cancelled" ? tr("待执行任务已取消，原记录保留。", "The pending task was cancelled; its record was retained.")
    : message === "duplicate" ? tr("此操作已处理，未重复创建任务。", "This action was already processed; no duplicate task was created.")
    : message === "created" ? tr("分析任务已创建，请在任务列表查看进度。", "The analysis task was created. Follow its progress in Tasks.") : null;

  function readError(value: Error | null, retry: () => void) {
    return value && <div className="analysis-read-error"><p className="analysis-error" role="alert">{managementError(value, tr)}</p><button className="analysis-text-button" type="button" onClick={retry}>{tr("重新读取", "Retry loading")}</button></div>;
  }

  return (
    <div className="analysis-manager-body" data-analysis-manager="personal">
      <div className="analysis-overview-heading">
        <h2 className="analysis-overview-title"><SlidersHorizontal size={21} aria-hidden="true" />{tr("论文分析与任务", "Paper analysis and tasks")}</h2>
        <button className="button secondary analysis-automation-switch" type="button" role="switch" aria-checked={automation?.enabled ?? false}
          aria-describedby={!automation?.ready && !automation?.enabled ? `${helpId}-setup` : undefined}
          disabled={!automation || automationBusy || (!automation.enabled && !automation.ready)}
          onClick={() => automation && (automation.enabled ? void changeAutomation(false, automation.revision) : setAutomationPreview(automation.revision))}>
          {automation?.enabled ? <ToggleRight size={22} aria-hidden="true" /> : <ToggleLeft size={22} aria-hidden="true" />}
          {automationBusy ? tr("更新中…", "Updating…") : automation?.enabled ? tr("自动分析：已开启", "Automatic analysis: on") : tr("自动分析：已关闭", "Automatic analysis: off")}
        </button>
      </div>
      <div className="analysis-stat-grid analysis-overview-stats" aria-busy={!overviewValue && !overview.error}>
        <div><span>{tr("每日请求额度", "Daily request allowance")}</span><strong>{numberLabel(overviewValue?.budget.limit, locale)}</strong></div>
        <div><span>{tr("今日剩余额度", "Remaining allowance today")}</span><strong>{numberLabel(overviewValue?.budget.remaining, locale)}</strong></div>
        <div title={tr("UTC今日成功完成，按论文去重；缓存读取不计入。", "Completed successfully today in UTC, counting each paper once. Cache reads are excluded.")}><span>{tr("今日分析论文数", "Papers analyzed today")}</span><strong>{numberLabel(overviewValue?.today.analyzed_papers, locale)}</strong></div>
      </div>
      <div className="analysis-manager-links">
        <button className="button secondary" type="button" aria-haspopup="dialog" onClick={() => setPanel("tasks")}><ListTodo size={18} aria-hidden="true" />{tr("任务列表", "Tasks")}</button>
        <button className="button secondary" type="button" aria-label={tr("模型配置", "Model configuration")} aria-haspopup="dialog" onClick={() => setPanel("config")}><Settings2 size={18} aria-hidden="true" />{tr("模型配置", "Model API")}</button>
        <button className="button secondary" type="button" aria-haspopup="dialog" onClick={() => setPanel("usage")}><BarChart3 size={18} aria-hidden="true" />{tr("用量统计", "Usage")}</button>
      </div>
      {automation && !automation.ready && !automation.enabled && <p className="analysis-help" id={`${helpId}-setup`}>{tr("保存完整的模型配置后可开启自动分析。", "Save complete model settings to enable automatic analysis.")}</p>}
      {readError(overview.error, overview.invalidate)}
      {(connection === "reconnecting" || connection === "unavailable") && <p className="analysis-connection-note" role="status">{tr("实时更新连接暂不可用，恢复连接后按变化更新。", "Live updates are temporarily unavailable. Changes will load when the connection recovers.")} <button className="analysis-text-button" type="button" onClick={reconnect}>{tr("重新连接", "Reconnect")}</button></p>}
      {!panel && feedback && <p className="analysis-feedback" role="status">{feedback}</p>}
      {!panel && error && <p className="analysis-error" role="alert">{managementError(error, tr)}</p>}
      {panel && <Dialog label={panelTitle} onClose={closePanel} className={`analysis-management-dialog analysis-${panel}-dialog`}>
        <header className="analysis-modal-heading"><h2>{panelTitle}</h2></header>
        <div className="analysis-modal-body" ref={taskDialog}>
          {feedback && <p className="analysis-feedback" role="status">{feedback}</p>}
          {error && <p className="analysis-error" role="alert">{managementError(error, tr)}</p>}
          {panel === "tasks" && <>{readError(tasks.error, tasks.invalidate)}<TaskPanel key={JSON.stringify(filters)} scope={scope} filters={filters} group={group} groups={groups} tasks={tasks.value} loading={tasks.loading} onScope={(value) => { setScope(value); setOffset(0); }} onFilters={(value) => { setFilters(value); setOffset(0); }} onGroup={(value) => { setGroup(value); setOffset(0); }} onPage={setOffset} onInspect={setDetailTarget} onAction={openAction} onCreate={openPicker} /></>}
          {panel === "config" && <>{readError(config.error, config.invalidate)}{config.value && draft ? <ModelConfigForm snapshot={config.value} state={draft} onChange={setDraft} onSaved={configSaved} onBusyChange={setConfigBusy} onExpired={onExpired} /> : !config.error && <p className="analysis-help" role="status">{tr("正在读取模型配置…", "Loading model configuration…")}</p>}</>}
          {panel === "usage" && <>{readError(usage.error, usage.invalidate)}<UsagePanel usage={usage.value} budget={overviewValue?.budget ?? null} scope={usageScope} onScope={setUsageScope} dateFrom={usageFrom} dateTo={usageTo} onRange={(from, to) => { setUsageFrom(from); setUsageTo(to); }} /></>}
        </div>
      </Dialog>}
      {pickerOpen && <PaperPicker onClose={closePicker} onSelect={choosePaper} onExpired={onExpired} />}
      {action && <ActionDialog request={action} onClose={closeAction} onComplete={completedAction} onExpired={onExpired}
        onConfigure={() => { setDetailTarget(null); setPickerOpen(false); setPanel("config"); }} />}
      {detailTarget && <Dialog label={tr("分析任务详情", "Analysis task details")} onClose={closeDetail} className="analysis-detail-dialog"><h2>{tr("分析任务详情", "Analysis task details")}</h2>{readError(detail.error, detail.invalidate)}{detail.value ? <TaskDetails task={detail.value} /> : !detail.error && <p className="analysis-help" role="status">{tr("正在读取任务详情…", "Loading task details…")}</p>}</Dialog>}
      {automationPreview !== null && <Dialog label={tr("开启我的自动分析", "Enable my automatic analysis")} onClose={closeAutomation} className="analysis-action-dialog"><h2>{tr("开启我的自动分析", "Enable my automatic analysis")}</h2><p className="analysis-confirm-paper">{tr("启用后，将使用你保存的 API 和日额度，逐步为目录中的论文创建分析任务。", "Enabling this uses your saved API and daily allowance to gradually create analysis tasks for papers in the catalog.")}</p><p className="analysis-help">{tr("此操作可能产生模型费用。你可以随时关闭自动创建任务，并在任务列表取消尚未执行的任务。", "This may incur model charges. You can disable automatic creation and cancel pending tasks in Tasks at any time.")}</p><div className="analysis-actions"><button className="button primary" type="button" disabled={automationBusy} onClick={() => void changeAutomation(true, automationPreview)}>{automationBusy ? tr("正在开启…", "Enabling…") : tr("确认开启", "Confirm enabling")}</button><button className="button secondary" type="button" disabled={automationBusy} onClick={closeAutomation}>{tr("返回", "Back")}</button></div></Dialog>}
    </div>
  );
}
