import { Component, lazy, Suspense, useEffect, useId, useState } from "react";
import type { ReactNode } from "react";
import { ExternalLink } from "lucide-react";
import { api } from "../../shared/api";
import { VisualCoverage } from "../../shared/VisionImages";
import type { VisualManifest } from "../../shared/types";
import { useAuth } from "../auth/AuthProvider";
import { usePreferences } from "../settings/preferences";
import "./analysis.css";

const SourceText = lazy(() => import("./SourceText"));

class OriginalTextBoundary extends Component<{ text: string; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() { return this.state.failed ? <div className="reading-source-text">{this.props.text}</div> : this.props.children; }
}

function OriginalText({ text }: { text: string }) {
  return <OriginalTextBoundary text={text}><Suspense fallback={<div className="reading-source-text">{text}</div>}><SourceText text={text} /></Suspense></OriginalTextBoundary>;
}

type ReadingStatus =
  | "not_analyzed"
  | "not_configured"
  | "disabled"
  | "material_unavailable"
  | "material_too_large"
  | "pending"
  | "budget_wait"
  | "queued"
  | "running"
  | "completed"
  | "failed"
  | "interrupted"
  | "cancelled"
  | "language_review_required"
  | "stale";
type ReadingEvidence = {
  block_id: string;
  quote: string;
  source_id?: string;
  start?: number;
  end?: number;
  url?: string;
  page?: number;
};
type ReadingFragment = {
  text: string;
  evidence: ReadingEvidence[];
  source_ids?: string[];
  claim_index?: number;
};
type ReadingField = {
  status: "supported" | "not_reported";
  text: string;
  evidence: ReadingEvidence[];
  fragments?: ReadingFragment[];
};
type MaterialMetadata = {
  source_url: string;
  format: "html" | "pdf" | "abstract";
  coverage: "full_text" | "abstract";
  fallback_reason?: string | null;
  parser_version: string;
  retry_after?: string | null;
};
type MaterialBlock = {
  id: string;
  label: string;
  text: string;
  url?: string;
  page?: number;
  source_block_id?: string;
};
type ReadingJob = {
  id: string;
  paper_id: string;
  language: "zh" | "en";
  material_scope: "full_text" | "abstract";
  material_metadata?: MaterialMetadata | null;
  material_is_excerpt?: boolean;
  visuals?: VisualManifest | null;
  chunk_progress?: { completed: number; total: number };
  analysis_stage?: "preparing_material" | "generating" | "validating_format" | "generation_failed" | "validating_draft" | "reviewing" | "validating_final" | "completed" | "quality_review_failed";
  api_progress?: { completed: number; total: number };
  automated_review?: {
    checked_claims: number;
    issues_found: number;
    issues_resolved: number;
    issues_unresolved: number;
  } | null;
  status:
    | "queued"
    | "running"
    | "budget_wait"
    | "completed"
    | "failed"
    | "cancelled"
    | "interrupted";
  stale?: boolean;
  review_status?: string | null;
  reviewed_at?: string | null;
  review_id?: string | null;
  error_code?: string | null;
  failure_reason?: string | null;
  failure_detail?: {
    reason?: string | null;
    group?: string | null;
    field?: string | null;
    claim_index?: number | null;
    language?: "zh" | "en";
  } | null;
  result?: {
    visuals?: VisualManifest | null;
    sections: Partial<
      Record<"problem" | "evidence" | "method" | "validation", ReadingField>
    >;
    material_blocks: MaterialBlock[];
  } | null;
};
type PublicReading = {
  status: ReadingStatus;
  analysis: ReadingJob | null;
  material_metadata?: MaterialMetadata | null;
};

