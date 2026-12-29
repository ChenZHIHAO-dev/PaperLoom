import { useEffect, useId, useRef, useState, type Dispatch, type SetStateAction } from "react";
import { KeyRound, RotateCcw, Save } from "lucide-react";
import { ApiError } from "../../shared/api";
import { missingModelFields, modelConfigMessage } from "../../shared/modelConfig";
import { usePreferences } from "../settings/preferences";
import { saveConfig } from "./api";
import { managementError } from "./copy";
import type { ConfigSnapshot, ManagedConfig } from "./types";

function draftFrom(value: ManagedConfig) {
  return {
    api_base_url: value.api_base_url,
    model: value.model,
    daily_requests: String(value.daily_requests),
    thinking: value.thinking ?? true,
    stream: value.stream,
    read_paper_figures: value.read_paper_figures ?? true,
    timeout_seconds: String(value.timeout_seconds),
    json_mode: value.json_mode,
    max_output_tokens: value.max_output_tokens == null ? "" : String(value.max_output_tokens),
    output_token_parameter: value.output_token_parameter ?? "max_completion_tokens",
    proxy_url: value.proxy_url ?? "",
  };
}

interface ModelConfigDraft {
  draft: ReturnType<typeof draftFrom>;
  baseline: ReturnType<typeof draftFrom>;
  revision: number;
  apiKey: string;
  clearKey: boolean;
}

function savedDraft(snapshot: ConfigSnapshot): ModelConfigDraft {
  return { draft: draftFrom(snapshot.config), baseline: draftFrom(snapshot.config), revision: snapshot.revision, apiKey: "", clearKey: false };
}

function draftIsDirty(value: ModelConfigDraft) {
  return JSON.stringify(value.draft) !== JSON.stringify(value.baseline) || !!value.apiKey || value.clearKey;
}

/** Keep a draft in owner-session memory while its dialog is closed. */
export function useModelConfigDraft(snapshot: ConfigSnapshot | null, revisionTransition: { from: number; to: number } | null) {
  const [state, setState] = useState<ModelConfigDraft | null>(null);
  useEffect(() => {
    if (snapshot) setState((previous) => !previous || (!draftIsDirty(previous) && previous.revision !== snapshot.revision) ? savedDraft(snapshot) : previous);
  }, [snapshot]);
  useEffect(() => {
    if (revisionTransition) setState((previous) => previous?.revision === revisionTransition.from ? { ...previous, revision: revisionTransition.to } : previous);
  }, [revisionTransition]);
  return [state, setState] as const;
}

