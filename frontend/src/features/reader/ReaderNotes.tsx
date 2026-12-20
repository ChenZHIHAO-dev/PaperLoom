import { BookmarkCheck, Check, Highlighter, NotebookPen, Trash2 } from "lucide-react";
import { useId, useState } from "react";
import { usePreferences } from "../settings/preferences";
import type { ReaderAnnotation } from "./types";

export function ReaderNotes({ draft, status, onChange, onSave, isRead, onRead, annotations, onLocate, onDelete, pdf, busy }: {
  draft: string;
  status: "idle" | "dirty" | "saving" | "saved" | "failed";
  onChange: (note: string) => void;
  onSave: () => void;
  isRead: boolean;
  onRead: () => void;
  annotations: ReaderAnnotation[];
  onLocate: (annotation: ReaderAnnotation) => void;
  onDelete: (id: string) => Promise<boolean>;
  pdf: boolean;
  busy: boolean;
}) {
  const { tr } = usePreferences();
  const noteId = useId();
  const [removing, setRemoving] = useState<string | null>(null);
  const statusText = {
    idle: "",
    dirty: tr("准备保存…", "Waiting to save…"),
    saving: tr("正在保存…", "Saving…"),
    saved: tr("已保存", "Saved"),
    failed: tr("笔记未保存。", "Notes could not be saved."),
  }[status];

  return <div className="reader-notes">
    <button className="button secondary reader-read-toggle" type="button" aria-pressed={isRead}
      disabled={busy} onClick={onRead}>
      {isRead ? <Check size={17} /> : <BookmarkCheck size={17} />}
      {isRead ? tr("已读", "Read") : tr("标为已读", "Mark as read")}
    </button>
    <label htmlFor={noteId} className="reader-notes-label"><NotebookPen size={17} />{tr("阅读笔记", "Reading notes")}</label>
    <textarea id={noteId} value={draft} maxLength={20000} rows={6}
      placeholder={tr("记录阅读心得…", "Add your reading notes…")}
      onChange={(event) => onChange(event.target.value)} onBlur={onSave} />
    <div className={status === "failed" ? "reader-error reader-note-status" : "reader-muted reader-note-status"} role="status">
      {statusText}
      {status === "failed" && <button type="button" className="reader-text-button" onClick={onSave}>{tr("重试保存", "Retry save")}</button>}
    </div>
    <h2 className="reader-notes-label"><Highlighter size={17} />{tr("高亮与批注", "Highlights and annotations")}</h2>
    {!annotations.length ? <p className="reader-muted">{tr("选中原文即可添加高亮或批注。", "Select text to add a highlight or annotation.")}</p> : (
      <ul className="reader-annotation-list">
        {annotations.map((item) => <li key={item.id}>
          <div className="reader-annotation-heading">
            <button className="reader-text-button" type="button" onClick={() => onLocate(item)}>
              {pdf ? tr(`第 ${item.page} 页`, `Page ${item.page}`) : tr(`原文段落 ${item.page}`, `Text block ${item.page}`)}
            </button>
            <button className="icon-button" type="button" disabled={busy}
              aria-label={tr("移除这条批注", "Remove this annotation")}
              onClick={() => setRemoving(item.id)}><Trash2 size={16} /></button>
          </div>
          <blockquote>{item.quote}</blockquote>
          {item.note && <p>{item.note}</p>}
          {removing === item.id && <div className="reader-annotation-confirm">
            <button className="button secondary" type="button" disabled={busy}
              onClick={() => setRemoving(null)}>{tr("取消", "Cancel")}</button>
            <button className="button secondary" type="button" disabled={busy}
              onClick={() => void onDelete(item.id).then((ok) => { if (ok) setRemoving(null); })}>
              {tr("确认移除", "Remove annotation")}
            </button>
          </div>}
        </li>)}
      </ul>
    )}
  </div>;
}