function sourceUrl(value?: string | null) {
  if (!value) return null;
  if (/^\/api\/v1\/library\/local\/local-[0-9a-f]{32}\/pdf(?:#page=[1-9]\d*)?$/.test(value)) return value;
  try {
    const url = new URL(value);
    return ["https:", "http:"].includes(url.protocol) &&
      !url.username &&
      !url.password
      ? url.href
      : null;
  } catch {
    return null;
  }
}

const pollingStatuses = new Set<ReadingStatus>([
  "pending",
  "budget_wait",
  "queued",
  "running",
  "stale",
  "language_review_required",
]);

function readingState(value: PublicReading, language: "zh" | "en"): ReadingStatus {
  // The API projects the selected cache; an unexpected language must never fall back.
  if (value.status === "language_review_required" ||
      (value.status === "completed" && value.analysis && value.analysis.language !== language))
    return "language_review_required";
  return value.analysis?.stale ? "stale" : value.status;
}

/** Public reading only: this component never creates or retries a model job. */
type ReadingProps = {
  paperId: string;
  readRevision: number;
  fallback: ReactNode;
  action: ReactNode;
};
export function ReadingAnalysis(props: ReadingProps) {
  const { paperId } = props;
  const { user } = useAuth();
  const { locale } = usePreferences();
  return (
    <ReadingContent
      key={`${user?.id ?? "guest"}:${user?.role ?? "guest"}:${paperId}:${locale}`}
      {...props}
    />
  );
}

type ReadingSourceGroup = {
  evidence: ReadingEvidence[];
  paragraphStart?: number;
  paragraphEnd?: number;
};

function SourceQuotes({
  groups,
  blocks,
  id,
}: {
  groups: ReadingSourceGroup[];
  blocks: MaterialBlock[];
  id: string;
}) {
  const { tr } = usePreferences();
  const count = groups.reduce((sum, group) => sum + group.evidence.length, 0);
  if (!count) return null;
  return (
    <details className="reading-api-quotes" id={`${id}-sources`}>
      <summary>{tr(`查看相关原文（${count}处）`, `Related source passages (${count})`)}</summary>
      {groups.map((group, groupIndex) => group.evidence.length > 0 && (
        <div className="reading-source-group" id={`${id}-source-${groupIndex}`} key={groupIndex} tabIndex={-1}>
          {group.paragraphStart !== undefined && (
            <p className="reading-source-context">
              {group.paragraphStart === group.paragraphEnd
                ? tr(`[${groupIndex + 1}] 对应正文第${group.paragraphStart}段`, `[${groupIndex + 1}] Related to paragraph ${group.paragraphStart}`)
                : tr(`[${groupIndex + 1}] 对应正文第${group.paragraphStart}至${group.paragraphEnd}段`, `[${groupIndex + 1}] Related to paragraphs ${group.paragraphStart}–${group.paragraphEnd}`)}
            </p>
          )}
          {group.evidence.map((item, index) => {
            const block = blocks.find((value) => value.id === item.block_id);
            const url = sourceUrl(item.url) || sourceUrl(block?.url);
            const candidatePage = item.page ?? block?.page;
            const page = typeof candidatePage === "number" && Number.isInteger(candidatePage) && candidatePage > 0 ? candidatePage : null;
            return (
              <figure key={`${item.source_id || item.block_id}-${index}`} data-source-id={item.source_id} data-block-id={item.block_id} data-source-start={item.start} data-source-end={item.end}>
                <figcaption>
                  {block?.label || tr("材料块", "Material block")} · <code>{item.block_id}</code>
                  {page !== null && <span> · {tr(`PDF文件第${page}页`, `PDF file page ${page}`)}</span>}
                </figcaption>
                <blockquote><OriginalText text={item.quote} /></blockquote>
                {url && (
                  <a className="reading-quote-source" href={url} target="_blank" rel="noreferrer">
                    {page !== null ? tr(`打开PDF第${page}页`, `Open PDF page ${page}`) : tr("查看引文原文来源", "View the quoted source")}
                    <ExternalLink size={14} aria-hidden="true" />
                  </a>
                )}
                {block && (
                  <details className="reading-api-material">
                    <summary>{tr("展开完整材料块", "Expand the full material block")}</summary>
                    <OriginalText text={block.text} />
                  </details>
                )}
              </figure>
            );
          })}
        </div>
      ))}
    </details>
  );
}

/** 连续排版保留旧片段与原文的对应关系，不改写已经保存的解读。 */
function ReadingFieldBody({ field, blocks }: { field: ReadingField; blocks: MaterialBlock[] }) {
  const { tr } = usePreferences();
  const sourceId = useId();
  const paragraphs: { text: string; sourceGroup?: number; sourceIds?: string[] }[] = [];
  const groups: ReadingSourceGroup[] = [];
  const fragments = field.fragments?.filter((fragment) => fragment.text?.trim()) || [];
  const splitParagraphs = (text: string) => text.split(/\r?\n\s*\r?\n/).map((value) => value.trim()).filter(Boolean);
  if (fragments.length) {
    for (const [index, fragment] of fragments.entries()) {
      const paragraphStart = paragraphs.length + 1;
      paragraphs.push(...splitParagraphs(fragment.text).map((text) => ({ text, sourceGroup: index, sourceIds: fragment.source_ids })));
      groups.push({ evidence: fragment.evidence || [], paragraphStart, paragraphEnd: paragraphs.length });
    }
  } else {
    paragraphs.push(...splitParagraphs(field.text).map((text) => ({ text })));
    groups.push({ evidence: field.evidence || [] });
  }
  return (
    <>
      <div className="reading-prose">
        {paragraphs.map((paragraph, index) => (
          <p className="reading-api-text" key={index} data-source-ids={paragraph.sourceIds ? JSON.stringify(paragraph.sourceIds) : undefined}>
            {paragraph.text}
            {paragraph.sourceGroup !== undefined && groups[paragraph.sourceGroup].evidence.length > 0 && (
              <sup className="reading-reference">
                <a
                  href={`#${sourceId}-source-${paragraph.sourceGroup}`}
                  aria-label={tr(`查看第${index + 1}段相关原文`, `View source passages for paragraph ${index + 1}`)}
                  aria-controls={`${sourceId}-sources`}
                  onClick={(event) => {
                    event.preventDefault();
                    const details = document.getElementById(`${sourceId}-sources`);
                    if (details instanceof HTMLDetailsElement) details.open = true;
                    const target = document.getElementById(`${sourceId}-source-${paragraph.sourceGroup}`);
                    target?.focus({ preventScroll: true });
                    target?.scrollIntoView({ block: "nearest" });
                  }}
                >
                  [{paragraph.sourceGroup + 1}]
                </a>
              </sup>
            )}
          </p>
        ))}
      </div>
      <SourceQuotes groups={groups} blocks={blocks} id={sourceId} />
    </>
  );
}

function ReadingContent({ paperId, readRevision, fallback, action }: ReadingProps) {
  const { locale, tr } = usePreferences();
  const [response, setResponse] = useState<PublicReading | null>(null);
  const [unavailable, setUnavailable] = useState(false);
  const job = response?.analysis;
  const state = response ? readingState(response, locale) : undefined;
  const finished =
    !unavailable &&
    state === "completed" &&
    job?.status === "completed" &&
    !job.stale &&
    job.paper_id === paperId &&
    job.language === locale &&
    !!job.result;
  // 新结果完成基本格式检查即可展示；旧审阅结果继续读取原有缓存。
  const publicationAccepted = job?.review_status === "source_reviewed" ||
    (["ai_generated", "automated_review_passed"].includes(job?.review_status || "") && (!job?.analysis_stage || job.analysis_stage === "completed"));
  // A current result uses its own input metadata, not a newly prepared source.
  const metadata = unavailable
    ? null
    : finished
      ? job.material_metadata ||
        (response?.material_metadata?.coverage === job.material_scope
          ? response.material_metadata
          : null)
      : response?.material_metadata ||
        (!job?.stale ? job?.material_metadata : null);
  const fullText =
    metadata?.coverage === "full_text" &&
    (metadata.format === "html" || metadata.format === "pdf");
  const completeAbstract =
    metadata?.coverage === "abstract" && metadata.format === "abstract";
  const completed =
    finished &&
    publicationAccepted &&
    (job.material_scope === "full_text"
      ? fullText
      : completeAbstract && !job.material_is_excerpt);
  const result = completed ? job?.result : null;
  const visualManifest = job?.stale ? null : result && "visuals" in result ? result.visuals : job?.visuals;
  const materialSource = sourceUrl(metadata?.source_url);
  const progress = job?.chunk_progress;
  const showProgress =
    ["queued", "running", "budget_wait"].includes(state || "") &&
    progress &&
    Number.isInteger(progress.total) &&
    progress.total > 0 &&
    Number.isInteger(progress.completed) &&
    progress.completed >= 0 &&
    progress.completed <= progress.total;
  const apiProgress = job?.api_progress;
  const validApiProgress =
    (apiProgress?.total === 1 || apiProgress?.total === 2) &&
    Number.isInteger(apiProgress.completed) &&
    apiProgress.completed >= 0 &&
    apiProgress.completed <= apiProgress.total;
  const stage = job?.analysis_stage;
  const singleCall = apiProgress?.total === 1;
  const activePipeline = !unavailable && !completed &&
    ["queued", "running", "budget_wait"].includes(state || "");
  const stageLabels = {
    preparing_material: tr("正在准备论文正文", "Preparing the paper text"),
    generating: singleCall ? tr("正在生成解读", "Generating the reading") : tr("生成初稿", "Generating the draft"),
    validating_format: tr("正在整理返回格式", "Checking the response format"),
    validating_draft: tr("程序检查", "Checking the draft"),
    reviewing: tr("AI审阅与统一修正", "AI review and consolidated correction"),
    validating_final: tr("最终校验", "Final validation"),
  };
  const stageLabel = stage && stage in stageLabels ? stageLabels[stage as keyof typeof stageLabels] : null;
  const failureCode = job?.failure_reason || job?.failure_detail?.reason || job?.error_code ||
    (state === "language_review_required" ? "invalid_output_language" : state === "interrupted" ? "interrupted" : undefined);
  const hasFailure = ["failed", "interrupted", "language_review_required"].includes(state || "") || stage === "quality_review_failed" || stage === "generation_failed";
  function failureMessage(code?: string | null) {
    if (["quality_review_failed", "invalid_fact_schema", "fact_coverage_missing", "invalid_review_schema", "review_claim_unchecked", "review_unresolved", "insufficient_reading_detail"].includes(code || ""))
      return tr("自动审阅或最终校验未通过，未发布初稿，未追加模型调用。", "Automated review or final validation failed. The draft was not published, and no additional model call was made.");
    const reasons: Record<string, [string, string]> = {
      invalid_claim_schema: ["论断缺少必要字段或结构格式不正确，未作为有效解读展示。", "A claim is missing required fields or has an invalid structure; it is not shown as a valid review."],
      unknown_source_id: ["论断引用了不存在的原文片段，无法定位其依据。", "A claim references an unknown source fragment, so its evidence cannot be located."],
      invalid_source_unit: ["原文依据片段或其起止位置未通过校验，无法确认逐字引文。", "A source fragment or its offsets failed validation; the verbatim quote could not be confirmed."],
      invalid_claim_language: ["该条论断未通过所选中文或英文的语言校验。", "A claim failed the requested Chinese or English language check."],
      unsupported_number: ["论断中的数字未在对应原文依据中得到支持。", "A number in a claim is not supported by its cited source evidence."],
      unsupported_unit: ["论断中的单位或数量表达未在对应原文依据中得到支持。", "A unit or quantity expression is not supported by the claim's cited source evidence."],
      unsupported_comparison: ["论断中的比较关系未在对应原文依据中得到支持。", "A comparison in a claim is not supported by its cited source evidence."],
      unsupported_condition: ["论断中的模型、设备或实验条件未在对应原文依据中得到支持。", "A model, hardware or experimental condition is not supported by the claim's cited source evidence."],
      bilingual_fact_mismatch: ["中英文版本的关键事实、数字或条件不一致，未作为有效双语解读展示。", "Key facts, numbers or conditions differ between Chinese and English; the bilingual review is not shown as valid."],
      provider_auth: ["模型服务身份验证失败，未取得可用解读。", "Model-provider authentication failed; no usable review was obtained."],
      provider_image_not_supported: ["当前模型接口不接受图片。请更换支持图片的模型，或关闭自动图表后在任务管理中显式重新生成。", "This model API does not accept images. Choose an image-capable model, or disable automatic figures and explicitly regenerate in task management."],
      provider_model_not_enabled: ["该模型尚未开通，请先在模型服务中开通。", "This model is not enabled. Enable it with the model provider."],
      provider_model_restricted: ["当前 API Key 的模型白名单未允许此模型，请检查白名单。", "This model is not allowed by the API key's model allowlist. Check the allowlist."],
      provider_ip_restricted: ["当前请求来源未通过 API Key 的 IP 白名单，请检查白名单。", "The request's source IP is not allowed by the API key's IP allowlist. Check the allowlist."],
      provider_content_rejected: ["模型服务拒绝了本次内容，未取得解读结果。", "The model provider rejected this content; no reading result was returned."],
      provider_resource_frozen: ["模型服务资源已冻结，请检查资源状态。", "The model-provider resource is frozen. Check its status."],
      provider_model_blocked: ["当前模型访问受限，请检查模型访问权限。", "Access to this model is restricted. Check model access permissions."],
      provider_rate_limited: ["模型服务限制了请求频率，本次解读未完成。", "The model provider rate-limited this request; the review did not finish."],
      provider_connection: ["模型服务连接超时或中断，未取得完整结果。", "The model-provider connection timed out or was interrupted; no complete result was obtained."],
      provider_timeout: ["已达到模型等待时限，未取得完整结果；未自动重试。", "The model waiting deadline was reached without a complete result; no automatic retry was made."],
      provider_unavailable: ["模型服务暂不可用，未取得完整结果。", "The model provider was unavailable; no complete result was obtained."],
      provider_redirect: ["模型服务地址发生未获允许的重定向，请求未完成。", "The model endpoint redirected outside the allowed configuration; the request did not finish."],
      invalid_configuration: ["分析服务配置未通过校验，无法完成解读。", "Analysis configuration did not pass validation, so the review could not finish."],
      invalid_model_response: ["模型服务响应格式无法读取，未展示生成内容。", "The model response format could not be read; generated content is not displayed."],
      incomplete_model_output: ["模型输出中途停止，四项解读尚不完整。", "The model output stopped early; the four-field review is incomplete."],
      invalid_model_output: ["返回内容缺少必要的解读正文或格式不完整，暂时无法展示。", "The response is missing required reading text or has an incomplete format and cannot be displayed yet."],
      invalid_output_language: ["生成内容未通过中英文语言校验，未展示混语或错误语言结果。", "Generated prose failed the Chinese/English language checks; mixed or incorrect-language content is not displayed."],
      analysis_budget_exhausted: ["共享分析额度已用完，待可用额度恢复后处理。", "The shared analysis allowance is exhausted; processing awaits available capacity."],
      interrupted: ["服务重启或任务执行中断，尚未取得完整结果。", "A service restart or interrupted task prevented a complete result."],
      analysis_failed: ["后台分析处理发生错误，未产生可用结果。", "Background analysis processing failed without a usable result."],
    };
    return reasons[code || ""]
      ? tr(...reasons[code || ""])
      : tr("本次未取得完整、可展示的解读结果；后台未提供更具体的失败分类。", "No complete reading result is available; no more specific failure classification was provided.");
  }
  function failureLocation() {
    const detail = job?.failure_detail;
    if (!detail) return "";
    const fields: Record<string, [string, string]> = {
      problem: ["研究动机", "Motivation"], evidence: ["问题依据", "Problem evidence"],
      method: ["方法设计", "Method design"], validation: ["实验验证", "Experimental validation"],
      models: ["模型条件", "Model conditions"], hardware: ["设备条件", "Hardware conditions"],
      workloads: ["工作负载条件", "Workload conditions"], metrics: ["指标条件", "Metric conditions"],
    };
    const parts: string[] = [];
    if (detail.field && fields[detail.field]) parts.push(tr(...fields[detail.field]));
    if (Number.isInteger(detail.claim_index) && detail.claim_index! >= 0)
      parts.push(tr(`第${detail.claim_index! + 1}条论断`, `Claim ${detail.claim_index! + 1}`));
    return parts.join(" · ");
  }

  useEffect(() => {
    let current = true;
    let request: AbortController | null = null;
    let pollTimer: ReturnType<typeof setTimeout> | undefined;
    let timeout: ReturnType<typeof setTimeout> | undefined;
    let lastStatus: ReadingStatus | undefined;
    const read = async () => {
      request = new AbortController();
      const signal = request.signal;
      timeout = setTimeout(() => request?.abort(), 15000);
      try {
        const value = await api<PublicReading>(
          `/analysis/reading/${encodeURIComponent(paperId)}?language=${locale}`,
          { signal },
        );
        if (!current) return;
        setResponse(value);
        setUnavailable(false);
        lastStatus = readingState(value, locale);
      } catch {
        if (!current) return;
        setUnavailable(true);
      } finally {
        clearTimeout(timeout);
        if (current && lastStatus && pollingStatuses.has(lastStatus))
          pollTimer = setTimeout(() => void read(), 5000);
      }
    };
    void read();
    return () => {
      current = false;
      clearTimeout(pollTimer);
      clearTimeout(timeout);
      request?.abort();
    };
  }, [paperId, locale, readRevision]);

  const labels: Record<ReadingStatus, [string, string]> = {
    not_analyzed: ["这篇论文还没有保存的技术解读。", "This paper has no saved technical review yet."],
    not_configured: ["暂无已保存的解读。", "No saved review yet."],
    disabled: ["暂无已保存的解读。", "No saved review yet."],
    material_unavailable: [
      "暂无可用于解读的正文或完整摘要。",
      "Neither usable full text nor a complete abstract is available for technical review.",
    ],
    material_too_large: [
      "当前材料超出解读长度限制。",
      "The material exceeds the technical review input limit.",
    ],
    pending: [
      "当前没有已保存的解读。",
      "No saved review yet.",
    ],
    budget_wait: [
      "解读正在等待可用分析额度。",
      "The reading is waiting for available analysis capacity.",
    ],
    queued: ["解读任务已排队。", "The reading is queued."],
    running: ["正在生成技术解读。", "The reading is being prepared."],
    completed: [
      "解读结果暂不可用。",
      "The reading is not available yet.",
    ],
    failed: ["本次解读未能完成。", "This technical review could not finish."],
    interrupted: ["解读任务已中断。", "The technical review was interrupted."],
    cancelled: ["已取消待执行的解读任务。", "The pending reading task was cancelled."],
    language_review_required: [
      "旧解读尚未通过语言校验，中文版本待更新。",
      "The English version is not ready. Previous language output needs review or regeneration.",
    ],
    stale: [
      "论文或材料已更新，等待新版解读。",
      "The paper or material changed. The reading is awaiting an update.",
    ],
  };
  const sections = [
    ["problem", tr("研究动机", "Motivation")],
    ["evidence", tr("问题依据", "Problem evidence")],
    ["method", tr("方法设计", "Method design")],
    ["validation", tr("实验验证", "Experimental validation")],
  ] as const;

  return (
    <div
      className="reading-analysis"
      data-reading-status={unavailable ? "unavailable" : state || "loading"}
      data-reading-language={locale}
      data-review-status={completed ? job?.review_status || undefined : undefined}
      data-analysis-stage={!unavailable ? stage : undefined}
      data-material-coverage={
        fullText ? "full_text" : completeAbstract ? "abstract" : "unknown"
      }
    >
      <div className="reading-analysis-context">
        {!completed && (
          <p className="reading-analysis-status" role="status">
            {unavailable
              ? tr(
                  "技术解读暂时无法读取，可先查看摘要与来源。",
                  "Technical review could not be loaded. You can view the abstract and source.",
                )
              : finished && !publicationAccepted
                ? tr("已有记录尚未完成解读处理，暂不展示。", "The stored record has not completed reading processing and is not displayed yet.")
              : activePipeline && stageLabel
                ? state === "budget_wait" && stage === "reviewing"
                  ? tr("初稿已保存，正在等待自动审阅额度；初稿暂不展示。", "The draft is saved and waiting for automated-review capacity; it is not displayed yet.")
                  : state === "budget_wait"
                    ? tr(`等待分析额度：${stageLabel}。`, `Waiting for analysis capacity: ${stageLabel}.`)
                    : stageLabel
              : state && labels[state]
                ? tr(...labels[state])
                : tr("正在读取技术解读…", "Loading technical review…")}
          </p>
        )}
        {hasFailure && (
          <p className="reading-analysis-failure" role="status" data-failure-code={failureCode || "unknown"}>
            {failureMessage(failureCode)}
            {failureLocation() ? ` · ${failureLocation()}` : ""}
          </p>
        )}
        {(activePipeline || (!unavailable && !job?.stale && hasFailure)) && validApiProgress && apiProgress && (
          <div className="reading-api-progress" role="status">
            <p>{singleCall
              ? tr(`解读生成：已返回 ${apiProgress.completed} / ${apiProgress.total} 份结果。完整结果保存后即可查看。`, `Reading generation: ${apiProgress.completed} / ${apiProgress.total} results returned. The complete reading is available once saved.`)
              : tr(`模型响应阶段：已返回 ${apiProgress.completed} / ${apiProgress.total} 个阶段结果。处理完成后提供解读。`, `Model response phases: ${apiProgress.completed} / ${apiProgress.total} phase results returned. The reading is available once processing finishes.`)}</p>
            <progress value={apiProgress.completed} max={apiProgress.total} aria-label={tr("已返回的模型阶段结果", "Returned model phase results")} />
          </div>
        )}
        {showProgress && progress && (
          <p className="reading-analysis-progress" role="status">
            {validApiProgress ? tr(
              `输入材料：已处理 ${progress.completed} / ${progress.total} 块。处理完成后提供四项解读。`,
              `Input material: ${progress.completed} / ${progress.total} chunks processed. The four reading sections are available once processing finishes.`,
            ) : tr(
              `材料分块分析：已完成 ${progress.completed} / ${progress.total} 块。四项解读在全部分块完成后提供。`,
              `Material-chunk analysis: ${progress.completed} / ${progress.total} completed. The four review fields are provided after all chunks finish.`,
            )}
          </p>
        )}
        {materialSource && (fullText || completeAbstract) && (
          <a
            className="reading-material-source"
            href={materialSource}
            target="_blank"
            rel="noreferrer"
          >
            {fullText
              ? metadata?.format === "html"
                ? tr("查看HTML正文来源", "View HTML full-text source")
                : tr("查看PDF正文来源", "View PDF full-text source")
              : tr("查看完整摘要来源", "View complete abstract source")}
            <ExternalLink size={14} aria-hidden="true" />
          </a>
        )}
        {!unavailable && (visualManifest || completed) && <VisualCoverage manifest={visualManifest} legacy={completed} context={!completed} />}
      </div>
      {!activePipeline && (state || unavailable) && (!completed || fallback === null) && action}
      {!completed ? fallback : <div className="reading-grid">
        {sections.map(([key, title]) => {
          const field = result?.sections?.[key];
          const fragments = field?.fragments?.filter((fragment) => fragment.text?.trim()) || [];
          const reported =
            field?.status === "supported" && (fragments.length > 0 || !!field.text?.trim());
          return (
            <section className="reading-section" key={key} data-field={key}>
              <h2>{title}</h2>
              {reported && field ? (
                <ReadingFieldBody field={field} blocks={result?.material_blocks || []} />
              ) : (
                <p className="reading-api-placeholder">
                  {tr("当前材料未报告此项信息。", "This information is not reported in the selected material.")}
                </p>
              )}
            </section>
          );
        })}
      </div>}
    </div>
  );
}
