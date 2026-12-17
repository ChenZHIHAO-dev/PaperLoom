import { useCallback, useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { FileText, RefreshCw, X } from "lucide-react";
import { Dialog } from "../../shared/Dialog";
import { usePreferences } from "../settings/preferences";
import { ChatError, getChatDocument } from "./api";
import { chatFailure, safeChatError } from "./copy";
import type { ChatDocument, ChatDocumentPreview, Translate } from "./types";
import type { DraftDocument } from "./useChatDocuments";

function documentDetails(document: ChatDocument, tr: Translate) {
  const format = document.mime === "application/pdf" ? "PDF"
    : document.mime === "application/vnd.openxmlformats-officedocument.wordprocessingml.document" ? "DOCX"
    : document.mime === "text/markdown" || /\.md$/i.test(document.filename) ? "Markdown" : "TXT";
  const size = document.byte_size >= 1024 * 1024 ? `${(document.byte_size / (1024 * 1024)).toFixed(1)} MB` : `${Math.max(1, Math.ceil(document.byte_size / 1024))} KB`;
  return `${format} · ${size}${document.pages != null ? tr(` · ${document.pages} 页`, ` · ${document.pages} page${document.pages === 1 ? "" : "s"}`) : ""}`;
}

function DocumentPreview({ document: attachment, onClose, onExpired }: {
  document: ChatDocument; onClose: () => void; onExpired: () => void;
}) {
  const { tr } = usePreferences();
  const [attempt, setAttempt] = useState(0);
  const [preview, setPreview] = useState<ChatDocumentPreview | null>(null);
  const [error, setError] = useState<Error | null>(null);
  useEffect(() => {
    let live = true;
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 20000);
    setPreview(null); setError(null);
    void getChatDocument(attachment.id, controller.signal).then((value) => {
      if (live) setPreview(value);
    }).catch((failure) => {
      if (!live) return;
      if (failure instanceof ChatError && failure.status === 401) { onExpired(); return; }
      setError(failure instanceof ChatError ? safeChatError(failure) : new ChatError(0, "document_preview_failed"));
    }).finally(() => clearTimeout(timeout));
    return () => { live = false; controller.abort(); clearTimeout(timeout); };
  }, [attachment.id, attempt, onExpired]);

  // A portal keeps the dialog's shared close button outside the composer form.
  return createPortal(<Dialog label={tr("文档预览", "Document preview")} onClose={onClose} className="chat-document-preview">
    <header className="chat-document-preview-header"><h2>{attachment.filename}</h2><p>{documentDetails(attachment, tr)}</p></header>
    <div className="chat-document-preview-body" role="region" aria-label={tr("文档内容", "Document content")} tabIndex={0} aria-busy={!preview && !error}>
      {error ? <div className="chat-document-preview-error"><p className="chat-error" role="alert">{chatFailure(error, tr)}</p><button className="button secondary" type="button" onClick={() => setAttempt((value) => value + 1)}><RefreshCw size={15} />{tr("重新读取", "Retry loading")}</button></div>
        : preview ? <pre className="chat-document-preview-text">{preview.text}</pre>
        : <p className="chat-muted" role="status">{tr("正在读取文档…", "Loading document…")}</p>}
    </div>
  </Dialog>, document.body);
}

function DocumentButton({ document, onOpen }: { document: ChatDocument; onOpen: (id: string) => void }) {
  const { tr } = usePreferences();
  return <button className="chat-document-main" type="button" aria-haspopup="dialog" aria-label={tr(`预览文档：${document.filename}`, `Preview document: ${document.filename}`)} onClick={() => onOpen(document.id)}>
    <FileText size={20} aria-hidden="true" /><span className="chat-document-content"><span className="chat-document-name" title={document.filename}>{document.filename}</span><small className="chat-document-meta">{documentDetails(document, tr)}</small></span>
  </button>;
}

/** Saved turn metadata remains readable without fetching document text until an explicit preview. */
export function ChatDocumentList({ documents, onExpired, label }: {
  documents: ChatDocument[]; onExpired: () => void; label?: string;
}) {
  const { tr } = usePreferences();
  const [openedId, setOpenedId] = useState<string | null>(null);
  const close = useCallback(() => setOpenedId(null), []);
  const opened = documents.find((document) => document.id === openedId);
  if (!documents.length) return null;
  return <>
    <ul className="chat-documents chat-saved-documents" aria-label={label ?? tr("已发送文档", "Sent documents")}>{documents.map((document) => <li className="chat-document" key={document.id}><DocumentButton document={document} onOpen={setOpenedId} /></li>)}</ul>
    {opened && <DocumentPreview key={opened.id} document={opened} onClose={close} onExpired={onExpired} />}
  </>;
}

export function ChatDocuments({ items, busy, onRemove, onRetry, onExpired }: {
  items: DraftDocument[]; busy: boolean; onRemove: (key: string) => void; onRetry: (key: string) => void; onExpired: () => void;
}) {
  const { tr } = usePreferences();
  const [openedId, setOpenedId] = useState<string | null>(null);
  const close = useCallback(() => setOpenedId(null), []);
  const opened = items.find((item) => item.document?.id === openedId)?.document;
  if (!items.length) return null;
  return <>
    <ul className="chat-documents chat-draft-documents" aria-label={tr("待发送文档", "Documents to send")}>{items.map((item) => <li className="chat-document" key={item.key} data-upload-status={item.status}>
      <div className="chat-document-detail">{item.document ? <DocumentButton document={item.document} onOpen={setOpenedId} /> : <div className="chat-document-main"><FileText size={20} aria-hidden="true" /><span className="chat-document-name" title={item.filename}>{item.filename}</span></div>}
        {item.status === "uploading" && <small className="chat-document-status" role="status">{tr("正在上传…", "Uploading…")}</small>}
        {item.error && <small className="chat-document-error" role="alert">{chatFailure(item.error, tr)}</small>}
      </div>
      <div className="chat-document-actions">{item.status === "failed" && <button className="icon-button" type="button" disabled={busy} aria-label={tr(`重试上传：${item.filename}`, `Retry upload: ${item.filename}`)} onClick={() => onRetry(item.key)}><RefreshCw size={15} /></button>}
        <button className="icon-button" type="button" disabled={busy} aria-label={tr(`移除文档：${item.filename}`, `Remove document: ${item.filename}`)} onClick={() => onRemove(item.key)}><X size={15} /></button></div>
    </li>)}</ul>
    {opened && <DocumentPreview key={opened.id} document={opened} onClose={close} onExpired={onExpired} />}
  </>;
}
