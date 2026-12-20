import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { FileText, Link2Off, Upload } from "lucide-react";
import { Dialog } from "../../shared/Dialog";
import { loadLibrary, uploadLocalPaper, type LibraryCollection } from "../library/api";
import { libraryError } from "../library/copy";
import { usePreferences } from "../settings/preferences";
import { linkPdf } from "./api";
import type { ReaderSnapshot } from "./types";

const PAGE_SIZE = 8;

export function LinkPdfDialog({ snapshot, owner, onClose, onLinked, beforeChange }: {
  snapshot: ReaderSnapshot;
  owner: number;
  onClose: () => void;
  onLinked: (snapshot: ReaderSnapshot) => void;
  beforeChange: () => Promise<unknown>;
}) {
  const { tr } = usePreferences();
  const [input, setInput] = useState("");
  const [query, setQuery] = useState("");
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<LibraryCollection | null>(null);
  const [readError, setReadError] = useState(false);
  const [revision, setRevision] = useState(0);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const uploadInput = useRef<HTMLInputElement>(null);
  const saving = useRef<AbortController | null>(null);
  const close = useCallback(() => { if (!saving.current) onClose(); }, [onClose]);

  useEffect(() => {
    const controller = new AbortController();
    setReadError(false);
    setPage(null);
    void loadLibrary({ source: "local", filter: "all", q: query, offset, limit: PAGE_SIZE }, controller.signal, owner).then((result) => {
      if (!controller.signal.aborted) setPage(result);
    }).catch(() => { if (!controller.signal.aborted) setReadError(true); });
    return () => controller.abort();
  }, [query, offset, owner, revision]);
  useEffect(() => () => saving.current?.abort(), []);

  async function change(localId: string | null, file?: File) {
    if (saving.current) return;
    const controller = new AbortController();
    saving.current = controller;
    setBusy(true);
    setError("");
    let uploaded = false;
    try {
      if (file) {
        localId = (await uploadLocalPaper(file, controller.signal, owner)).item.id;
        uploaded = true;
      }
      await beforeChange();
      if (controller.signal.aborted) return;
      const result = await linkPdf(snapshot, owner, localId);
      if (!controller.signal.aborted) onLinked(result);
    } catch (failure) {
      if (!controller.signal.aborted) {
        if (uploaded) {
          setRevision((value) => value + 1);
          setError(tr("PDF 已上传。关联失败，可从列表重试。", "The PDF was uploaded. Retry linking from the list."));
        } else setError(file ? libraryError(failure, tr) : tr("未能更新关联，请重试。", "The link could not be updated. Please retry."));
      }
    } finally {
      saving.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  function search(event: FormEvent) {
    event.preventDefault();
    setQuery(input.trim());
    setOffset(0);
  }

  return (
    <Dialog label={tr("关联本地 PDF", "Link a local PDF")} className="reader-link-dialog" onClose={close}>
      <h2>{tr("关联本地 PDF", "Link a local PDF")}</h2>
      {snapshot.linked_pdf && <div className="reader-link-current">
        <span><FileText size={17} />{snapshot.linked_pdf.title}</span>
        <button className="button secondary" type="button" disabled={busy} onClick={() => void change(null)}>
          <Link2Off size={16} />{tr("解除关联", "Unlink")}
        </button>
      </div>}
      <form className="reader-link-search" onSubmit={search}>
        <input type="search" aria-label={tr("搜索已上传的 PDF", "Search uploaded PDFs")} value={input}
          onChange={(event) => setInput(event.target.value)} maxLength={200} />
        <button className="button secondary" type="submit">{tr("搜索", "Search")}</button>
      </form>
      {readError && <p role="alert" className="reader-error">{tr("无法读取上传列表。", "Could not load uploads.")} <button
        className="reader-text-button" type="button" onClick={() => setRevision((value) => value + 1)}>{tr("重试", "Retry")}</button></p>}
      {!page && !readError && <p role="status" className="reader-muted">{tr("正在读取已上传的 PDF…", "Loading uploaded PDFs…")}</p>}
      {page && !page.items.length && <p className="reader-muted">{query ? tr("没有匹配的 PDF。", "No matching PDFs.") : tr("还没有上传 PDF。", "You have no uploaded PDFs yet.")}</p>}
      {!!page?.items.length && <ul className="reader-link-list">
        {page.items.map((item) => item.kind === "local" && <li key={item.id}>
          <div><strong>{item.title}</strong><small>{item.filename}</small></div>
          <button type="button" className="button secondary" disabled={busy || item.id === snapshot.linked_pdf?.id}
            aria-label={tr(`关联 ${item.title}`, `Link ${item.title}`)}
            onClick={() => void change(item.id)}>
            {item.id === snapshot.linked_pdf?.id ? tr("已关联", "Linked") : tr("关联", "Link")}
          </button>
        </li>)}
      </ul>}
      {(offset > 0 || page?.has_more) && <div className="reader-link-page">
        <button className="button secondary" type="button" disabled={offset === 0 || busy} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>{tr("上一页", "Previous")}</button>
        <button className="button secondary" type="button" disabled={!page?.has_more || busy} onClick={() => setOffset(offset + PAGE_SIZE)}>{tr("下一页", "Next")}</button>
      </div>}
      {error && <p className="reader-error" role="alert">{error}</p>}
      <button className="button primary" type="button" disabled={busy} onClick={() => uploadInput.current?.click()}>
        <Upload size={17} />{busy ? tr("正在处理…", "Working…") : tr("上传并关联", "Upload and link")}
      </button>
      <input ref={uploadInput} hidden type="file" accept=".pdf,application/pdf" onChange={(event) => {
        const file = event.target.files?.[0];
        event.target.value = "";
        if (file) void change(null, file);
      }} />
    </Dialog>
  );
}
