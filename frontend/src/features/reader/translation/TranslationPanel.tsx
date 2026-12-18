import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { ArrowLeft, ArrowRight, ChevronDown, Languages, RefreshCw } from "lucide-react";
import { Dialog } from "../../../shared/Dialog";
import SourceText from "../../paper/SourceText";
import { usePreferences } from "../../settings/preferences";
import type { ReaderSelection, ReaderSnapshot } from "../types";
import { loadTranslationEquations, type TranslationLanguage } from "./api";
import { defaultTranslationLanguage, unitLabel } from "./copy";
import { SelectionTranslationPanel } from "./SelectionTranslationPanel";
import { TranslationAllowance, TranslationLanguageField, TranslationTaskState } from "./TranslationControls";
import { TranslationText, hasLiteralEquation, type TranslationEquation } from "./TranslationText";
import { useTranslationSession } from "./useTranslationSession";

interface TranslationProps {
  snapshot: ReaderSnapshot;
  owner: number | undefined;
  page: number;
  selection: ReaderSelection | null;
  selectionRevision: number;
  visible: boolean;
  onNavigate: (page: number) => void;
  configure: () => void;
  openLogin: () => void;
}

function TranslationSection({ title, summary, open, toggle, children }: {
  title: string;
  summary: string;
  open: boolean;
  toggle: () => void;
  children: ReactNode;
}) {
  const contentId = useId();
  return <section className="reader-translation-section">
    <h3><button className="reader-translation-section-toggle" type="button" onClick={toggle}
      aria-expanded={open} aria-controls={contentId}>
      <span>{title}</span><span className="reader-translation-section-summary">{summary}</span>
      <ChevronDown size={17} aria-hidden="true" className={open ? "expanded" : ""} />
    </button></h3>
    <div id={contentId} className="reader-translation-section-body" hidden={!open}>{children}</div>
  </section>;
}

export function TranslationPanel(props: TranslationProps) {
  const { snapshot, owner } = props;
  const key = JSON.stringify([snapshot.kind, snapshot.id, snapshot.document.version, owner]);
  return <TranslationScope key={key} {...props} />;
}

function TranslationScope({ snapshot, owner, openLogin, visible, selection, selectionRevision, page, onNavigate, configure }: TranslationProps) {
  const { tr } = usePreferences();
  const document = snapshot.document;
  const [selectionOpen, setSelectionOpen] = useState(!!selection);
  const [pageOpen, setPageOpen] = useState(true);
  const [accountRevision, setAccountRevision] = useState(0);
  const refreshAccount = useCallback(() => setAccountRevision((revision) => revision + 1), []);
  const container = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    if (selectionRevision) {
      setSelectionOpen(true);
      const scroller = container.current?.closest<HTMLElement>(".reader-panel-scroll");
      if (scroller) scroller.scrollTop = 0;
    }
  }, [selectionRevision]);

  if (owner === undefined) return <div className="reader-panel-empty">
    <p>{tr("登录后可使用论文翻译。", "Sign in to translate papers.")}</p>
    <button className="button secondary" type="button" onClick={openLogin}>{tr("登录", "Sign in")}</button>
  </div>;
  if (!document.version || document.format === "unavailable") return <p className="reader-translation-muted">
    {tr("当前没有可翻译的阅读材料。", "No reading material is available for translation.")}
  </p>;
  const pageTitle = document.format === "pdf" ? tr("整页翻译", "Page translation") :
    document.format === "html" ? tr("段落翻译", "Paragraph translation") : tr("摘要翻译", "Abstract translation");
  return <div className="reader-translation-stack" ref={container} aria-label={tr("论文翻译", "Paper translation")}>
    <TranslationSection title={tr("划词翻译", "Selection translation")}
      summary={selection ? unitLabel(document.format, selection.page, tr) : tr("未选择", "No selection")}
      open={selectionOpen} toggle={() => setSelectionOpen((value) => !value)}>
      {selection ? <SelectionTranslationPanel snapshot={snapshot} owner={owner} selection={selection}
        visible={visible && selectionOpen} showAllowance={!pageOpen} accountRevision={accountRevision} onChanged={refreshAccount} configure={configure} />
        : <p className="reader-translation-muted">{tr("选中原文中的词语或段落后，点击翻译。", "Select text in the paper and choose Translate.")}</p>}
    </TranslationSection>
    <TranslationSection title={pageTitle} summary={unitLabel(document.format, page, tr)}
      open={pageOpen} toggle={() => setPageOpen((value) => !value)}>
      <PageTranslationScope snapshot={snapshot} owner={owner} version={document.version} page={page}
        onNavigate={onNavigate} configure={configure} visible={visible && pageOpen}
        preserveScroll={selectionOpen && !!selection} accountRevision={accountRevision} onChanged={refreshAccount} />
    </TranslationSection>
  </div>;
}

