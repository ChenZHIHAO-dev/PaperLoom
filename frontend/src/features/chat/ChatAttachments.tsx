import { RefreshCw, X } from "lucide-react";
import { VisionImages } from "../../shared/VisionImages";
import { usePreferences } from "../settings/preferences";
import { chatFailure } from "./copy";
import type { DraftImage } from "./useChatImages";

export function ChatAttachments({ items, busy, onRemove, onRetry }: {
  items: DraftImage[]; busy: boolean; onRemove: (key: string) => void; onRetry: (key: string) => void;
}) {
  const { tr } = usePreferences();
  if (!items.length) return null;
  return <ul className="chat-attachments" aria-label={tr("待发送图片", "Images to send")}>{items.map((item) => <li key={item.key} data-upload-status={item.status}>
    <div className="chat-attachment-content">{item.image ? <VisionImages images={[item.image]} /> : <span className="chat-attachment-name">{item.filename}</span>}
      {item.status === "uploading" && <small role="status">{tr("正在上传…", "Uploading…")}</small>}
      {item.error && <small className="chat-attachment-error" role="alert">{chatFailure(item.error, tr)}</small>}
    </div>
    <div className="chat-attachment-actions">{item.status === "failed" && <button className="icon-button" type="button" disabled={busy} aria-label={tr(`重试上传：${item.filename}`, `Retry upload: ${item.filename}`)} onClick={() => onRetry(item.key)}><RefreshCw size={15} /></button>}
      <button className="icon-button" type="button" disabled={busy} aria-label={tr(`移除图片：${item.filename}`, `Remove image: ${item.filename}`)} onClick={() => onRemove(item.key)}><X size={15} /></button></div>
  </li>)}</ul>;
}
