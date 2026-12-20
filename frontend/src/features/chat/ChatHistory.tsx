import { ChevronLeft, ChevronRight, MessageSquareText } from "lucide-react";
import { usePreferences } from "../settings/preferences";
import type { ChatPageResult, ConversationSummary } from "./types";

export function ChatHistory({ page, selectedId, busy, loading, onSelect, onPage }: {
  page: ChatPageResult<ConversationSummary> | null;
  selectedId: string | null;
  busy: boolean;
  loading: boolean;
  onSelect: (id: string) => void;
  onPage: (offset: number) => void;
}) {
  const { tr } = usePreferences();
  return <div className="chat-history">
    <h2>{tr("对话记录", "Chat history")}</h2>
    {!page && <p className="chat-muted" role="status">{tr("正在读取对话…", "Loading chats…")}</p>}
    {page?.items.length === 0 && <p className="chat-muted">{tr("还没有保存的对话。", "No saved chats yet.")}</p>}
    {page && <ul className="chat-history-list">{page.items.map((item) => <li key={item.id}><button type="button" disabled={busy} aria-current={selectedId === item.id ? "true" : undefined} onClick={() => onSelect(item.id)}>
      <MessageSquareText size={16} aria-hidden="true" /><span><strong>{item.title || tr("新对话", "New chat")}</strong>{item.paper_title && <small>{item.paper_title}</small>}{item.active && <small className="chat-active-label">{tr("执行中", "In progress")}</small>}</span>
    </button></li>)}</ul>}
    {page && page.total > 20 && <nav className="chat-history-pagination" aria-label={tr("对话记录分页", "Chat history pages")}>
      <button className="icon-button" type="button" disabled={busy || loading || page.offset === 0} aria-label={tr("上一页对话", "Previous chats")} onClick={() => onPage(Math.max(0, page.offset - page.limit))}><ChevronLeft size={18} /></button>
      <span>{page.offset + 1}–{page.offset + page.items.length} / {page.total}</span>
      <button className="icon-button" type="button" disabled={busy || loading || !page.has_more} aria-label={tr("下一页对话", "Next chats")} onClick={() => onPage(page.next_offset ?? page.offset + page.limit)}><ChevronRight size={18} /></button>
    </nav>}
  </div>;
}
