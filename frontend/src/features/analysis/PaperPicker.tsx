import { useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, Search } from "lucide-react";
import { Dialog } from "../../shared/Dialog";
import { ApiError } from "../../shared/api";
import { usePreferences } from "../settings/preferences";
import { searchPapers } from "./api";
import { managementError, numberLabel, statusLabel } from "./copy";
import type { AvailablePaper, PageResult } from "./types";

export function PaperPicker({ onClose, onSelect, onExpired }: { onClose: () => void; onSelect: (paper: AvailablePaper) => void; onExpired: () => void }) {
  const { locale, tr } = usePreferences();
  const [draft, setDraft] = useState("");
  const [query, setQuery] = useState("");
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<PageResult<AvailablePaper> | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<Error | null>(null);
  useEffect(() => {
    let current = true;
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 15000);
    setLoading(true);
    setError(null);
    searchPapers(query, offset, controller.signal).then((value) => {
      if (!current) return;
      if (offset > 0 && !value.items.length && value.total > 0) {
        setOffset(Math.floor((value.total - 1) / value.limit) * value.limit);
        return;
      }
      setPage(value);
    }).catch((failure: unknown) => {
      if (!current) return;
      if (failure instanceof ApiError && failure.status === 401) onExpired();
      else setError(failure instanceof ApiError ? new ApiError(failure.status, "") : new Error("request_failed"));
    })
      .finally(() => { clearTimeout(timer); if (current) setLoading(false); });
    return () => { current = false; clearTimeout(timer); controller.abort(); };
  }, [query, offset, onExpired]);
  return (
    <Dialog label={tr("选择一篇论文分析", "Choose a paper to analyze")} onClose={onClose} className="analysis-picker-dialog">
      <h2>{tr("选择一篇论文分析", "Choose a paper to analyze")}</h2>
      <p className="analysis-help">{tr("搜索已入库论文。选择后先预览，再确认创建任务。", "Search indexed papers, preview the action, then confirm task creation.")}</p>
      <form className="analysis-paper-search" onSubmit={(event) => { event.preventDefault(); setOffset(0); setQuery(draft.trim()); }}>
        <label className="analysis-field"><span>{tr("论文题名或 ID", "Paper title or ID")}</span><input type="search" value={draft} maxLength={200} placeholder={tr("输入题名或论文 ID", "Enter a title or paper ID")} onChange={(event) => setDraft(event.target.value)} /></label>
        <button className="button secondary" type="submit" disabled={loading}><Search size={16} aria-hidden="true" />{tr("搜索", "Search")}</button>
      </form>
      {error && <p className="analysis-error" role="alert">{managementError(error, tr)}</p>}
      {loading && <p className="analysis-help" role="status">{tr("正在搜索…", "Searching…")}</p>}
      {page && <><p className="analysis-help">{tr(`找到 ${numberLabel(page.total, locale)} 篇论文`, `${numberLabel(page.total, locale)} papers found`)}</p><ul className="analysis-paper-options">{page.items.map((paper) => <li key={paper.id}><button type="button" disabled={loading} onClick={() => onSelect(paper)}><strong>{paper.title || paper.id}</strong><span>{paper.id} · {paper.has_full_text ? tr("已有正文缓存", "Body text cached") : tr("创建时尝试取得正文", "Body text retrieval on creation")}{paper.analysis_status && ` · ${statusLabel(paper.analysis_status, tr)}`}</span></button></li>)}</ul>{page.items.length === 0 && !loading && <p className="analysis-empty">{tr("没有匹配论文，请调整搜索词。", "No matching papers. Try another search.")}</p>}{page.total > 0 && <nav className="analysis-pagination" aria-label={tr("论文选择分页", "Paper selection pagination")}><p>{tr(`显示 ${page.offset + 1}–${page.offset + page.items.length} / ${page.total}`, `${page.offset + 1}–${page.offset + page.items.length} of ${page.total}`)}</p><div><button className="button secondary" type="button" disabled={page.offset === 0 || loading} onClick={() => setOffset(Math.max(0, page.offset - page.limit))}><ChevronLeft size={16} aria-hidden="true" />{tr("上一页", "Previous")}</button><button className="button secondary" type="button" disabled={!page.has_more || loading} onClick={() => setOffset(page.next_offset ?? page.offset + page.limit)}>{tr("下一页", "Next")}<ChevronRight size={16} aria-hidden="true" /></button></div></nav>}</>}
    </Dialog>
  );
}
