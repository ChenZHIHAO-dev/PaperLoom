import { useState } from "react";
import { Dialog } from "../../shared/Dialog";
import { usePreferences } from "../settings/preferences";
import { characters, chatFailure } from "./copy";
import type { Conversation } from "./types";

export function ChatRenameDialog({ conversation, busy, error, onSave, onClose }: {
  conversation: Conversation;
  busy: boolean;
  error: Error | null;
  onSave: (title: string, revision: number) => Promise<boolean>;
  onClose: () => void;
}) {
  const { tr } = usePreferences();
  const [title, setTitle] = useState(conversation.title);
  const [revision, setRevision] = useState(conversation.title_revision ?? 0);
  const [invalid, setInvalid] = useState(false);
  const [showFailure, setShowFailure] = useState(false);
  async function save(event: React.FormEvent) {
    event.preventDefault();
    if (busy) return;
    const value = title.trim();
    if (!value || characters(value) > 120 || /[\u0000-\u001f\u007f-\u009f\u2028\u2029]/.test(value)) { setInvalid(true); return; }
    setInvalid(false); setShowFailure(true);
    await onSave(value, revision);
  }
  return <Dialog label={tr("重命名对话", "Rename chat")} onClose={onClose} className="chat-rename-dialog">
    <h2>{tr("重命名对话", "Rename chat")}</h2>
    <form onSubmit={(event) => void save(event)}>
      <label className="chat-title-field">{tr("对话名称", "Chat title")}<input value={title} disabled={busy} placeholder={tr("新对话", "New chat")} onChange={(event) => { setTitle(event.target.value); setInvalid(false); }} autoComplete="off" /></label>
      {invalid && <p className="chat-error" role="alert">{tr("名称需为1至120个字符，不能包含换行或控制字符。", "Use a title of 1–120 characters without newlines or control characters.")}</p>}
      {showFailure && error && <p className="chat-error" role="alert">{chatFailure(error, tr)}</p>}
      <div className="chat-page-actions"><button className="button secondary" type="submit" disabled={busy}>{busy ? tr("保存中…", "Saving…") : tr("保存名称", "Save title")}</button><button className="chat-text-button" type="button" disabled={busy} onClick={() => { setTitle(conversation.title); setRevision(conversation.title_revision ?? 0); setInvalid(false); setShowFailure(false); }}>{tr("重新载入名称", "Reload title")}</button></div>
    </form>
  </Dialog>;
}
