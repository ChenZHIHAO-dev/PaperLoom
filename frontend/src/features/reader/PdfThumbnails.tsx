import { useEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, FileText, X } from "lucide-react";
import type {
  PDFDocumentProxy,
  RenderTask,
} from "pdfjs-dist/legacy/build/pdf.mjs";
import { usePreferences } from "../settings/preferences";

const batchSize = 18;

function Thumbnail({ pdf, page }: { pdf: PDFDocumentProxy; page: number }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const [rendered, setRendered] = useState(false);
  useEffect(() => {
    const element = canvas.current;
    if (!element) return;
    let active = true;
    let task: RenderTask | undefined;
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (!entry.isIntersecting) return;
        observer.disconnect();
        void pdf
          .getPage(page)
          .then((source) => {
            if (!active) return;
            const original = source.getViewport({ scale: 1 });
            const viewport = source.getViewport({
              scale: Math.min(160 / original.width, 206 / original.height),
            });
            element.width = Math.ceil(viewport.width);
            element.height = Math.ceil(viewport.height);
            task = source.render({
              canvas: element,
              viewport,
              background: "#fff",
            });
            return task.promise.then(() => {
              if (active) setRendered(true);
            });
          })
          .catch(() => {
            /* Leave the page number available if its preview cannot render. */
          });
      },
      { rootMargin: "100px" },
    );
    observer.observe(element);
    return () => {
      active = false;
      observer.disconnect();
      task?.cancel();
    };
  }, [pdf, page]);
  return (
    <span className="reader-pdf-thumbnail-image">
      {!rendered && <FileText size={20} aria-hidden="true" />}
      <canvas
        ref={canvas}
        aria-hidden="true"
        className={rendered ? "is-rendered" : ""}
      />
    </span>
  );
}

export function PdfThumbnails({
  pdf,
  current,
  id,
  onJump,
  onClose,
}: {
  pdf: PDFDocumentProxy;
  current: number;
  id: string;
  onJump: (page: number) => void;
  onClose: () => void;
}) {
  const { tr } = usePreferences();
  const [first, setFirst] = useState(
    () => Math.floor((current - 1) / batchSize) * batchSize + 1,
  );
  const last = Math.min(pdf.numPages, first + batchSize - 1);
  const focus = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    focus.current?.focus();
  }, []);
  return (
    <div
      id={id}
      className="reader-pdf-thumbnails"
      role="dialog"
      aria-label={tr("页面缩略图", "Page thumbnails")}
    >
      <div className="reader-pdf-thumb-header">
        <span>
          {first}–{last} / {pdf.numPages}
        </span>
        <div className="reader-pdf-group">
          <button
            type="button"
            aria-label={tr("上一组页面", "Previous page group")}
            disabled={first === 1}
            onClick={() => setFirst(first - batchSize)}
          >
            <ChevronLeft size={18} aria-hidden="true" />
          </button>
          <button
            type="button"
            aria-label={tr("下一组页面", "Next page group")}
            disabled={last === pdf.numPages}
            onClick={() => setFirst(last + 1)}
          >
            <ChevronRight size={18} aria-hidden="true" />
          </button>
          <button
            ref={focus}
            type="button"
            aria-label={tr("关闭缩略图", "Close thumbnails")}
            onClick={onClose}
          >
            <X size={18} aria-hidden="true" />
          </button>
        </div>
      </div>
      <div className="reader-pdf-thumbnail-grid">
        {Array.from(
          { length: last - first + 1 },
          (_, index) => first + index,
        ).map((page) => (
          <button
            type="button"
            key={page}
            aria-label={tr(`第 ${page} 页`, `Page ${page}`)}
            aria-current={current === page ? "page" : undefined}
            onClick={() => onJump(page)}
          >
            <Thumbnail pdf={pdf} page={page} />
            <span>{page}</span>
          </button>
        ))}
      </div>
    </div>
  );
}
