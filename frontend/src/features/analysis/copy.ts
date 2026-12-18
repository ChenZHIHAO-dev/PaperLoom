import { ApiError } from "../../shared/api";
import type { Translate } from "./types";

export function statusLabel(value: string, tr: Translate) {
  const labels: Record<string, [string, string]> = {
    all: ["全部状态", "All states"], queued: ["待执行", "Queued"],
    preparing: ["准备正文", "Preparing text"], budget_wait: ["等待额度", "Waiting for allowance"],
    running: ["执行中", "Running"], completed: ["已完成", "Completed"],
    failed: ["失败", "Failed"], interrupted: ["已中断", "Interrupted"],
    cancelled: ["已取消", "Cancelled"], superseded: ["已被新版替代", "Superseded"],
    reserved: ["已预留", "Reserved"], started: ["已发起请求", "Request started"],
    not_sent: ["未发送", "Not sent"], reused_no_network: ["复用已有内容", "Reused content"],
  };
  return labels[value] ? tr(...labels[value]) : tr("状态未提供", "State not provided");
}

export function stageLabel(value: string | null, tr: Translate) {
  const labels: Record<string, [string, string]> = {
    preparing_material: ["准备全文材料", "Preparing full-text material"],
    generating: ["生成解读", "Generating reading"], validating_format: ["整理返回格式", "Checking response format"],
    validating_draft: ["检查初稿", "Checking draft"], reviewing: ["审阅中", "Reviewing"],
    validating_final: ["最终检查", "Final checks"], completed: ["处理完成", "Processing completed"],
    generation_failed: ["生成未完成", "Generation did not finish"], quality_review_failed: ["历史审阅未通过", "Legacy review failed"],
  };
  return value && labels[value] ? tr(...labels[value]) : "";
}

export function scopeLabel(value: string | null, tr: Translate) {
  return value === "full_text" ? tr("全文文本", "Full-document text")
    : value === "abstract" ? tr("完整摘要", "Complete abstract")
    : value === "excerpt" ? tr("私人节选", "Private excerpt")
    : tr("材料待准备", "Material not prepared");
}

export function managementError(error: unknown, tr: Translate) {
  if (error instanceof ApiError) {
    if (error.status === 401) return tr("登录状态已失效，请重新登录。", "Your session expired. Please sign in again.");
    if (error.status === 403) return tr("当前账户没有此操作权限。", "This account does not have permission for this action.");
    if (error.status === 409) return tr("配置或任务状态已变化，请刷新后重新预览操作。", "The configuration or task changed. Refresh and preview the action again.");
    if (error.status === 404) return tr("没有找到该任务或论文，请刷新列表。", "The task or paper was not found. Refresh the list.");
    if (error.status === 400 || error.status === 422) return tr("设置或操作未通过校验，请检查输入后重试。", "The settings or action were not valid. Check the inputs and retry.");
    if (error.status === 429) return tr("当前操作受额度或请求频率限制，请稍后重试。", "The action is limited by allowance or request frequency. Retry later.");
  }
  return tr("暂时无法完成请求，请稍后重试。", "The request could not be completed. Please retry later.");
}

export function reasonLabel(value: string | null, tr: Translate) {
  const reasons: Record<string, [string, string]> = {
    not_configured: ["请先保存完整的模型 API 配置。", "Save a complete model API configuration first."],
    analysis_not_configured: ["请检查并保存完整的模型 API 配置。", "Check and save a complete model API configuration."],
    configuration_changed: ["模型配置已变化，请重新预览任务操作。", "The model configuration changed. Preview the task action again."],
    material_changed: ["论文材料已变化，请重新预览任务操作。", "The paper material changed. Preview the task action again."],
    admin_required: ["需要管理员权限。", "Administrator access is required."],
    job_busy: ["这篇论文已有待执行或执行中的任务。", "This paper already has an active task."],
    job_not_cancellable: ["任务已开始请求模型，或已结束，无法取消。", "The model request has started or the task has ended and cannot be cancelled."],
    material_unavailable: ["尚无可用正文或完整摘要。", "No usable body text or complete abstract is available."],
    analysis_budget_exhausted: ["今日额度不足，任务将等待可用额度。", "Today's allowance is unavailable; the task will wait for capacity."],
    stale_preview: ["预览已失效，请重新预览。", "The preview expired. Preview the action again."],
    provider_auth: ["模型服务身份验证失败。", "Model-provider authentication failed."],
    provider_timeout: ["已达到模型等待时限，未取得完整结果。", "The model waiting deadline was reached without a complete result."],
    provider_connection: ["模型服务连接超时或中断。", "The model-provider connection timed out or was interrupted."],
    invalid_model_output: ["模型返回内容缺少必要正文或格式不完整。", "The model response is missing required prose or has an incomplete format."],
    invalid_model_response: ["模型返回格式无法读取。", "The model response format could not be read."],
    incomplete_model_output: ["模型返回中断，尚未取得完整解读。", "The model output stopped before a complete reading was obtained."],
    interrupted: ["任务执行中断，未自动重发请求。", "The task was interrupted and the request was not automatically repeated."],
  };
  return value && reasons[value] ? tr(...reasons[value]) : tr("当前状态不允许此操作，或未提供具体原因。", "The current state does not allow this action, or no specific reason was provided.");
}

export const numberLabel = (value: number | null | undefined, locale: string) => typeof value === "number" && Number.isFinite(value) ? value.toLocaleString(locale === "zh" ? "zh-CN" : "en") : "—";
export function dateLabel(value: string | null | undefined, locale: string) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.valueOf()) ? "—" : new Intl.DateTimeFormat(locale === "zh" ? "zh-CN" : "en", { dateStyle: "medium", timeStyle: "short" }).format(date);
}
