import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { BookOpen, Download, FileText, Trash2 } from "lucide-react";
import { Dialog } from "../../shared/Dialog";
import { usePreferences } from "../settings/preferences";
import { deleteLocalPaper, editLocalPaper, type LocalPaper } from "./api";
import { fileSize, libraryError } from "./copy";

interface LocalPaperDialogProps {
  paper: LocalPaper;
  close: () => void;
  openReader: () => void;
  onChanged: (change: "saved" | "deleted") => void;
}

export function LocalPaperDialog({ paper, close, onChanged, openReader }: LocalPaperDialogProps) {
  const { tr } = usePreferences();
  const [title, setTitle] = useState(paper.title);
  const [note, setNote] = useState(paper.note);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const request = useRef<AbortController | null>(null);
  const confirmButton = useRef<HTMLButtonElement>(null);
  const deleteButton = useRef<HTMLButtonElement>(null);
  const closeWhenIdle = useCallback(() => {
    if (!request.current) close();
  }, [close]);

  useEffect(() => () => request.current?.abort(), []);
  useEffect(() => {
    if (confirming) confirmButton.current?.focus();
  }, [confirming]);

  async function change(remove: boolean) {
    if (request.current) return;
    if (!remove && !title.trim()) {
      setError(tr("请输入论文标题。", "Enter a paper title."));
      return;
    }
    const controller = new AbortController();
    request.current = controller;
    setError("");
    setBusy(true);
    try {
      if (remove) {
        await deleteLocalPaper(paper.id, controller.signal);
      } else {
        await editLocalPaper(paper.id, title.trim(), note, controller.signal);
      }
      if (!controller.signal.aborted) onChanged(remove ? "deleted" : "saved");
    } catch (failure) {
      if (!controller.signal.aborted) setError(libraryError(failure, tr));
    } finally {
      if (request.current === controller) request.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  function save(event: FormEvent) {
    event.preventDefault();
    void change(false);
  }

  return (
    <Dialog label={tr("本地论文详情", "Local paper details")} onClose={closeWhenIdle} className="local-paper-dialog">
      <header className="local-paper-header">
        <span><FileText size={17} aria-hidden="true" /> {tr("本地上传", "Local upload")}</span>
        <h2>{paper.title}</h2>
        <div className="local-paper-file">
          <p>{paper.filename}</p>
          <span>{tr(`${paper.pages} 页`, `${paper.pages} pages`)} · {fileSize(paper.byte_size)}</span>
        </div>
        {(paper.authors.length > 0 || paper.year !== null) && (
          <p className="local-paper-authors">{[paper.authors.join(", "), paper.year].filter(Boolean).join(" · ")}</p>
        )}
      </header>
      <form className="local-paper-form" onSubmit={save}>
        <label>
          {tr("论文标题", "Paper title")}
          <input value={title} onChange={(event) => setTitle(event.target.value)} maxLength={300} required disabled={busy || confirming} />
        </label>
        <label>
          {tr("阅读笔记", "Reading notes")}
          <textarea
            value={note}
            onChange={(event) => setNote(event.target.value)}
            maxLength={20000}
            rows={5}
            disabled={busy || confirming}
          />
        </label>
        {error && <p role="alert" className="library-error">{error}</p>}
        {confirming ? (
          <section className="local-paper-confirm" aria-labelledby="local-paper-confirm-title">
            <h3 id="local-paper-confirm-title">{tr("删除这篇本地论文？", "Delete this local paper?")}</h3>
            <p>{tr("该论文的上传副本和笔记将从你的库中删除。", "This removes the uploaded copy and its notes from your library.")}</p>
            <div className="local-paper-actions">
              <button
                className="button secondary"
                type="button"
                disabled={busy}
                ref={confirmButton}
                onClick={() => {
                  setConfirming(false);
                  requestAnimationFrame(() => deleteButton.current?.focus());
                }}
              >
                {tr("取消", "Cancel")}
              </button>
              <button className="button library-delete-button" type="button" disabled={busy} onClick={() => void change(true)}>
                {tr("确认删除", "Delete paper")}
              </button>
            </div>
          </section>
        ) : (
          <div className="local-paper-actions">
            <button className="button secondary" type="button" disabled={busy || title !== paper.title || note !== paper.note} onClick={openReader}>
              <BookOpen size={16} aria-hidden="true" /> {tr("进入阅读", "Open reader")}
            </button>
            <a href={paper.pdf_url} className="button secondary">
              <Download size={16} aria-hidden="true" /> {tr("下载 PDF", "Download PDF")}
            </a>
            <button ref={deleteButton} type="button" className="button secondary library-delete-text" disabled={busy} onClick={() => setConfirming(true)}>
              <Trash2 size={16} aria-hidden="true" /> {tr("删除", "Delete")}
            </button>
            <button type="submit" className="button primary" disabled={busy || !title.trim()}>
              {busy ? tr("正在保存…", "Saving…") : tr("保存", "Save")}
            </button>
          </div>
        )}
      </form>
    </Dialog>
  );
}
