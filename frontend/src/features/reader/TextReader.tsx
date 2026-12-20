import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { ChevronDown, ChevronUp, Search } from "lucide-react";
import { usePreferences } from "../settings/preferences";
import type { ReaderBlock, ReaderPosition, ReaderSurfaceActions } from "./types";

const SEARCH_LIMIT = 1000;

interface Match {
  page: number;
  start: number;
  end: number;
  index: number;
}

interface Span {
  start: number;
  end: number;
  match?: number;
  annotationId?: string;
}

function findMatches(blocks: ReaderBlock[], query: string) {
  if (!query) return [];
  const expression = new RegExp(query.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "giu");
  const matches: Match[] = [];
  for (const [page, block] of blocks.entries()) {
    for (const match of block.text.matchAll(expression)) {
      matches.push({ page: page + 1, start: match.index, end: match.index + match[0].length, index: matches.length });
      if (matches.length > SEARCH_LIMIT) return matches;
    }
  }
  return matches;
}

function renderSpans(text: string, spans: Span[], current: number) {
  if (!spans.length) return text;
  const boundaries = new Set([0, text.length]);
  for (const { start, end } of spans) { boundaries.add(start); boundaries.add(end); }
  const points = [...boundaries].sort((a, b) => a - b);
  return points.slice(0, -1).map((start, index) => {
    const end = points[index + 1];
    const overlap = spans.filter((span) => span.start < end && span.end > start);
    const hit = overlap.find((span) => span.match !== undefined);
    const marked = overlap.find((span) => span.annotationId);
    const value = text.slice(start, end);
    return hit || marked ? <mark key={start} data-text-match={hit?.match} data-reader-annotation={marked?.annotationId}
      className={hit?.match === current ? "reader-text-hit-active" : undefined}>{value}</mark> : value;
  });
}

export function TextReader({ blocks, heading, annotatable, initialPosition, annotations, onPosition, onSelection, onNavigateReady }: ReaderSurfaceActions & {
  blocks: ReaderBlock[];
  heading: string;
  annotatable: boolean;
}) {
  const { tr } = usePreferences();
  const scroller = useRef<HTMLDivElement>(null);
  const article = useRef<HTMLElement>(null);
  const sections = useRef<(HTMLElement | null)[]>([]);
  const savedPosition = useRef(initialPosition);
  const [input, setInput] = useState("");
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const found = useMemo(() => findMatches(blocks, query), [blocks, query]);
  const matches = useMemo(() => found.slice(0, SEARCH_LIMIT), [found]);
  const spans = useMemo(() => {
    const byPage = new Map<number, Span[]>();
    function append(page: number, span: Span) {
      const entries = byPage.get(page) ?? [];
      entries.push(span);
      byPage.set(page, entries);
    }
    for (const value of matches) append(value.page, { ...value, match: value.index });
    for (const value of annotations) {
      const text = blocks[value.page - 1]?.text;
      if (!text || value.start == null || value.end == null) continue;
      const characters = Array.from(text);
      const start = characters.slice(0, value.start).join("").length;
      const end = start + characters.slice(value.start, value.end).join("").length;
      if (start < end) append(value.page, { start, end, annotationId: value.id });
    }
    return byPage;
  }, [blocks, matches, annotations]);

  const navigate = useCallback(({ page, offset, annotationId }: ReaderPosition) => {
    if (annotationId) {
      const mark = article.current?.querySelector(`[data-reader-annotation="${CSS.escape(annotationId)}"]`);
      if (mark) { mark.scrollIntoView({ block: "center" }); return; }
    }
    const element = sections.current[page - 1];
    const viewport = scroller.current;
    if (!element || !viewport) return;
    viewport.scrollTop += element.getBoundingClientRect().top - viewport.getBoundingClientRect().top + offset * element.offsetHeight;
  }, []);

  useLayoutEffect(() => {
    if (savedPosition.current) navigate(savedPosition.current);
    onNavigateReady(navigate);
    return () => onNavigateReady(null);
  }, [navigate, onNavigateReady]);

  useEffect(() => {
    if (!matches.length) return;
    const mark = article.current?.querySelector(`[data-text-match="${active}"]`);
    mark?.scrollIntoView({ block: "center" });
  }, [active, matches]);

  useEffect(() => {
    function selectionChanged() {
      const selection = window.getSelection();
      if (!selection?.rangeCount || selection.isCollapsed) return onSelection(null);
      const range = selection.getRangeAt(0);
      const element = range.startContainer.parentElement?.closest<HTMLElement>("[data-reader-text]");
      if (!element || !article.current?.contains(element) || !element.contains(range.endContainer)) return onSelection(null);
      const page = Number(element.dataset.readerText);
      const before = document.createRange();
      before.selectNodeContents(element);
      before.setEnd(range.startContainer, range.startOffset);
      const start = Array.from(before.toString()).length;
      const quote = range.toString();
      const length = Array.from(quote).length;
      onSelection(quote.trim() && length <= 3000 ? { page, quote, rects: [], start, end: start + length } : null);
    }
    document.addEventListener("selectionchange", selectionChanged);
    return () => document.removeEventListener("selectionchange", selectionChanged);
  }, [onSelection]);

  function recordPosition() {
    const viewport = scroller.current;
    if (!viewport || !annotatable) return;
    const top = viewport.getBoundingClientRect().top;
    const index = sections.current.findIndex((element) => element && element.getBoundingClientRect().bottom > top + 4);
    const element = sections.current[index];
    if (element) onPosition({
      page: index + 1,
      offset: Math.min(1, Math.max(0, (top - element.getBoundingClientRect().top) / Math.max(1, element.offsetHeight))),
    });
  }

  function search(event: FormEvent) {
    event.preventDefault();
    const next = input.trim();
    if (next === query && matches.length) setActive((active + 1) % matches.length);
    else { setActive(0); setQuery(next); }
  }

  return (
    <section className="reader-text-surface">
      <form className="reader-text-search" onSubmit={search} role="search">
        <label className="reader-text-search-field">
          <Search size={17} aria-hidden="true" />
          <input type="search" value={input} maxLength={120}
            aria-label={tr("在原文中查找", "Find in text")} placeholder={tr("在原文中查找", "Find in text")}
            onChange={(event) => {
              setInput(event.target.value);
              if (!event.target.value) { setQuery(""); setActive(0); }
            }} />
        </label>
        {query && <span className="reader-search-count" aria-live="polite">{matches.length
          ? `${active + 1} / ${matches.length}${found.length > SEARCH_LIMIT ? "+" : ""}`
          : tr("无匹配", "No matches")}</span>}
        <button className="icon-button" type="button" disabled={!matches.length}
          aria-label={tr("上一处匹配", "Previous match")}
          onClick={() => setActive((active + matches.length - 1) % matches.length)}><ChevronUp size={17} /></button>
        <button className="icon-button" type="submit" disabled={!input.trim()}
          aria-label={tr("查找下一处", "Find next")}><ChevronDown size={17} /></button>
      </form>
      <div className="reader-text-scroll" ref={scroller} tabIndex={0} onScroll={recordPosition}
        aria-label={heading}>
        <article className="reader-text-article" ref={article} aria-label={heading}>
          {blocks.map((block, index) => (
            <section key={block.id} ref={(element) => { sections.current[index] = element; }}>
              {block.heading && block.heading !== blocks[index - 1]?.heading && <h2>{block.heading}</h2>}
              <p data-reader-text={index + 1}>{renderSpans(block.text, spans.get(index + 1) ?? [], active)}</p>
            </section>
          ))}
        </article>
      </div>
    </section>
  );
}