export function ModelConfigForm({ snapshot, state, onChange, onSaved, onBusyChange, onExpired }: {
  snapshot: ConfigSnapshot;
  state: ModelConfigDraft;
  onChange: Dispatch<SetStateAction<ModelConfigDraft | null>>;
  onSaved: (value: ConfigSnapshot) => void;
  onBusyChange: (value: boolean) => void;
  onExpired: () => void;
}) {
  const { tr } = usePreferences();
  const helpId = useId();
  const { draft, revision, apiKey, clearKey } = state;
  const setDraft = (value: ModelConfigDraft["draft"]) => onChange((previous) => previous && { ...previous, draft: value });
  const setApiKey = (value: string) => onChange((previous) => previous && { ...previous, apiKey: value });
  const setClearKey = (value: boolean) => onChange((previous) => previous && { ...previous, clearKey: value });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);
  const dirty = draftIsDirty(state);
  const missing = missingModelFields({
    api_base_url: draft.api_base_url,
    model: draft.model,
    has_api_key: !clearKey && (!!apiKey.trim() || snapshot.config.has_api_key),
  });

  function loadSaved() {
    onChange(savedDraft(snapshot));
    setError("");
    setMessage(tr("已载入已保存的配置。", "Loaded the saved configuration."));
  }

  async function save(event: React.FormEvent) {
    event.preventDefault();
    if (busy) return;
    setError("");
    setMessage("");
    const daily = Number(draft.daily_requests);
    const timeout = Number(draft.timeout_seconds);
    const output = draft.max_output_tokens.trim() ? Number(draft.max_output_tokens) : null;
    if (!Number.isInteger(daily) || daily < 1 || daily > 1000 ||
        !Number.isInteger(timeout) || timeout < 5 || timeout > 3600 ||
        (output !== null && (!Number.isInteger(output) || output < 1))) {
      setError(tr("日额度需为1–1000，等待时间需为5–3600秒；输出上限留空或填写正整数。", "Use a daily allowance of 1–1000 and a wait of 5–3600 seconds. Leave the output cap blank or enter a positive whole number."));
      return;
    }
    const proxyUrl = draft.proxy_url.trim();
    if (proxyUrl) {
      try {
        const value = new URL(proxyUrl);
        if (!["http:", "https:"].includes(value.protocol) || value.username || value.password) throw new Error();
      } catch {
        setError(tr("代理地址须为不含用户名或密码的 HTTP/HTTPS URL。", "Use an HTTP/HTTPS proxy URL without a username or password."));
        return;
      }
    }
    setBusy(true);
    onBusyChange(true);
    const controller = new AbortController();
    request.current = controller;
    try {
      const value = await saveConfig({
        expected_revision: revision,
        api_base_url: draft.api_base_url.trim(),
        model: draft.model.trim(),
        daily_requests: daily,
        thinking: draft.thinking,
        stream: draft.stream,
        read_paper_figures: draft.read_paper_figures,
        timeout_seconds: timeout,
        json_mode: draft.json_mode,
        max_output_tokens: output,
        output_token_parameter: draft.output_token_parameter,
        proxy_url: proxyUrl,
        ...(apiKey.trim() && !clearKey ? { api_key: apiKey.trim() } : {}),
        ...(clearKey ? { clear_api_key: true } : {}),
      }, controller.signal);
      if (controller.signal.aborted) return;
      onSaved(value);
      onChange(savedDraft(value));
      setMessage(missingModelFields(value.config).length
        ? tr("当前设置已保存，补齐 API 配置后即可使用模型。", "Current settings saved. Complete the API configuration to use the model.")
        : tr("配置已保存，对后续任务生效。自动分析开关保持原状态。", "Saved for subsequent tasks. The automatic-analysis switch is unchanged."));
    } catch (failure) {
      if (controller.signal.aborted) return;
      if (failure instanceof ApiError && failure.status === 401) onExpired();
      else setError(managementError(failure, tr));
    } finally {
      request.current = null;
      setBusy(false);
      onBusyChange(false);
    }
  }

  return (
    <form className="analysis-config-form" onSubmit={save}>
      <div className="analysis-section-heading">
        <div>
          <h3>{tr("模型 API 配置", "Model API configuration")}</h3>
          <p>{tr("使用自己的 API 和额度生成个人解读。保存立即生效，密钥不会回显。", "Generate personal readings with your own API and allowance. Saved settings take effect immediately; keys are never returned.")}</p>
        </div>
        {dirty ? <span className="analysis-status-pill">{tr("未保存", "Unsaved")}</span>
          : !!missing.length && <span className="analysis-status-pill">{tr("配置未完成", "Configuration incomplete")}</span>}
      </div>
      {snapshot.revision !== revision && (
        <p className="analysis-notice" role="status">{tr("服务器配置已更新。当前草稿已保留，请先重新载入再修改保存。", "The server configuration changed. Your draft is retained; reload the saved settings before saving a new version.")}</p>
      )}
      {!!missing.length && <p id={`${helpId}-missing`} className="analysis-notice" role="status">{modelConfigMessage(missing, tr)}</p>}
      <fieldset disabled={busy} className="analysis-fields-reset">
        {!snapshot.config.has_api_key && !apiKey && !draft.api_base_url && !draft.model && !draft.proxy_url && (
          <button className="button secondary" type="button" onClick={() => setDraft({
            ...draft, api_base_url: "https://api.deepseek.com", model: "deepseek-flash",
            output_token_parameter: "max_tokens", thinking: false, read_paper_figures: false,
          })}>{tr("填入 DeepSeek 文本模式配置", "Fill DeepSeek text settings")}</button>
        )}
        {draft.api_base_url.trim().replace(/\/+$/, "") === "https://api.deepseek.com" && (
          <p className="analysis-help">{tr("使用个人 DeepSeek API Key。可先用文本模式，按需开启图表。", "Use a personal DeepSeek API key. Start with text and enable figures as needed.")}{" "}
            <a className="text-link" href="https://platform.deepseek.com/api_keys" target="_blank" rel="noreferrer">{tr("管理 API Key", "Manage API keys")}</a>
          </p>
        )}
        <div className="analysis-form-grid">
          <label className="analysis-field analysis-field-wide">
            <span>API Base URL</span>
            <input type="url" autoComplete="off" spellCheck={false} value={draft.api_base_url}
              aria-invalid={missing.includes("api_base_url") || undefined}
              aria-describedby={missing.includes("api_base_url") ? `${helpId}-missing` : undefined}
              placeholder="https://api.example.com/v1"
              onChange={(event) => setDraft({ ...draft, api_base_url: event.target.value })} />
          </label>
          <label className="analysis-field analysis-field-wide">
            <span>{tr("模型名称", "Model name")}</span>
            <input autoComplete="off" spellCheck={false} value={draft.model}
              aria-invalid={missing.includes("model") || undefined}
              aria-describedby={missing.includes("model") ? `${helpId}-missing` : undefined}
              placeholder={tr("填写服务商提供的模型 ID", "Model ID supplied by your provider")}
              onChange={(event) => setDraft({ ...draft, model: event.target.value })} />
          </label>
          <label className="analysis-field analysis-field-wide">
            <span><KeyRound size={15} aria-hidden="true" /> API Key</span>
            <input type="password" aria-label="API Key" aria-describedby={`${helpId}-key-help`} autoComplete="new-password" spellCheck={false} value={apiKey} disabled={clearKey}
              aria-invalid={missing.includes("api_key") || undefined}
              placeholder={snapshot.config.has_api_key ? tr("已配置；留空保留原密钥", "Configured; leave blank to retain the key") : tr("输入 API Key", "Enter an API key")}
              onChange={(event) => setApiKey(event.target.value)} />
            <small id={`${helpId}-key-help`}>{snapshot.config.has_api_key
              ? tr("当前密钥已保存在服务器。", "The current key is saved on the server.")
              : tr("尚未配置密钥。", "No key is configured.")}</small>
          </label>
          <label className="analysis-check analysis-field-wide">
            <input type="checkbox" checked={clearKey} onChange={(event) => { setClearKey(event.target.checked); if (event.target.checked) setApiKey(""); }} />
            <span>{tr("保存时清除当前密钥", "Clear the current key when saving")}</span>
          </label>
          <label className="analysis-field">
            <span>{tr("每日请求额度", "Daily request allowance")}</span>
            <input type="number" aria-label={tr("每日请求额度", "Daily request allowance")} aria-describedby={`${helpId}-allowance-help`} min={1} max={1000} step={1} value={draft.daily_requests}
              onChange={(event) => setDraft({ ...draft, daily_requests: event.target.value })} />
            <small id={`${helpId}-allowance-help`}>{tr("按实际请求计次，UTC 每日重置。", "Counted per actual request; resets daily in UTC.")}</small>
          </label>
          <label className="analysis-field">
            <span>{tr("单次等待时间（秒）", "Request wait (seconds)")}</span>
            <input type="number" min={5} max={3600} step={1} value={draft.timeout_seconds}
              onChange={(event) => setDraft({ ...draft, timeout_seconds: event.target.value })} />
          </label>
          <label className="analysis-check">
            <input type="checkbox" checked={draft.thinking} onChange={(event) => setDraft({ ...draft, thinking: event.target.checked })} />
            <span>{tr("启用深度分析", "Enable deep thinking")}</span>
          </label>
          <label className="analysis-check">
            <input type="checkbox" checked={draft.stream} onChange={(event) => setDraft({ ...draft, stream: event.target.checked })} />
            <span>{tr("流式接收模型响应", "Receive streamed responses")}</span>
          </label>
          <label className="analysis-check analysis-field-wide">
            <input type="checkbox" checked={draft.read_paper_figures} onChange={(event) => setDraft({ ...draft, read_paper_figures: event.target.checked })} />
            <span>{tr("自动读取论文图表", "Automatically read paper figures")}<small className="analysis-help">{tr("对话和论文解读会加入可取得的页图像，需模型支持图片。上传图片单独控制。", "Chat and readings include available page images; an image-capable model is required. Direct uploads are separate.")}</small></span>
          </label>
        </div>
        <details className="analysis-advanced">
          <summary>{tr("接口兼容与输出设置", "API compatibility and output settings")}</summary>
          <div className="analysis-form-grid">
            <label className="analysis-field">
              <span>{tr("JSON 返回方式", "JSON response mode")}</span>
              <select value={draft.json_mode} onChange={(event) => setDraft({ ...draft, json_mode: event.target.value as "prompt" | "json_object" })}>
                <option value="prompt">{tr("通过提示词约束（兼容模式）", "Prompt instructions (compatible)")}</option>
                <option value="json_object">{tr("接口 JSON Object 模式", "API JSON Object mode")}</option>
              </select>
            </label>
            <label className="analysis-field">
              <span>{tr("应用输出 token 上限（可选）", "Application output-token cap (optional)")}</span>
              <input type="number" min={1} step={1} value={draft.max_output_tokens}
                placeholder={tr("留空不设置上限", "Blank for no application cap")}
                onChange={(event) => setDraft({ ...draft, max_output_tokens: event.target.value })} />
            </label>
            <label className="analysis-field analysis-field-wide">
              <span>{tr("输出上限参数", "Output-cap parameter")}</span>
              <select aria-label={tr("输出上限参数", "Output-cap parameter")} aria-describedby={`${helpId}-output-help`}
                value={draft.output_token_parameter}
                onChange={(event) => setDraft({ ...draft, output_token_parameter: event.target.value as ManagedConfig["output_token_parameter"] })}>
                <option value="max_completion_tokens">max_completion_tokens</option>
                <option value="max_tokens">max_tokens</option>
              </select>
              <small id={`${helpId}-output-help`}>{tr("按服务商接口选择；仅在设置输出上限时发送此参数。", "Choose the parameter your provider supports. It is sent only when an output cap is set.")}</small>
            </label>
            <label className="analysis-field analysis-field-wide">
              <span>{tr("模型请求代理（可选）", "Model-request proxy (optional)")}</span>
              <input type="url" aria-label={tr("模型请求代理（可选）", "Model-request proxy (optional)")} aria-describedby={`${helpId}-proxy-help`}
                autoComplete="off" spellCheck={false} value={draft.proxy_url}
                placeholder="http://127.0.0.1:7890"
                onChange={(event) => setDraft({ ...draft, proxy_url: event.target.value })} />
              <small id={`${helpId}-proxy-help`}>{tr("用于服务器发出的模型请求，地址须从服务器可达；留空直连，不支持在地址中填写用户名或密码。", "Used for server-side model requests; the proxy must be reachable from the server. Leave blank to connect directly. URL credentials are not supported.")}</small>
            </label>
          </div>
          <p className="analysis-help">{tr("全文优先和一次生成中英四项解读保持启用。服务商仍可能限制上下文、输出长度或深度分析能力。", "Full-text priority and one-request bilingual generation stay enabled. Provider context, output and thinking limits still apply.")}</p>
        </details>
      </fieldset>
      {error && <p className="analysis-error" role="alert">{error}</p>}
      {message && <p className="analysis-feedback" role="status">{message}</p>}
      <div className="analysis-actions">
        <button className="button primary" type="submit" disabled={busy || !dirty}><Save size={16} aria-hidden="true" />{busy ? tr("保存中…", "Saving…") : tr("保存配置", "Save configuration")}</button>
        <button className="button secondary" type="button" onClick={loadSaved} disabled={busy}><RotateCcw size={16} aria-hidden="true" />{tr("重新载入配置", "Reload saved settings")}</button>
      </div>
    </form>
  );
}
