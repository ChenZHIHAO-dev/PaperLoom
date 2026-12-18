import { useCallback, useEffect, useRef, useState } from "react";
import { RefreshCw } from "lucide-react";
import { ApiError } from "../../shared/api";
import { Dialog } from "../../shared/Dialog";
import { modelConfigMessage } from "../../shared/modelConfig";
import { usePreferences } from "../settings/preferences";
import { confirmAction, previewAction } from "./api";
import { dateLabel, managementError, numberLabel, reasonLabel, scopeLabel } from "./copy";
import type { ActionPreview, ActionRequest, ActionResult } from "./types";

export function ActionDialog({ request, onClose, onComplete, onExpired, onConfigure }: {
  request: ActionRequest;
  onClose: () => void;
  onComplete: (value: ActionResult) => void;
  onExpired: () => void;
  onConfigure?: () => void;
}) {
  const { locale, tr } = usePreferences();
  const [preview, setPreview] = useState<ActionPreview | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Error | null>(null);
  const [refresh, setRefresh] = useState(0);
  const submitting = useRef<AbortController | null>(null);
  useEffect(() => () => submitting.current?.abort(), []);
  const close = useCallback(() => { if (!submitting.current) onClose(); }, [onClose]);
  useEffect(() => {
    let current = true;
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 15000);
    setLoading(true);
    setPreview(null);
    setError(null);
    previewAction(request, controller.signal).then((value) => {
      if (current) setPreview(value);
    }).catch((failure: unknown) => {
      if (!current) return;
      if (failure instanceof ApiError && failure.status === 401) onExpired();
      else setError(failure instanceof ApiError ? new ApiError(failure.status, "") : new Error("request_failed"));
    }).finally(() => {
      clearTimeout(timer);
      if (current) setLoading(false);
    });
    return () => { current = false; clearTimeout(timer); controller.abort(); };
    // Locale only changes fixed presentation copy; it never submits another action.
  }, [request, refresh, onExpired]);

  async function confirm() {
    if (!preview?.allowed || !preview.digest || submitting.current) return;
    const controller = new AbortController();
    submitting.current = controller;
    setBusy(true);
    setError(null);
    try {
      const result = await confirmAction(preview.digest, controller.signal);
      if (controller.signal.aborted) return;
      onComplete(result);
    } catch (failure) {
      if (controller.signal.aborted) return;
      if (failure instanceof ApiError && failure.status === 401) onExpired();
      else setError(failure instanceof ApiError ? new ApiError(failure.status, "") : new Error("request_failed"));
      if (failure instanceof ApiError && failure.status === 409) setPreview(null);
    } finally {
      submitting.current = null;
      setBusy(false);
    }
  }
  const cancelling = request.action === "cancel";
  const needsConfig = preview?.reason === "analysis_not_configured" || preview?.reason === "not_configured";
  const title = cancelling ? tr("取消待执行任务", "Cancel a pending task")
    : request.action === "regenerate" ? tr("确认重新生成", "Confirm regeneration")
    : tr("确认创建分析", "Confirm analysis");
  return (
    <Dialog label={title} onClose={close} className="analysis-action-dialog">
      <h2>{title}</h2>
      {loading && <p className="analysis-help" role="status">{tr("正在核对任务和可用额度…", "Checking the task and available allowance…")}</p>}
      {preview && <>
        <p className="analysis-confirm-paper">{preview.title || preview.paper_id}</p>
        <dl className="analysis-detail-grid">
          <div><dt>{tr("预计模型请求", "Expected model requests")}</dt><dd>{numberLabel(preview.estimated_calls, locale)}</dd></div>
          <div><dt>{tr("今日剩余额度", "Remaining allowance today")}</dt><dd>{numberLabel(preview.budget.remaining, locale)} / {numberLabel(preview.budget.limit, locale)}</dd></div>
          {!cancelling && <div className="analysis-detail-wide"><dt>{tr("分析材料", "Analysis material")}</dt><dd>{preview.paper_id.startsWith("local-")
            ? tr("从已上传的 PDF 读取完整正文。", "Read the complete text of the uploaded PDF.")
            : preview.will_prepare_full_text
              ? tr("先尝试取得完整正文，获取失败时使用完整摘要。", "Retrieve complete body text first; use a complete abstract if retrieval fails.")
              : scopeLabel(preview.material_scope, tr)}</dd></div>}
        </dl>
        {preview.allowed && <p className="analysis-notice">{cancelling
          ? tr("仅取消尚未请求模型的任务，保留原记录。已发送的请求不会在此撤回。", "Only a task that has not requested the model is cancelled; its record is kept. Sent requests cannot be withdrawn here.")
          : tr(`确认后使用你已保存的 API，最多发起 ${preview.estimated_calls} 次模型请求，计入你的日额度。`, `Confirmation uses your saved API for up to ${preview.estimated_calls} model requests, counted against your daily allowance.`)}</p>}
        {!cancelling && preview.allowed && preview.budget.remaining < preview.estimated_calls && <p className="analysis-help">{tr("今日额度不足，创建后等待可用额度再执行。", "Today's allowance is insufficient; the queued task will wait for capacity.")}</p>}
        {!cancelling && preview.previous_result_preserved && <p className="analysis-help">{tr("原任务和已有解读会保留；新结果成功保存后再更新阅读内容。", "The original task and existing reading are retained. The reading is updated after the new result is saved successfully.")}</p>}
        {!preview.allowed && <p className="analysis-notice" role="status">
          {needsConfig ? modelConfigMessage(preview.missing_config_fields, tr) : reasonLabel(preview.reason, tr)}
        </p>}
        {preview.expires_at && <p className="analysis-help">{tr("此预览有效至", "This preview is valid until")} {dateLabel(preview.expires_at, locale)}</p>}
      </>}
      {error && <p className="analysis-error" role="alert">{managementError(error, tr)}</p>}
      <div className="analysis-actions">
        <button className="button primary" type="button" disabled={loading || busy || !preview?.allowed || !preview.digest} onClick={() => void confirm()}>{busy ? tr("正在提交…", "Submitting…") : cancelling ? tr("确认取消任务", "Confirm cancellation") : tr("确认并创建任务", "Confirm and create task")}</button>
        {needsConfig && onConfigure && <button className="button secondary" type="button" disabled={busy} onClick={() => { close(); onConfigure(); }}>
          {tr("模型配置", "Model configuration")}
        </button>}
        {!loading && <button className="button secondary" type="button" disabled={busy} onClick={() => setRefresh((value) => value + 1)}><RefreshCw size={15} aria-hidden="true" />{tr("重新预览", "Preview again")}</button>}
        <button className="analysis-text-button" type="button" disabled={busy} onClick={close}>{tr("返回", "Back")}</button>
      </div>
    </Dialog>
  );
}
