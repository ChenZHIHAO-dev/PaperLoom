import { lazy, Suspense, useCallback, useEffect, useMemo, useRef } from "react";
import { usePreferences } from "../settings/preferences";
import { savePosition } from "./api";
import { TextReader } from "./TextReader";
import type { ReaderPosition, ReaderSelection, ReaderSnapshot } from "./types";
import { useAutosave } from "./useAutosave";

const PdfReader = lazy(() => import("./PdfReader").then((module) => ({ default: module.PdfReader })));

export function ReaderOriginal({ snapshot, owner, onNavigateReady, onSelection, onPageChange, registerFlush, onPdfFailure, failedPdf }: {
  snapshot: ReaderSnapshot;
  owner?: number;
  onNavigateReady: (navigate: ((position: ReaderPosition) => void) | null) => void;
  onSelection: (selection: ReaderSelection | null) => void;
  onPageChange: (version: string | null, page: number) => void;
  registerFlush: (flush: (() => Promise<boolean>) | null) => void;
  onPdfFailure: () => void;
  failedPdf: boolean;
}) {
  const { tr } = usePreferences();
  const { document: source, id, kind } = snapshot;
  const initial = useRef(snapshot.progress);
  const last = useRef(snapshot.progress);
  const pageSeen = useRef(snapshot.progress?.page ?? 1);
  const writer = useCallback((position: ReaderPosition | null) => (
    owner !== undefined && source.version && position
      ? savePosition({ kind, id }, owner, source.version, position)
      : Promise.resolve()
  ), [kind, id, owner, source.version]);
  const progress = useAutosave(initial.current, writer, 600);
  useEffect(() => {
    onPageChange(source.version, pageSeen.current);
  }, [onPageChange, source.version]);
  const update = useCallback(({ page, offset }: ReaderPosition) => {
    if (pageSeen.current !== page) {
      pageSeen.current = page;
      onPageChange(source.version, page);
    }
    if (owner === undefined || !source.version) return;
    const value = { page, offset: Math.round(offset * 1000) / 1000 };
    if (last.current?.page === value.page && last.current.offset === value.offset) return;
    last.current = value;
    progress.update(value);
  }, [owner, source.version, progress.update, onPageChange]);
  useEffect(() => {
    registerFlush(progress.flush);
    return () => registerFlush(null);
  }, [progress.flush, registerFlush]);
  const mainProps = { initialPosition: initial.current, annotations: snapshot.annotations, onPosition: update, onSelection, onNavigateReady };
  const abstract = useMemo(() => [{
    id: "abstract",
    heading: source.format === "excerpt" ? tr("原摘要节选", "Abstract excerpt") : tr("原摘要", "Original abstract"),
    text: source.text ?? "",
  }], [source.format, source.text, tr]);

  return <>
    {progress.status === "failed" && <div className="reader-progress-error" role="status">
      {tr("阅读位置未能保存。", "Could not save reading position.")}
      <button className="reader-text-button" type="button" onClick={() => void progress.flush()}>{tr("重试", "Retry")}</button>
    </div>}
    {source.format === "pdf" && source.pdf_url && !failedPdf ? (
      <Suspense fallback={<div className="reader-placeholder" role="status">{tr("正在载入 PDF…", "Loading PDF…")}</div>}>
        <PdfReader url={source.pdf_url} {...mainProps} onFailure={onPdfFailure} />
      </Suspense>
    ) : source.format === "html" && source.blocks?.length ? (
      <TextReader {...mainProps} blocks={source.blocks} heading={tr("HTML 正文", "HTML full text")} annotatable />
    ) : source.format === "abstract" || source.format === "excerpt" ? (
      <TextReader {...mainProps} blocks={abstract} heading={abstract[0].heading} annotatable={false} />
    ) : (
      <div className="reader-placeholder"><p>{failedPdf ? tr("这份 PDF 无法在阅读器中打开。", "This PDF could not be opened in the reader.")
        : tr("目前未取得可供站内阅读的正文或摘要。", "No full text or abstract is available to read here.")}</p></div>
    )}
  </>;
}
