import { RefreshCw } from "lucide-react";
import { modelConfigMessage } from "../../../shared/modelConfig";
import { usePreferences } from "../../settings/preferences";
import type { ReaderDocument } from "../types";
import type { TranslationLanguage, TranslationOverview } from "./api";
import { jobState, translationFailure, unitLabel } from "./copy";
import type { useTranslationSession } from "./useTranslationSession";

export function TranslationLanguageField({ language, onChange, disabled }: {
  language: TranslationLanguage;
  onChange: (language: TranslationLanguage) => void;
  disabled?: boolean;
}) {
  const { tr } = usePreferences();
  return <label className="reader-translation-language">
    <span>{tr("译为", "Translate to")}</span>
    <select value={language} disabled={disabled} onChange={(event) => onChange(event.target.value as TranslationLanguage)}>
      <option value="zh">简体中文</option>
      <option value="en">English</option>
    </select>
  </label>;
}

export function TranslationAllowance({ overview, configure }: { overview: TranslationOverview | null; configure: () => void }) {
  const { tr } = usePreferences();
  if (!overview) return null;
  return <div className="reader-translation-allowance">
    <div>{tr("今日请求剩余", "Requests left today")} <strong>{overview.budget.remaining} / {overview.budget.limit}</strong></div>
    {!overview.configured && <div className="reader-translation-message">
      <p>{modelConfigMessage(overview.missing_config_fields, tr)}</p>
      <button className="text-button" type="button" onClick={configure}>{tr("模型配置", "Model settings")}</button>
    </div>}
  </div>;
}

export function TranslationTaskState({ session, format, configure, hideCompleted = false }: {
  session: ReturnType<typeof useTranslationSession>;
  format: ReaderDocument["format"];
  configure: () => void;
  hideCompleted?: boolean;
}) {
  const { tr } = usePreferences();
  const { job, active, busy, loadError, pollError, actionError } = session;
  const statusError = pollError && active ? pollError : loadError;
  const failed = job?.status === "failed" || job?.status === "interrupted";
  const needsConfig = ["provider_auth", "analysis_unconfigured", "provider_model_not_enabled", "provider_model_restricted",
    "provider_model_blocked", "provider_redirect", "invalid_configuration"].includes(job?.error_code ?? "");
  return <>
    {!!statusError && <div className="reader-translation-error" role="alert">
      <span>{translationFailure(statusError, tr)}</span>
      <button type="button" className="text-button" onClick={session.refresh}><RefreshCw size={14} />{tr("刷新状态", "Refresh status")}</button>
    </div>}
    {!!actionError && <p className="reader-translation-error" role="alert">{translationFailure(actionError, tr)}</p>}
    {busy && <p className="reader-translation-muted" role="status">{tr("正在提交操作…", "Submitting…")}</p>}
    {job && !(hideCompleted && job.status === "completed") && <div className={`reader-translation-job${failed ? " is-failed" : ""}`}>
      <div className="reader-translation-job-heading" role="status">
        <span>{job.mode === "all" ? tr("全文翻译", "Full-text translation") : job.mode === "page" && job.page ? unitLabel(format, job.page, tr) : tr("划词翻译", "Selection translation")}</span>
        <strong>{jobState(job, tr)}</strong>
      </div>
      {failed && job.error_code && <p role="alert">{translationFailure(job.error_code, tr)}</p>}
      {needsConfig && <button className="text-button" type="button" onClick={configure}>{tr("模型配置", "Model settings")}</button>}
      {active && job.can_cancel && <button type="button" className="button secondary" disabled={busy} onClick={() => void session.cancel()}>{tr("取消任务", "Cancel job")}</button>}
    </div>}
  </>;
}
