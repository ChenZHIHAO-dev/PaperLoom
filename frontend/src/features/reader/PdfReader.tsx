import {
  useEffect,
  useId,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent as ReactKeyboardEvent,
} from "react";
import {
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  Grid2X2,
  Minus,
  Plus,
  Search,
  X,
} from "lucide-react";
import {
  AnnotationEditorType,
  AnnotationMode,
  getDocument,
  GlobalWorkerOptions,
} from "pdfjs-dist/legacy/build/pdf.mjs";
import type {
  PDFDocumentLoadingTask,
  PDFDocumentProxy,
} from "pdfjs-dist/legacy/build/pdf.mjs";
import {
  EventBus,
  FindState,
  PDFFindController,
  PDFLinkService,
  PDFViewer,
} from "pdfjs-dist/legacy/web/pdf_viewer.mjs";
import workerUrl from "pdfjs-dist/legacy/build/pdf.worker.min.mjs?url";
import { usePreferences } from "../settings/preferences";
import { PdfThumbnails } from "./PdfThumbnails";
import {
  pdfPagePosition,
  placePdfAnnotations,
  selectedPdfText,
} from "./pdf-selection";
import type { ReaderPosition, ReaderSurfaceActions } from "./types";
import "pdfjs-dist/legacy/web/pdf_viewer.css";
import "./pdf-reader.css";

GlobalWorkerOptions.workerSrc = workerUrl;

const assets = `${import.meta.env.BASE_URL}assets/pdfjs/`;
const maxZoom = 4;
const minZoom = 0.2;
type Fit = "page-width" | "page-fit";
type Zoom = { value: string; scale: number };
type PdfControls = {
  eventBus: EventBus;
  viewer: PDFViewer;
  goTo: (position: ReaderPosition) => void;
};
type PdfReaderProps = ReaderSurfaceActions & {
  url: string;
  onFailure: () => void;
};
type FindCount = { current: number; total: number };

export function PdfReader(props: PdfReaderProps) {
  return <PdfReaderSession key={props.url} {...props} />;
}

