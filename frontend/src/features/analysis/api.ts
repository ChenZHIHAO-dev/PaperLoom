import { api } from "../../shared/api";
import type {
  ActionPreview, ActionRequest, ActionResult, AvailablePaper, ConfigSnapshot,
  ConfigUpdate, ManagedScope, ManagedTaskDetail, ManagementOverview, PageResult,
  TaskFilters, TaskGroup, TaskListScope, TaskPage, UsageScope, UsageSnapshot,
} from "./types";

const root = "/analysis/manage";
const payload = (value: unknown) => JSON.stringify(value);

export const readOverview = (signal?: AbortSignal) => api<ManagementOverview>(`${root}/overview`, { signal });
export const openManagementEvents = () => new EventSource(`/api/v1${root}/events`);
export const readConfig = (signal?: AbortSignal) => api<ConfigSnapshot>(`${root}/config`, { signal });
export const saveConfig = (value: ConfigUpdate, signal?: AbortSignal) => api<ConfigSnapshot>(`${root}/config`, { method: "PUT", body: payload(value), signal });
export const setAutomation = (enabled: boolean, expected_revision: number, signal?: AbortSignal) => api<ConfigSnapshot>(`${root}/automation`, { method: "POST", body: payload({ enabled, expected_revision }), signal });

export function readTasks(scope: TaskListScope, filters: TaskFilters, group: TaskGroup, offset: number, signal?: AbortSignal) {
  const query = new URLSearchParams({ scope, group, status: "all", offset: String(offset), limit: "20" });
  for (const key of ["q", "date_from", "date_to"] as const) if (filters[key]) query.set(key, filters[key]);
  return api<TaskPage>(`${root}/tasks?${query}`, { signal });
}

export const readTask = (scope: ManagedScope, id: string, signal?: AbortSignal) => api<ManagedTaskDetail>(`${root}/tasks/${scope}/${encodeURIComponent(id)}`, { signal });
export const previewAction = (value: ActionRequest, signal?: AbortSignal) => api<ActionPreview>(`${root}/actions/preview`, { method: "POST", body: payload(value), signal });
export const confirmAction = (preview_digest: string, signal?: AbortSignal) => api<ActionResult>(`${root}/actions/confirm`, { method: "POST", body: payload({ preview_digest }), signal });

export function readUsage(scope: UsageScope, dateFrom: string, dateTo: string, signal?: AbortSignal) {
  const query = new URLSearchParams({ scope });
  if (dateFrom) query.set("date_from", dateFrom);
  if (dateTo) query.set("date_to", dateTo);
  return api<UsageSnapshot>(`${root}/usage?${query}`, { signal });
}

export function searchPapers(q: string, offset: number, signal?: AbortSignal) {
  const query = new URLSearchParams({ q, offset: String(offset), limit: "10" });
  return api<PageResult<AvailablePaper>>(`${root}/papers?${query}`, { signal });
}