interface PageProps {
  snapshot: ReaderSnapshot;
  owner: number;
  version: string;
  page: number;
  visible: boolean;
  preserveScroll: boolean;
  accountRevision: number;
  onChanged: () => void;
  onNavigate: (page: number) => void;
  configure: () => void;
}

function PageTranslationScope(props: PageProps) {
  const { document } = props.snapshot;
  const sourceSample = document.text || document.blocks?.[0]?.text || props.snapshot.title;
  const [language, setLanguage] = useState(() => defaultTranslationLanguage(sourceSample));
  return <PageTranslationContent key={language} {...props} language={language} setLanguage={setLanguage} />;
}

/** Fetch actual equation pixels only for a visible saved PDF translation that includes literal math. */
function useEquationImages(target: ReaderSnapshot, owner: number, version: string, language: TranslationLanguage, page: number, text: string | undefined, visible: boolean) {
  const { kind, id } = target;
  const cache = useRef(new Map<string, TranslationEquation[]>());
  const key = text && target.document.format === "pdf" && hasLiteralEquation(text) ? page + "\u0000" + text : null;
  const [result, setResult] = useState<{ key: string; equations: TranslationEquation[] } | null>(null);
  useEffect(() => {
    if (!key || !visible) return;
    const cached = cache.current.get(key);
    if (cached) {
      setResult({ key, equations: cached });
      return;
    }
    const request = new AbortController();
    const timeout = window.setTimeout(() => request.abort(), 15000);
    void loadTranslationEquations({ kind, id }, owner, version, language, page, request.signal)
      .then(({ equations }) => {
        if (request.signal.aborted) return;
        cache.current.set(key, equations);
        if (cache.current.size > 4) cache.current.delete(cache.current.keys().next().value!);
        setResult({ key, equations });
      })
      .catch(() => { /* Keep the saved literal math readable if the original crop cannot be obtained. */ })
      .finally(() => window.clearTimeout(timeout));
    return () => { request.abort(); window.clearTimeout(timeout); };
  }, [kind, id, owner, version, language, page, key, visible]);
  return key && result?.key === key ? result.equations : undefined;
}

function OriginalTranslationSource({ text }: { text: string }) {
  const { tr } = usePreferences();
  const [open, setOpen] = useState(false);
  return <details className="reader-translation-original" onToggle={(event) => setOpen(event.currentTarget.open)}>
    <summary>{tr("对应原文", "Corresponding source text")}</summary>
    {open && <SourceText text={text} />}
  </details>;
}

