import { ApiError } from "../../../shared/api";
import type { ReaderDocument } from "../types";
import type { TranslationJob, TranslationLanguage } from "./api";

export type Translate = (zh: string, en: string) => string;

export function defaultTranslationLanguage(text: string): TranslationLanguage {
  const sample = text.slice(0, 2000);
  const han = sample.match(/\p{Script=Han}/gu)?.length ?? 0;
  const letters = sample.match(/\p{L}/gu)?.length ?? 0;
  return han > 0 && han >= letters * 0.4 ? "en" : "zh";
}

export function unitLabel(format: ReaderDocument["format"], page: number, tr: Translate) {
  if (format === "pdf") return tr(`第 ${page} 页`, `Page ${page}`);
  if (format === "html") return tr(`第 ${page} 段`, `Paragraph ${page}`);
  if (format === "abstract") return tr("完整摘要", "Full abstract");
  if (format === "excerpt") return tr("摘要节选", "Abstract excerpt");
  return tr("当前材料", "Current material");
}

export function jobState(job: TranslationJob, tr: Translate) {
  if (job.status === "completed" && job.unavailable_pages.length) {
    return job.pages.length ? tr("部分内容已翻译", "Available content translated")
      : tr("未提取到可翻译文字", "No extractable text");
  }
  const labels: Record<TranslationJob["status"], [string, string]> = {
    queued: ["等待翻译", "Queued"],
    running: ["正在翻译…", "Translating…"],
    completed: ["翻译完成", "Translation complete"],
    failed: ["翻译失败", "Translation failed"],
    interrupted: ["翻译已中断", "Translation interrupted"],
    cancelled: ["任务已取消", "Translation cancelled"],
  };
  return tr(...labels[job.status]);
}

export function translationFailure(value: unknown, tr: Translate) {
  const code = typeof value === "string" ? value : value instanceof ApiError ? value.code : undefined;
  const reasons: Record<string, [string, string]> = {
    daily_budget_exhausted: ["今日请求额度已用尽。", "Today's request allowance is exhausted."],
    analysis_budget_exhausted: ["今日请求额度已用尽。", "Today's request allowance is exhausted."],
    analysis_unconfigured: ["请保存完整的个人模型 API 配置。", "Save your complete personal model API settings."],
    reader_document_changed: ["原文版本已变更。请重新打开阅读器。", "The source document changed. Reopen the reader."],
    reader_document_not_found: ["原文已不可用，请重新打开阅读器。", "The source is unavailable. Reopen the reader."],
    paper_not_found: ["找不到当前论文。", "The current paper was not found."],
    reader_invalid_anchor: ["原文位置已变化，请重新选择文字或页面。", "The source position changed. Select the text or page again."],
    translation_unavailable: ["当前材料没有可翻译的文本。", "The current material has no translatable text."],
    translation_document_too_large: ["本次翻译内容超过处理范围，请尝试逐页或分段翻译。", "This material exceeds the translation limit. Try individual pages or paragraphs."],
    translation_busy: ["已有翻译正在执行，请稍候。", "A translation is already running. Please wait."],
    translation_request_conflict: ["翻译请求已变化，请刷新后重试。", "The translation request changed. Refresh and try again."],
    translation_cancel_unavailable: ["任务已开始请求模型或已结束。", "The model request has started or the job has finished."],
    translation_not_found: ["翻译任务已不可用。", "The translation job is no longer available."],
    translation_failed: ["翻译任务未能完成，请手动重试。", "The translation job did not complete. Retry when ready."],
    translation_invalid_output: ["模型返回的翻译格式无法读取，请重试。", "The model returned an unreadable translation. Try again."],
    configuration_changed: ["模型配置已变化，请刷新后重试。", "The model settings changed. Refresh and try again."],
    provider_auth: ["模型服务身份验证失败，请检查 API 配置。", "Model authentication failed. Check your API settings."],
    provider_model_not_enabled: ["个人 API 尚未开通所选模型，请检查模型服务。", "The selected model is not enabled for your API account."],
    provider_model_restricted: ["当前 API 账户无法访问所选模型。", "Your API account cannot access the selected model."],
    provider_ip_restricted: ["模型服务限制了服务器 IP，请检查访问设置。", "The model provider restricted the server IP. Check its access settings."],
    provider_content_rejected: ["模型服务拒绝了本次翻译内容。", "The model provider rejected this translation input."],
    provider_resource_frozen: ["模型服务资源已冻结，请检查 API 账户状态。", "The model provider resource is frozen. Check your API account."],
    provider_model_blocked: ["模型服务禁止了所选模型，请检查模型配置。", "The provider blocked the selected model. Check your model settings."],
    provider_redirect: ["模型地址返回了重定向，请检查 API Base URL。", "The model endpoint redirected. Check the API Base URL."],
    invalid_configuration: ["模型地址或模型配置无效。", "The model endpoint or settings are invalid."],
    provider_timeout: ["模型响应超时，可手动重试。", "The model response timed out. You can retry."],
    provider_connection: ["模型连接中断，可手动重试。", "The model connection was interrupted. You can retry."],
    provider_rate_limited: ["模型服务限制请求频率，请稍后重试。", "The model provider rate-limited the request. Try again later."],
    provider_unavailable: ["模型服务暂不可用。", "The model service is temporarily unavailable."],
    incomplete_model_output: ["模型返回的翻译不完整，请重试。", "The model output was incomplete. Try again."],
    invalid_model_response: ["无法读取模型返回的翻译。", "The model response could not be read."],
    invalid_model_output: ["模型返回的翻译未通过格式校验。", "The model output failed translation format checks."],
    interrupted: ["任务执行已中断，可手动重新创建。", "The job was interrupted. You can start a new request."],
  };
  if (code && reasons[code]) return tr(...reasons[code]);
  if (value instanceof ApiError) {
    if (value.status === 401) return tr("登录已失效，请重新登录。", "Your session expired. Sign in again.");
    if (value.status === 403) return tr("当前账户无法进行此操作。", "This account cannot perform this action.");
    if (value.status === 404) return tr("找不到翻译材料或任务。", "The translation material or job was not found.");
    if (value.status === 409) return tr("原文或任务状态已变化，请刷新。", "The source or task state changed. Refresh to continue.");
    if (value.status === 429) return tr("请求额度或频率受限，请稍后重试。", "The request allowance or rate is limited. Try again later.");
  }
  return tr("无法完成当前请求，请刷新状态或手动重试。", "The request could not finish. Refresh the status or retry.");
}
