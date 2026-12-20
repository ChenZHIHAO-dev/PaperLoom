import type { ModelConfigField } from "../../shared/modelConfig";

export type ManagedScope = "personal" | "private";
export type TaskListScope = "all" | ManagedScope;
export type UsageScope = TaskListScope | "chat" | "translation";
export type TaskGroup = "active" | "success" | "failed" | "other";
export type TaskGroups = Record<TaskGroup, number>;
export type ManagementVersions = Record<"overview" | "config" | "tasks" | "usage", string>;
export type ManagedStatus =
  | "queued" | "preparing" | "budget_wait" | "running" | "completed"
  | "failed" | "interrupted" | "cancelled" | "superseded";

interface AnalysisBudget {
  day: string;
  timezone: "UTC";
  limit: number;
  used: number;
  reserved: number;
  in_flight: number;
  remaining: number;
}

export interface ManagementOverview {
  budget: AnalysisBudget;
  automation: { enabled: boolean; ready: boolean; revision: number };
  today: { day: string; analyzed_papers: number };
  groups: TaskGroups;
}

export interface ManagedConfig {
  api_base_url: string;
  model: string;
  has_api_key: boolean;
  key_source: "ui" | "none";
  enabled: boolean;
  daily_requests: number;
  thinking: boolean | null;
  stream: boolean;
  read_paper_figures: boolean;
  timeout_seconds: number;
  json_mode: "prompt" | "json_object";
  max_output_tokens: number | null;
  output_token_parameter: "max_tokens" | "max_completion_tokens";
  proxy_url: string;
  workflow: "narrative";
}

export interface ConfigSnapshot {
  is_admin: boolean;
  can_configure: boolean;
  revision: number;
  config: ManagedConfig;
  budget: AnalysisBudget;
}

export interface ConfigUpdate {
  expected_revision: number;
  api_base_url: string;
  model: string;
  api_key?: string;
  clear_api_key?: boolean;
  daily_requests: number;
  thinking: boolean;
  stream: boolean;
  read_paper_figures: boolean;
  timeout_seconds: number;
  json_mode: "prompt" | "json_object";
  max_output_tokens: number | null;
  output_token_parameter: "max_tokens" | "max_completion_tokens";
  proxy_url: string;
}

export interface ManagedTask {
  id: string;
  scope: ManagedScope;
  visibility?: "personal" | "shared";
  paper_id: string;
  title: string;
  status: ManagedStatus;
  stage: string | null;
  created_at: string;
  updated_at: string;
  model: string;
  material_scope: "full_text" | "abstract" | "excerpt" | null;
  source_format: "html" | "pdf" | "abstract" | null;
  error_code: string | null;
  can_cancel: boolean;
  can_regenerate: boolean;
  input_tokens: number | null;
  output_tokens: number | null;
  total_tokens: number | null;
  usage_known: boolean;
  parent_job_id: string | null;
}

interface TaskAttempt {
  index: number;
  status: string;
  created_at: string;
  updated_at: string;
  input_tokens: number | null;
  output_tokens: number | null;
  total_tokens: number | null;
  usage_known: boolean;
}

export interface ManagedTaskDetail extends ManagedTask {
  attempts: TaskAttempt[];
}

export interface PageResult<T> {
  items: T[];
  total: number;
  offset: number;
  limit: number;
  has_more: boolean;
  next_offset: number | null;
}

export interface TaskPage extends PageResult<ManagedTask> {
  groups: TaskGroups;
}

export interface TaskFilters {
  q: string;
  date_from: string;
  date_to: string;
}

export interface ActionRequest {
  scope: ManagedScope;
  action: "generate" | "regenerate" | "cancel";
  job_id?: string;
  paper_id?: string;
}

export interface ActionPreview {
  allowed: boolean;
  missing_config_fields?: ModelConfigField[];
  digest: string | null;
  reason: string | null;
  expires_at: string | null;
  paper_id: string;
  title: string;
  scope: ManagedScope;
  action: ActionRequest["action"];
  job_id: string | null;
  estimated_calls: number;
  material_scope: string | null;
  will_prepare_full_text: boolean;
  budget: AnalysisBudget;
  previous_result_preserved: boolean;
}

export interface ActionResult {
  job: ManagedTask;
  duplicate: boolean;
  action: ActionRequest["action"];
}

export interface UsageAmounts {
  requests: number;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  usage_known_requests: number;
  usage_unknown_requests: number;
}

export interface UsageSnapshot extends UsageAmounts {
  scope: UsageScope;
  date_from: string | null;
  date_to: string | null;
  timezone: "UTC";
  reserved_requests: number;
  daily: (UsageAmounts & { day: string })[];
  models: (UsageAmounts & { model: string })[];
}

export interface AvailablePaper {
  id: string;
  title: string;
  has_full_text: boolean;
  analysis_status: string | null;
}

export type Translate = (zh: string, en: string) => string;