function PageTranslationContent({ snapshot, owner, version, language, setLanguage, page, onNavigate, configure, visible, preserveScroll, accountRevision, onChanged }: PageProps & {
  language: TranslationLanguage;
  setLanguage: (language: TranslationLanguage) => void;
}) {
  const { tr } = usePreferences();
  const { format, page_count, blocks, text } = snapshot.document;
  const session = useTranslationSession({ target: snapshot, owner, version, language, page, enabled: visible, accountRevision, onChanged });
  const { overview, loading, loadError, busy, active } = session;
  const current = overview?.page === page ? overview : null;
  const translation = current?.translation;
  const total = overview?.total_pages ?? page_count ?? blocks?.length ?? 1;
  const translated = overview?.translated_pages.length ?? 0;
  const unavailable = overview?.unavailable_pages.length ?? 0;
  const remaining = Math.max(0, total - translated - unavailable);
  const pageUnavailable = current?.unavailable_pages.includes(page);
  const allowed = !!current?.configured && current.budget.remaining > 0 && !busy && !active && !loading && !loadError;
  const fullText = format === "pdf" || format === "html";
  const pageUnit = unitLabel(format, page, tr);
  const pageButton = format === "pdf" ? tr("翻译本页", "Translate page") : format === "html" ? tr("翻译本段", "Translate paragraph")
    : format === "excerpt" ? tr("翻译摘要节选", "Translate abstract excerpt") : tr("翻译摘要", "Translate abstract");
  const [confirming, setConfirming] = useState(false);
  const closeConfirm = useCallback(() => setConfirming(false), []);
  const sourceText = translation?.source_text || blocks?.[page - 1]?.text || (!fullText ? text : undefined);
  const panel = useRef<HTMLDivElement>(null);
  const equations = useEquationImages(snapshot, owner, version, language, page, translation?.text, visible);

  useLayoutEffect(() => {
    if (!visible || preserveScroll) return;
    const scroller = panel.current?.closest<HTMLElement>(".reader-panel-scroll");
    if (scroller) scroller.scrollTop = 0;
  }, [page, language, visible, preserveScroll]);
  useEffect(() => { if (!visible) setConfirming(false); }, [visible]);

  return <div className="reader-translation" ref={panel}>
    <div className="reader-translation-toolbar reader-translation-page-toolbar">
      <TranslationLanguageField language={language} onChange={setLanguage} disabled={active || busy} />
      <div className="reader-translation-position">
        {fullText && <button className="icon-button" type="button" disabled={page <= 1} onClick={() => onNavigate(page - 1)} aria-label={tr("上一处原文", "Previous source unit")}><ArrowLeft size={18} /></button>}
        <strong>{pageUnit}{fullText && " / " + total}</strong>
        {fullText && <button className="icon-button" type="button" disabled={page >= total} onClick={() => onNavigate(page + 1)} aria-label={tr("下一处原文", "Next source unit")}><ArrowRight size={18} /></button>}
      </div>
      <button className="icon-button" type="button" disabled={loading} onClick={session.refresh}
        aria-label={tr("刷新翻译状态", "Refresh translation status")} title={tr("刷新翻译状态", "Refresh translation status")}><RefreshCw size={17} /></button>
    </div>
    <TranslationAllowance overview={overview} configure={configure} />
    {overview && <div className="reader-translation-progress">
      <div>
        <span>{format === "pdf" ? tr("已翻译 " + translated + " / " + total + " 页", "Translated " + translated + " / " + total + " pages")
          : format === "html" ? tr("已翻译 " + translated + " / " + total + " 段", "Translated " + translated + " / " + total + " paragraphs")
            : format === "excerpt" ? translated ? tr("节选已翻译", "Excerpt translated") : tr("节选待翻译", "Excerpt pending")
              : translated ? tr("摘要已翻译", "Abstract translated") : tr("摘要待翻译", "Abstract pending")}</span>
        {unavailable > 0 && <span>{tr("无法提取文字 " + unavailable + (format === "pdf" ? " 页" : " 段"), unavailable + " without extractable text")}</span>}
      </div>
      <progress value={translated} max={Math.max(1, total)} aria-label={tr("翻译完成进度", "Translation progress")} />
    </div>}
    {format === "html" && blocks?.[page - 1]?.heading && <p className="reader-translation-heading">{blocks[page - 1].heading}</p>}
    {(!translation && !pageUnavailable || fullText && total > 1 && remaining > 0) && <div className="reader-translation-actions">
      {!translation && !pageUnavailable && <button className="button primary" type="button" disabled={!allowed} onClick={() => void session.submit({ mode: "page", page })}>
        <Languages size={17} />{pageButton}
      </button>}
      {fullText && total > 1 && remaining > 0 && <button className="button secondary" type="button" disabled={!allowed} onClick={() => setConfirming(true)}>
        {translated > 0 ? tr("翻译剩余内容", "Translate remaining") : tr("翻译全文", "Translate full text")}
      </button>}
    </div>}
    {overview?.configured && overview.budget.remaining <= 0 && <p className="reader-translation-muted">{tr("今日请求额度已用尽。", "Today's request allowance is exhausted.")}</p>}
    <TranslationTaskState session={session} format={format} configure={configure} hideCompleted={!!translation} />
    {visible && translation ? <article className="reader-translation-result" key={page + ":" + language}>
      <h3>{tr("译文", "Translation")}</h3>
      <TranslationText text={translation.text} equations={equations} />
    </article> : visible && !loadError && <p className="reader-translation-empty" role="status">
      {loading && !current ? tr("正在读取翻译…", "Loading translation…")
        : pageUnavailable ? tr("这部分没有可提取的文字。", "This part has no extractable text.")
          : active ? tr("翻译任务正在执行。", "A translation job is in progress.") : tr("当前内容尚未翻译。", "This content has not been translated yet.")}
    </p>}
    {visible && sourceText && <OriginalTranslationSource key={"source:" + page + ":" + language} text={sourceText} />}
    {visible && confirming && <Dialog label={tr("确认全文翻译", "Confirm full-text translation")} className="reader-translation-dialog" onClose={closeConfirm}>
      <h2>{translated > 0 ? tr("翻译剩余内容", "Translate remaining content") : tr("全文翻译", "Full-text translation")}</h2>
      <p>{format === "pdf" ? tr("待翻译 " + remaining + " 页。", remaining + " pages to translate.") : tr("待翻译 " + remaining + " 段。", remaining + " paragraphs to translate.")}</p>
      <dl className="reader-translation-confirm-data">
        <div><dt>{tr("预计模型请求", "Estimated model requests")}</dt><dd>{remaining ? 1 : 0}</dd></div>
        <div><dt>{tr("今日剩余额度", "Requests left today")}</dt><dd>{overview?.budget.remaining ?? 0} / {overview?.budget.limit ?? 0}</dd></div>
      </dl>
      <p className="reader-translation-muted">{tr("本次请求只处理尚未翻译且可提取文字的内容。", "This request covers untranslated material with extractable text.")}</p>
      <div className="reader-translation-actions">
        <button type="button" className="button primary" disabled={!allowed || remaining === 0} onClick={() => { closeConfirm(); void session.submit({ mode: "all" }); }}>{tr("确认翻译", "Confirm translation")}</button>
        <button type="button" className="button secondary" onClick={closeConfirm}>{tr("取消", "Cancel")}</button>
      </div>
    </Dialog>}
  </div>;
}
