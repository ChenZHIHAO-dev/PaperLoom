import { useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, Search } from "lucide-react";
import { Dialog } from "../../shared/Dialog";
import { usePreferences } from "../settings/preferences";
import { ChatError, searchChatPapers } from "./api";
import { chatFailure, safeChatError } from "./copy";
import type { ChatPageResult, ChatPaper } from "./types";

export function ChatPaperPicker({ onClose, onSelect, onExpired }: {
  onClose: () => void; onSelect: (paper: ChatPaper) => void; onExpired: () => void;
}) {
  const { tr } = usePreferences();
  const [draft, setDraft] = useState("");
  const [query, setQuery] = useState("");
  const [offset, setOffset] = useState(0);
  const [result, setResult] = useState<ChatPageResult<ChatPaper> | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Error | null>(null);
  useEffect(() => {
    let live = true;
    const controller = new AbortController();
    const deadline = setTimeout(() => controller.abort(), 15000);
    setBusy(true); setError(null);
    searchChatPapers(query, offset, controller.signal).then((value) => {
      if (!live) return;
      if (offset > 0 && !value.items.length) { setOffset(value.total ? Math.floor((value.total - 1) / value.limit) * value.limit : 0); return; }
      setResult(value);
    }).catch((failure: unknown) => {
      if (!live) return;
      if (failure instanceof ChatError && failure.status === 401) onExpired();
      else setError(safeChatError(failure));
    }).finally(() => { clearTimeout(deadline); if (live) setBusy(false); });
    return () => { live = false; controller.abort(); clearTimeout(deadline); };
  }, [query, offset, onExpired]);
  return <Dialog label={tr("选择论文上下文", "Choose paper context")} onClose={onClose} className="chat-paper-dialog">
    <header className="chat-dialog-heading"><h2>{tr("选择论文上下文", "Choose paper context")}</h2></header>
    <div className="chat-dialog-body">
      <form className="chat-paper-search" onSubmit={(event) => { event.preventDefault(); setOffset(0); setQuery(draft.trim()); }}>
        <label>{tr("论文题名或 ID", "Paper title or ID")}<input type="search" value={draft} maxLength={200} onChange={(event) => setDraft(event.target.value)} /></label>
        <button className="button secondary" type="submit" disabled={busy}><Search size={16} />{tr("搜索", "Search")}</button>
      </form>
      {error && <p className="chat-error" role="alert">{chatFailure(error, tr)}</p>}
      {busy && <p className="chat-muted" role="status">{tr("正在搜索…", "Searching…")}</p>}
      {result?.items.length === 0 && !busy && <p className="chat-muted">{tr("没有匹配论文。", "No matching papers.")}</p>}
      <ul className="chat-paper-results">{result?.items.map((paper) => <li key={paper.id}><button type="button" disabled={busy} onClick={() => onSelect(paper)}><strong>{paper.title || paper.id}</strong><span>{paper.id} · {paper.has_full_text ? tr("已有正文缓存", "Body text cached") : tr("发送后准备材料", "Material prepared after sending")}</span></button></li>)}</ul>
      {result && result.total > 10 && <nav className="chat-history-pagination" aria-label={tr("论文选择分页", "Paper context pages")}><button className="icon-button" type="button" disabled={busy || result.offset === 0} aria-label={tr("上一页论文", "Previous papers")} onClick={() => setOffset(Math.max(0, result.offset - result.limit))}><ChevronLeft size={18} /></button><span>{result.offset + 1}–{result.offset + result.items.length} / {result.total}</span><button className="icon-button" type="button" disabled={busy || !result.has_more} aria-label={tr("下一页论文", "Next papers")} onClick={() => setOffset(result.next_offset ?? result.offset + result.limit)}><ChevronRight size={18} /></button></nav>}
    </div>
  </Dialog>;
}