function PdfReaderSession(props: PdfReaderProps) {
  const { url, annotations } = props;
  const { tr } = usePreferences();
  const viewportRef = useRef<HTMLDivElement>(null);
  const pagesRef = useRef<HTMLDivElement>(null);
  const handlers = useRef(props);
  handlers.current = props;
  const controls = useRef<PdfControls | null>(null);
  const initialPosition = useRef(props.initialPosition);
  const [pdf, setPdf] = useState<PDFDocumentProxy | null>(null);
  const [page, setPage] = useState(initialPosition.current?.page ?? 1);
  const [pageDraft, setPageDraft] = useState<string | null>(null);
  const [zoom, setZoom] = useState<Zoom>({ value: "page-width", scale: 1 });
  const [attempt, setAttempt] = useState(0);
  const [failed, setFailed] = useState(false);
  const [selectionIssue, setSelectionIssue] = useState<
    "page" | "length" | null
  >(null);
  const [findOpen, setFindOpen] = useState(false);
  const [thumbsOpen, setThumbsOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [searched, setSearched] = useState("");
  const [findCount, setFindCount] = useState<FindCount>({
    current: 0,
    total: 0,
  });
  const [findState, setFindState] = useState<number>(FindState.FOUND);
  const searchButton = useRef<HTMLButtonElement>(null);
  const thumbsButton = useRef<HTMLButtonElement>(null);
  const searchInput = useRef<HTMLInputElement>(null);
  const searchId = useId();
  const thumbsId = useId();
  const viewportId = useId();

  useEffect(() => {
    const viewport = viewportRef.current;
    const pages = pagesRef.current;
    if (!viewport || !pages) return;
    const events = new AbortController();
    const { signal } = events;
    const eventBus = new EventBus();
    let viewer: PDFViewer | undefined;
    let loading: PDFDocumentLoadingTask | undefined;
    let positionFrame = 0;
    let selectionFrame = 0;
    let navigationVersion = 0;
    let showPosition = false;
    let previousPosition: ReaderPosition | null = null;
    let previousSelection = "";
    let deadline = 0;
    let sizeObserver: ResizeObserver | undefined;

    function dispose() {
      if (signal.aborted) return;
      window.clearTimeout(deadline);
      window.cancelAnimationFrame(positionFrame);
      window.cancelAnimationFrame(selectionFrame);
      sizeObserver?.disconnect();
      viewer?.setDocument(null);
      events.abort();
      controls.current = null;
      handlers.current.onNavigateReady(null);
      void loading?.destroy().catch(() => undefined);
    }

    function fail() {
      if (signal.aborted) return;
      dispose();
      setPdf(null);
      setFailed(true);
      handlers.current.onFailure();
    }

    function reportPosition() {
      if (!showPosition || signal.aborted) return;
      window.cancelAnimationFrame(positionFrame);
      positionFrame = window.requestAnimationFrame(() => {
        if (!viewer || !viewport) return;
        const pageNumber = viewer.currentPageNumber;
        const element = viewer.getPageView(pageNumber - 1)?.div;
        if (!element || !element.clientHeight) return;
        const position = pdfPagePosition(viewport, element, pageNumber);
        setPage(pageNumber);
        if (
          previousPosition?.page === position.page &&
          previousPosition.offset === position.offset
        )
          return;
        previousPosition = position;
        handlers.current.onPosition(position);
      });
    }

    function paint(pageNumber: number) {
      const element = viewer?.getPageView(pageNumber - 1)?.div;
      if (element)
        placePdfAnnotations(
          element,
          handlers.current.annotations.filter(
            (entry) => entry.page === pageNumber,
          ),
        );
    }

    function readSelection() {
      window.cancelAnimationFrame(selectionFrame);
      selectionFrame = window.requestAnimationFrame(() => {
        const selection = window.getSelection();
        if (!selection || !viewport) return;
        const result = selectedPdfText(viewport, selection);
        if (!result) {
          setSelectionIssue(null);
          if (previousSelection) handlers.current.onSelection(null);
          previousSelection = "";
          return;
        }
        if ("issue" in result) {
          setSelectionIssue(result.issue ?? null);
          if (previousSelection) {
            previousSelection = "";
            handlers.current.onSelection(null);
          }
          return;
        }
        setSelectionIssue(null);
        const key = JSON.stringify(result.selection);
        if (key === previousSelection) return;
        previousSelection = key;
        handlers.current.onSelection(result.selection);
      });
    }

    function clearSelection() {
      window.cancelAnimationFrame(selectionFrame);
      setSelectionIssue(null);
      if (previousSelection) handlers.current.onSelection(null);
      previousSelection = "";
    }

    async function start() {
      const source = new URL(url, window.location.href);
      if (
        source.origin !== window.location.origin ||
        !/^https?:$/.test(source.protocol)
      )
        throw new Error("invalid_pdf_origin");
      const linkService = new PDFLinkService({
        eventBus,
        externalLinkRel: "noopener noreferrer",
        ignoreDestinationZoom: true,
      });
      linkService.externalLinkEnabled = false;
      const findController = new PDFFindController({ eventBus, linkService });
      const options = {
        container: viewport!,
        viewer: pages!,
        eventBus,
        linkService,
        findController,
        annotationMode: AnnotationMode.ENABLE,
        annotationEditorMode: AnnotationEditorType.DISABLE,
        enableAutoLinking: false,
        enablePermissions: true,
        imagesRightClickMinSize: -1,
        maxCanvasPixels: 12_000_000,
        removePageBorders: true,
        abortSignal: signal,
      };
      const display = new PDFViewer(options);
      viewer = display;
      linkService.setViewer(display);
      loading = getDocument({
        url: source.href,
        enableXfa: false,
        disableAutoFetch: true,
        cMapUrl: `${assets}cmaps/`,
        standardFontDataUrl: `${assets}standard_fonts/`,
        wasmUrl: `${assets}wasm/`,
        iccUrl: `${assets}iccs/`,
        maxImageSize: 40_000_000,
      });
      const sourcePdf = await loading.promise;
      if (signal.aborted) return;
      linkService.setDocument(sourcePdf);

      async function navigate(position: ReaderPosition) {
        const version = ++navigationVersion;
        const target = Math.min(
          sourcePdf.numPages,
          Math.max(1, Math.trunc(position.page)),
        );
        const view = display.getPageView(target - 1);
        if (!view) return;
        // Mixed page sizes require the target page's own viewport for a saved
        // offset, including when that page has never been rendered in this tab.
        if (!view.pdfPage) {
          const sourcePage = await sourcePdf.getPage(target);
          if (signal.aborted || version !== navigationVersion) return;
          if (!view.pdfPage) view.setPdfPage(sourcePage);
        }
        if (!viewport || signal.aborted || version !== navigationVersion)
          return;
        display.scrollPageIntoView({
          pageNumber: target,
          ignoreDestinationZoom: true,
        });
        const element = view.div as HTMLElement;
        viewport.scrollTop +=
          element.getBoundingClientRect().top -
          viewport.getBoundingClientRect().top +
          element.getBoundingClientRect().height *
            Math.max(0, Math.min(1, position.offset));
        display.update();
        reportPosition();
      }

      const goTo = (position: ReaderPosition) => {
        void navigate(position).catch(fail);
      };
      const listen = { signal };
      eventBus.on("updateviewarea", reportPosition, listen);
      eventBus.on(
        "pagerendered",
        (event: { pageNumber: number; error?: unknown }) => {
          if (event.error && event.pageNumber === display.currentPageNumber)
            fail();
          else paint(event.pageNumber);
        },
        listen,
      );
      eventBus.on(
        "scalechanging",
        ({ scale, presetValue }: { scale: number; presetValue?: string }) => {
          setZoom({ scale, value: presetValue ?? "custom" });
        },
        listen,
      );
      eventBus.on(
        "updatefindmatchescount",
        ({ matchesCount }: { matchesCount: FindCount }) => {
          setFindCount(matchesCount);
        },
        listen,
      );
      eventBus.on(
        "updatefindcontrolstate",
        ({
          state,
          matchesCount,
        }: {
          state: number;
          matchesCount: FindCount;
        }) => {
          setFindState(state);
          setFindCount(matchesCount);
        },
        listen,
      );
      eventBus.on(
        "pagesinit",
        () => {
          void (async () => {
            display.currentScaleValue = "page-width";
            if (initialPosition.current)
              await navigate(initialPosition.current);
            await display.onePageRendered;
            if (signal.aborted) return;
            window.clearTimeout(deadline);
            controls.current = { eventBus, viewer: display, goTo };
            showPosition = true;
            setPdf(sourcePdf);
            handlers.current.onNavigateReady(goTo);
            reportPosition();
            let width = viewport!.clientWidth;
            let height = viewport!.clientHeight;
            sizeObserver = new ResizeObserver(() => {
              if (!viewport || signal.aborted) return;
              const value = display.currentScaleValue;
              const changed =
                viewport.clientWidth !== width ||
                (value === "page-fit" && viewport.clientHeight !== height);
              width = viewport.clientWidth;
              height = viewport.clientHeight;
              if (!changed || (value !== "page-width" && value !== "page-fit"))
                return;
              display.currentScaleValue = value;
              reportPosition();
            });
            sizeObserver.observe(viewport!);
          })().catch(fail);
        },
        { ...listen, once: true },
      );
      document.addEventListener("selectionchange", readSelection, listen);
      viewport!.addEventListener("pointerdown", clearSelection, listen);
      display.setDocument(sourcePdf);
    }

    deadline = window.setTimeout(fail, 45_000);
    void start().catch(fail);
    return dispose;
  }, [url, attempt]);

  useEffect(() => {
    const viewer = controls.current?.viewer;
    if (!viewer) return;
    const byPage = new Map<number, typeof annotations>();
    for (const annotation of annotations) {
      const group = byPage.get(annotation.page) ?? [];
      group.push(annotation);
      byPage.set(annotation.page, group);
    }
    for (const node of pagesRef.current?.querySelectorAll(
      ".reader-pdf-annotations",
    ) ?? []) {
      const pageNumber = Number(
        (node.parentElement as HTMLElement).dataset.pageNumber,
      );
      if (!byPage.has(pageNumber)) node.remove();
    }
    for (const [number, list] of byPage) {
      const element = viewer.getPageView(number - 1)?.div;
      if (element) placePdfAnnotations(element, list);
    }
  }, [annotations, pdf]);

  useEffect(() => {
    if (findOpen) searchInput.current?.focus();
  }, [findOpen]);

  const total = pdf?.numPages ?? 0;
  const buttonDisabled = !pdf;
  const jump = (next: number) =>
    controls.current?.goTo({ page: next, offset: 0 });
  function submitPage(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pageDraft && /^\d+$/.test(pageDraft))
      jump(Math.min(total, Math.max(1, Number(pageDraft))));
    setPageDraft(null);
  }

  function zoomBy(factor: number) {
    const viewer = controls.current?.viewer;
    if (viewer)
      viewer.currentScale = Math.min(
        maxZoom,
        Math.max(minZoom, viewer.currentScale * factor),
      );
  }

  function fit(value: Fit | "custom") {
    if (value !== "custom" && controls.current)
      controls.current.viewer.currentScaleValue = value;
  }

  function closeFind() {
    controls.current?.eventBus.dispatch("findbarclose", {
      source: searchButton.current,
    });
    setFindOpen(false);
    setSearched("");
    searchButton.current?.focus();
  }

  function runFind(previous = false) {
    const cleaned = query.trim();
    if (!cleaned) return;
    const newQuery = searched !== cleaned;
    if (newQuery) setFindCount({ current: 0, total: 0 });
    setFindState(FindState.PENDING);
    setSearched(cleaned);
    controls.current?.eventBus.dispatch("find", {
      source: searchInput.current,
      type: newQuery ? "" : "again",
      query: cleaned,
      caseSensitive: false,
      entireWord: false,
      matchDiacritics: false,
      highlightAll: true,
      findPrevious: previous,
    });
  }

  function closeThumbs() {
    setThumbsOpen(false);
    thumbsButton.current?.focus();
  }

  function keyboard(event: ReactKeyboardEvent<HTMLElement>) {
    if (
      pdf &&
      (event.ctrlKey || event.metaKey) &&
      event.key.toLowerCase() === "f"
    ) {
      event.preventDefault();
      setFindOpen(true);
      searchInput.current?.focus();
    } else if (event.key === "Escape" && (thumbsOpen || findOpen)) {
      event.preventDefault();
      event.stopPropagation();
      if (thumbsOpen) closeThumbs();
      else closeFind();
    }
  }

  const findLabel =
    searched === query.trim()
      ? findState === FindState.PENDING
        ? tr("正在搜索…", "Searching…")
        : findCount.total
          ? tr(
              `${findCount.current} / ${findCount.total} 处`,
              `${findCount.current} / ${findCount.total} matches`,
            )
          : tr("未找到", "No matches")
      : "";
  const toolLabel = (zh: string, en: string) => ({
    title: tr(zh, en),
    "aria-label": tr(zh, en),
  });

  return (
    <section
      className="reader-pdf"
      aria-label={tr("PDF 正文", "PDF document")}
      onKeyDown={keyboard}
    >
      <div
        className="reader-pdf-toolbar"
        role="group"
        aria-label={tr("PDF 工具", "PDF tools")}
      >
        <div className="reader-pdf-group">
          <button
            type="button"
            {...toolLabel("上一页", "Previous page")}
            disabled={buttonDisabled || page <= 1}
            onClick={() => jump(page - 1)}
          >
            <ChevronLeft size={18} aria-hidden="true" />
          </button>
          <form className="reader-pdf-page-form" onSubmit={submitPage}>
            <input
              type="text"
              inputMode="numeric"
              maxLength={5}
              disabled={buttonDisabled}
              aria-label={tr("当前页码", "Current page")}
              value={pdf ? (pageDraft ?? page) : ""}
              onChange={(event) => setPageDraft(event.currentTarget.value)}
              onBlur={() => setPageDraft(null)}
            />
            <span>/ {total || "—"}</span>
          </form>
          <button
            type="button"
            {...toolLabel("下一页", "Next page")}
            disabled={buttonDisabled || page >= total}
            onClick={() => jump(page + 1)}
          >
            <ChevronRight size={18} aria-hidden="true" />
          </button>
        </div>
        <div className="reader-pdf-group reader-pdf-zoom">
          <button
            type="button"
            {...toolLabel("缩小", "Zoom out")}
            disabled={buttonDisabled || zoom.scale <= minZoom}
            onClick={() => zoomBy(1 / 1.2)}
          >
            <Minus size={17} aria-hidden="true" />
          </button>
          <output aria-label={tr("缩放比例", "Zoom level")}>
            {pdf ? `${Math.round(100 * zoom.scale)}%` : "—"}
          </output>
          <button
            type="button"
            {...toolLabel("放大", "Zoom in")}
            disabled={buttonDisabled || zoom.scale >= maxZoom}
            onClick={() => zoomBy(1.2)}
          >
            <Plus size={17} aria-hidden="true" />
          </button>
          <select
            aria-label={tr("页面适应方式", "Fit mode")}
            disabled={buttonDisabled}
            value={zoom.value}
            onChange={(event) =>
              fit(event.currentTarget.value as Fit | "custom")
            }
          >
            <option value="custom" hidden>
              {tr("自定义", "Custom")}
            </option>
            <option value="page-width">{tr("适应宽度", "Fit width")}</option>
            <option value="page-fit">{tr("适应整页", "Fit page")}</option>
          </select>
        </div>
        <div className="reader-pdf-group reader-pdf-utilities">
          <button
            type="button"
            ref={searchButton}
            {...toolLabel("全文搜索", "Search PDF")}
            disabled={buttonDisabled}
            aria-expanded={findOpen}
            aria-controls={searchId}
            onClick={() => (findOpen ? closeFind() : setFindOpen(true))}
          >
            <Search size={18} aria-hidden="true" />
          </button>
          <button
            type="button"
            ref={thumbsButton}
            {...toolLabel("页面缩略图", "Page thumbnails")}
            disabled={buttonDisabled}
            aria-expanded={thumbsOpen}
            aria-controls={thumbsId}
            aria-haspopup="dialog"
            onClick={() => (thumbsOpen ? closeThumbs() : setThumbsOpen(true))}
          >
            <Grid2X2 size={17} aria-hidden="true" />
          </button>
        </div>
      </div>
      {findOpen && pdf && (
        <form
          id={searchId}
          className="reader-pdf-find"
          role="search"
          onSubmit={(event) => {
            event.preventDefault();
            runFind();
          }}
        >
          <input
            ref={searchInput}
            type="search"
            aria-label={tr("搜索 PDF 正文", "Search PDF text")}
            placeholder={tr("搜索正文…", "Find in document…")}
            maxLength={200}
            value={query}
            onChange={(event) => {
              setQuery(event.currentTarget.value);
              if (!event.currentTarget.value) {
                controls.current?.eventBus.dispatch("findbarclose", {
                  source: searchInput.current,
                });
                setSearched("");
              }
            }}
          />
          {query.trim() && <span role="status">{findLabel}</span>}
          <button
            type="button"
            {...toolLabel("上一处匹配", "Previous match")}
            disabled={!query.trim()}
            onClick={() => runFind(true)}
          >
            <ChevronUp size={18} aria-hidden="true" />
          </button>
          <button
            type="submit"
            {...toolLabel("下一处匹配", "Next match")}
            disabled={!query.trim()}
          >
            <ChevronDown size={18} aria-hidden="true" />
          </button>
          <button
            type="button"
            {...toolLabel("关闭搜索", "Close search")}
            onClick={closeFind}
          >
            <X size={18} aria-hidden="true" />
          </button>
        </form>
      )}
      {selectionIssue && (
        <p className="reader-pdf-selection-status" role="status">
          {selectionIssue === "page"
            ? tr(
                "请在同一页内选取需要标注的文字。",
                "Select text within a single page.",
              )
            : tr("选中文本过长，请缩小选区。", "Select a shorter passage.")}
        </p>
      )}
      <div className="reader-pdf-body">
        <div
          id={viewportId}
          className="reader-pdf-viewport"
          tabIndex={0}
          aria-label={tr("论文页面", "Paper pages")}
          aria-busy={!pdf && !failed}
          ref={viewportRef}
        >
          <div ref={pagesRef} className="pdfViewer" />
        </div>
        {thumbsOpen && pdf && (
          <PdfThumbnails
            id={thumbsId}
            pdf={pdf}
            current={page}
            onClose={closeThumbs}
            onJump={(target) => {
              jump(target);
              closeThumbs();
            }}
          />
        )}
        {!pdf && (
          <div className="reader-pdf-state" role={failed ? "alert" : "status"}>
            <p>
              {failed
                ? tr("本次无法显示 PDF。", "The PDF could not be displayed.")
                : tr("正在载入 PDF…", "Loading PDF…")}
            </p>
            {failed && (
              <button
                type="button"
                className="button secondary"
                onClick={() => {
                  setFailed(false);
                  setAttempt((value) => value + 1);
                }}
              >
                {tr("重试", "Retry")}
              </button>
            )}
          </div>
        )}
      </div>
    </section>
  );
}
