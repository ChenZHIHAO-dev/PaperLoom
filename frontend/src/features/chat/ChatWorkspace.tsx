import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { ArrowUp, History, Paperclip, Pencil, Plus, RefreshCw, Settings2, Trash2, X } from "lucide-react";
import { Dialog } from "../../shared/Dialog";
import { modelConfigMessage } from "../../shared/modelConfig";
import { usePreferences } from "../settings/preferences";
import { ChatHistory } from "./ChatHistory";
import { ChatMessages } from "./ChatMessages";
import { ChatPaperPicker } from "./ChatPaperPicker";
import { ChatRenameDialog } from "./ChatRenameDialog";
import { ChatAttachments } from "./ChatAttachments";
import { ChatDocuments } from "./ChatDocuments";
import { characters, chatFailure } from "./copy";
import { useChatWorkspace } from "./useChatWorkspace";
import { CHAT_DOCUMENT_ACCEPT } from "./useChatDocuments";
import type { ChatPaper } from "./types";

function clipboardImages(clipboard: DataTransfer) {
  const files = Array.from(clipboard.items)
    .filter((item) => item.kind === "file")
    .map((item) => item.getAsFile())
    .filter((file): file is File => !!file && file.type.startsWith("image/"));
  const images = files.length ? files : Array.from(clipboard.files).filter((file) => file.type.startsWith("image/"));
  return images.map((file) => {
    if (file.name) return file;
    const extension = file.type === "image/png" ? ".png" : file.type === "image/jpeg" ? ".jpg" : file.type === "image/webp" ? ".webp" : "";
    return new File([file], "clipboard-image" + extension, { type: file.type });
  });
}

export function ChatWorkspace({ conversationId, onSelect, onConfigure, onExpired, contextPaper, prefill, visible = true }: {
  conversationId: string | null; onSelect: (id: string | null) => void; onConfigure: () => void; onExpired: () => void;
  contextPaper?: ChatPaper;
  prefill?: { revision: number; text: string };
  visible?: boolean;
}) {
  const { locale, tr } = usePreferences();
  const workspace = useChatWorkspace({ routeId: conversationId, onSelect, onExpired, contextPaper });
  const wasVisible = useRef(visible);
  useEffect(() => {
    if (visible && !wasVisible.current) workspace.status.refresh();
    wasVisible.current = visible;
  }, [visible, workspace.status.refresh]);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<{ id: string; title: string } | null>(null);
  const [renameOpen, setRenameOpen] = useState(false);
  const attachmentInput = useRef<HTMLInputElement>(null);
  const questionInput = useRef<HTMLTextAreaElement>(null);
  const composing = useRef(false);
  const embeddedQuestionId = useId();
  const questionId = contextPaper ? embeddedQuestionId : "chat-question";
  const initialHistoryRead = useRef(false);
  const prefilling = useRef<number | null>(null);
  useEffect(() => {
    if (!contextPaper || initialHistoryRead.current || !workspace.history.value) return;
    initialHistoryRead.current = true;
    const latest = workspace.history.value.items[0];
    if (latest && !workspace.selectedId && !workspace.draft && !prefill) workspace.selectConversation(latest.id);
  }, [contextPaper, prefill, workspace.history.value, workspace.selectedId, workspace.draft, workspace.selectConversation]);
  useEffect(() => {
    if (!prefill || workspace.busy || prefilling.current === prefill.revision) return;
    prefilling.current = prefill.revision;
    workspace.setDraft([workspace.draft.trimEnd(), prefill.text].filter(Boolean).join("\n\n"));
    questionInput.current?.focus();
  }, [prefill, workspace.busy, workspace.draft, workspace.setDraft]);
  const fitQuestion = useCallback(() => {
    const field = questionInput.current;
    if (!field) return;
    field.style.height = "auto";
    field.style.height = `${Math.min(160, Math.max(44, field.scrollHeight))}px`;
  }, []);
  useLayoutEffect(fitQuestion, [fitQuestion, workspace.draft]);
  useLayoutEffect(() => {
    const field = questionInput.current;
    if (!field) return;
    let width = field.clientWidth;
    const observer = new ResizeObserver(() => {
      if (field.clientWidth !== width) { width = field.clientWidth; fitQuestion(); }
    });
    observer.observe(field);
    return () => observer.disconnect();
  }, [fitQuestion]);
  const isBusy = useRef(workspace.busy);
  isBusy.current = workspace.busy;
  const closeHistory = useCallback(() => setHistoryOpen(false), []);
  const closePicker = useCallback(() => setPickerOpen(false), []);
  const closeDelete = useCallback(() => { if (!isBusy.current) setDeleteTarget(null); }, []);
  const closeRename = useCallback(() => { if (!isBusy.current) setRenameOpen(false); }, []);
  const current = workspace.conversation.value;
  const status = workspace.status.value;
  const questionSize = characters(workspace.draft);
  const historySize = current?.turns.reduce((sum, turn) => sum + characters(turn.user_text) + characters(turn.assistant_text) + (turn.documents ?? []).reduce((total, doc) => total + doc.characters, 0), 0) ?? 0;
  const documentSize = workspace.documents.items.reduce((sum, item) => sum + (item.document?.characters ?? 0), 0);
  const limitError = status && questionSize > status.limits.question_chars ? tr("问题超过长度上限，请缩短后再发送。", "The question exceeds the length limit. Shorten it before sending.")
    : status && (current?.turns.length ?? 0) >= status.limits.max_turns ? tr("本会话已达轮数上限，请新建对话。", "This conversation reached its turn limit. Start a new chat.")
    : status && historySize + questionSize + documentSize > status.limits.history_chars ? tr("会话材料已达上限，请新建对话。", "This conversation reached its material limit. Start a new chat.") : null;
  const canSend = (!!workspace.draft.trim() || workspace.images.ids.length > 0 || workspace.documents.ids.length > 0) && workspace.images.ready && workspace.documents.ready && !workspace.busy && !workspace.active && !!status?.configured && status.budget.remaining > 0 && !limitError && (!workspace.selectedId || !!current);
  const canRetry = !!workspace.retry && !workspace.busy && workspace.retry.conversationId === workspace.selectedId && workspace.retry.payload.content === workspace.draft && JSON.stringify(workspace.retry.payload.image_ids) === JSON.stringify(workspace.images.ids) && JSON.stringify(workspace.retry.payload.document_ids) === JSON.stringify(workspace.documents.ids);
  const contextTitle = current?.paper_title || current?.paper_id || workspace.paper?.title;
  function choosePaper(paper: ChatPaper) { workspace.setPaper(paper); setPickerOpen(false); }
  function readError(value: Error | null, retry: () => void) {
    return value && <div className="chat-read-error"><p className="chat-error" role="alert">{chatFailure(value, tr)}</p><button className="chat-text-button" type="button" onClick={retry}>{tr("重新读取", "Retry loading")}</button></div>;
  }
  const history = <ChatHistory page={workspace.history.value} selectedId={workspace.selectedId} busy={workspace.busy} loading={workspace.history.fetching} onSelect={(id) => { workspace.selectConversation(id); setHistoryOpen(false); }} onPage={workspace.setOffset} />;
  return <div className={`chat-workspace${contextPaper ? " chat-paper-embedded" : ""}`}>
    <header className="page-heading chat-page-heading"><div className="chat-heading-summary">{!contextPaper && <h1>{tr("AI 对话", "AI chat")}</h1>}
      <div className="chat-account-status"><span>{status ? status.configured ? status.model : tr("API 配置未完成", "API configuration incomplete") : tr("正在读取模型状态…", "Loading model status…")}</span>{status && <span>{tr(`今日请求剩余 ${status.budget.remaining} / ${status.budget.limit}`, `Requests left today ${status.budget.remaining} / ${status.budget.limit}`)}</span>}</div>
      <button className="icon-button chat-status-refresh" type="button" disabled={workspace.busy} aria-label={tr("刷新对话状态", "Refresh chat status")} onClick={workspace.refresh}><RefreshCw size={16} /></button>
    </div><div className="chat-page-actions">
      <button className="button secondary chat-history-open" type="button" aria-haspopup="dialog" onClick={() => setHistoryOpen(true)}><History size={17} />{tr("记录", "History")}</button>
      <button className="button secondary" type="button" disabled={workspace.busy} onClick={workspace.newChat}><Plus size={17} />{tr("新对话", "New chat")}</button>
      <button className="button secondary" type="button" onClick={onConfigure}><Settings2 size={17} />{tr("模型配置", "Model API")}</button>
    </div></header>
    {readError(workspace.status.error, workspace.status.refresh)}
    <div className="chat-layout" data-chat-owner-session>
      {!contextPaper && <aside className="chat-history-sidebar">{readError(workspace.history.error, workspace.history.refresh)}{history}</aside>}
      <section className="chat-conversation" aria-label={tr("当前对话", "Current conversation")}>
        <header className="chat-conversation-heading"><h2 title={current?.title || undefined}>{current?.title || tr("新对话", "New chat")}</h2>{current && <div className="chat-heading-actions"><button className="icon-button" type="button" disabled={workspace.busy} aria-label={tr("重命名对话", "Rename chat")} onClick={() => setRenameOpen(true)}><Pencil size={17} /></button><button className="icon-button" type="button" disabled={workspace.busy || workspace.active} aria-label={tr("删除这段对话", "Delete this chat")} onClick={() => setDeleteTarget({ id: current.id, title: current.title })}><Trash2 size={17} /></button></div>}</header>
        {!contextPaper && <div className="chat-context">
          <div><Paperclip size={16} aria-hidden="true" /><span>{contextTitle || tr("通用对话", "General chat")}</span>{!workspace.selectedId && workspace.paper && <button className="icon-button" type="button" aria-label={tr("移除论文上下文", "Remove paper context")} disabled={workspace.busy} onClick={() => workspace.setPaper(null)}><X size={15} /></button>}</div>
          {!workspace.selectedId && <button className="chat-text-button" type="button" disabled={workspace.busy} aria-haspopup="dialog" onClick={() => setPickerOpen(true)}>{workspace.paper ? tr("更换论文", "Change paper") : tr("选择论文（可选）", "Choose paper (optional)")}</button>}
        </div>}
        {readError(workspace.conversation.error, workspace.conversation.refresh)}
        {workspace.conversation.loading && <p className="chat-muted chat-loading" role="status">{tr("正在读取已保存对话…", "Loading saved conversation…")}</p>}
        <ChatMessages key={workspace.selectedId || "new"} turns={current?.turns ?? []} busy={workspace.busy} onCancel={(turn) => void workspace.cancel(turn)} onExpired={onExpired} paperContext={!!contextPaper} />
        <form className="chat-composer" onSubmit={(event) => { event.preventDefault(); if (canRetry) void workspace.send(locale, true); else if (canSend) void workspace.send(locale); }}>
          {workspace.stream.connection === "disconnected" && <p className="chat-muted" role="status">{tr("更新连接暂时中断，已收到的文本会保留。", "Live updates are interrupted; received text is retained.")} <button className="chat-text-button" type="button" onClick={() => { workspace.stream.reconnect(); workspace.refresh(); }}>{tr("重新连接", "Reconnect")}</button></p>}
          {status && !status.configured && <p className="chat-notice" role="status">{modelConfigMessage(status.missing_config_fields, tr)}</p>}
          {status?.configured && status.budget.remaining < 1 && <p className="chat-notice">{tr("今日请求额度已用尽。", "Today's request allowance is exhausted.")}</p>}
          {workspace.error && <p className="chat-error" role="alert">{chatFailure(workspace.error, tr)}</p>}
          {workspace.images.error && <p className="chat-error" role="alert">{chatFailure(workspace.images.error, tr)}</p>}
          {workspace.documents.error && <p className="chat-error" role="alert">{chatFailure(workspace.documents.error, tr)}</p>}
          {workspace.feedback && <p className="chat-feedback" role="status">{workspace.feedback === "duplicate" ? tr("已恢复原请求，未重复提交。", "The original request was restored without resubmission.") : workspace.feedback === "cancelled" ? tr("待执行请求已取消。", "The pending request was cancelled.") : tr("对话已删除。", "The chat was deleted.")}</p>}
          <label className="sr-only" htmlFor={questionId}>{tr("输入问题", "Your question")}</label>
          <div className="chat-input-shell">
            {(workspace.images.items.length > 0 || workspace.documents.items.length > 0) && <div className="chat-composer-attachments">
              <ChatAttachments items={workspace.images.items} busy={workspace.busy} onRemove={workspace.images.remove} onRetry={workspace.images.retry} />
              <ChatDocuments items={workspace.documents.items} busy={workspace.busy} onRemove={workspace.documents.remove} onRetry={workspace.documents.retry} onExpired={onExpired} />
            </div>}
            <textarea ref={questionInput} id={questionId} value={workspace.draft} disabled={workspace.busy} placeholder={tr("输入问题…", "Ask a question…")} rows={1} aria-keyshortcuts="Enter" onChange={(event) => workspace.setDraft(event.target.value)}
              onPaste={(event) => {
                if (workspace.busy || status?.image_input === false) return;
                const images = clipboardImages(event.clipboardData);
                if (!images.length) return;
                if (!event.clipboardData.getData("text/plain")) event.preventDefault();
                workspace.images.add(images);
              }}
              onCompositionStart={() => { composing.current = true; }} onCompositionEnd={() => { composing.current = false; }}
              onKeyDown={(event) => {
                if (event.key !== "Enter" || event.shiftKey || event.ctrlKey || event.metaKey || event.altKey || event.nativeEvent.isComposing || composing.current || event.keyCode === 229) return;
                event.preventDefault();
                if (!event.repeat && canSend && !canRetry) void workspace.send(locale);
              }} />
            <div className="chat-input-actions">
              <button className="icon-button chat-attach-button" type="button" disabled={workspace.busy} aria-label={tr("添加附件", "Attach files")} title={tr("添加附件或粘贴图片", "Attach files or paste an image")} onClick={() => attachmentInput.current?.click()}><Plus size={22} aria-hidden="true" /></button>
              <button className="icon-button chat-send-button" type="submit" disabled={canRetry ? workspace.busy : !canSend} aria-label={canRetry ? tr("重试发送", "Retry send") : workspace.busy ? tr("提交中…", "Submitting…") : tr("发送", "Send")} title={canRetry ? tr("重试发送", "Retry send") : tr("发送", "Send")}><ArrowUp size={22} aria-hidden="true" /></button>
            </div>
          </div>
          {limitError && <p className="chat-error" role="alert">{limitError}</p>}
          <input ref={attachmentInput} className="sr-only" type="file" tabIndex={-1} accept={`${status?.image_input ? "image/png,image/jpeg,image/webp," : ""}${CHAT_DOCUMENT_ACCEPT}`} multiple aria-label={tr("选择附件", "Choose attachments")} onChange={(event) => {
            const files = Array.from(event.target.files ?? []);
            const imageFiles = files.filter((file) => status?.image_input && (file.type.startsWith("image/") || /\.(png|jpe?g|webp)$/i.test(file.name)));
            workspace.images.add(imageFiles);
            workspace.documents.add(files.filter((file) => !imageFiles.includes(file)));
            event.target.value = "";
          }} />
        </form>
      </section>
    </div>
    {historyOpen && <Dialog label={tr("对话记录", "Chat history")} onClose={closeHistory} className="chat-history-dialog"><header className="chat-dialog-heading"><h2>{tr("对话记录", "Chat history")}</h2></header><div className="chat-dialog-body">{readError(workspace.history.error, workspace.history.refresh)}{history}</div></Dialog>}
    {pickerOpen && <ChatPaperPicker onClose={closePicker} onSelect={choosePaper} onExpired={onExpired} />}
    {renameOpen && current && <ChatRenameDialog conversation={current} busy={workspace.busy} error={workspace.error} onSave={async (title, revision) => { const saved = await workspace.rename(title, revision); if (saved) setRenameOpen(false); return saved; }} onClose={closeRename} />}
    {deleteTarget && <Dialog label={tr("删除对话", "Delete chat")} onClose={closeDelete} className="chat-delete-dialog"><h2>{tr("删除对话", "Delete chat")}</h2><p>{deleteTarget.title || tr("这段对话", "This chat")}</p><p className="chat-muted">{tr("删除后将移除对话文本。", "Deleting removes the conversation text.")}</p>{workspace.error && <p className="chat-error" role="alert">{chatFailure(workspace.error, tr)}</p>}<div className="chat-page-actions"><button className="button secondary" type="button" disabled={workspace.busy || workspace.active} onClick={() => { void workspace.remove(deleteTarget.id).then((removed) => { if (removed) setDeleteTarget(null); }); }}>{workspace.busy ? tr("删除中…", "Deleting…") : tr("确认删除", "Confirm deletion")}</button><button className="button secondary" type="button" disabled={workspace.busy} onClick={closeDelete}>{tr("返回", "Back")}</button></div></Dialog>}
  </div>;
}
