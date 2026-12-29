import { lazy, Suspense, useCallback, useEffect, useRef, useState, type KeyboardEvent } from "react";
import {
  ArrowLeft, Download, ExternalLink, Highlighter, Languages, Link2, Maximize, MessageSquareText, Minimize,
  NotebookPen, PanelRightClose, PanelRightOpen, X,
} from "lucide-react";
import { ApiError } from "../../shared/api";
import { Dialog } from "../../shared/Dialog";
import { useAuth } from "../auth/AuthProvider";
import { usePreferences } from "../settings/preferences";
import { addAnnotation, deleteAnnotation, loadReader, prepareReader, savePaperNote, setPaperRead } from "./api";
import { LinkPdfDialog } from "./LinkPdfDialog";
import { ReaderChat } from "./ReaderAssist";
import { PaperReview } from "../paper/PaperReview";
import { ReadingGuide } from "./ReadingGuide";
import { ReaderNotes } from "./ReaderNotes";
import { ReaderOriginal } from "./ReaderOriginal";
import type { ReaderAnnotation, ReaderPosition, ReaderSelection, ReaderSnapshot, ReaderTarget } from "./types";
import { useAutosave } from "./useAutosave";
import "./reader.css";

const TranslationPanel = lazy(() => import("./translation").then((module) => ({ default: module.TranslationPanel })));
const narrowScreen = "(max-width: 850px)";
const tabNames = ["analysis", "translation", "chat", "notes"] as const;
type Tab = typeof tabNames[number];

interface ReaderProps {
  target: ReaderTarget;
  onClose: () => void;
  onConfigure: () => void;
  onNoteSaved: () => void;
}

function externalLink(url?: string | null) {
  try {
    const value = new URL(url ?? "");
    return ["https:", "http:"].includes(value.protocol) && !value.username && !value.password ? value.href : null;
  } catch {
    return null;
  }
}

export function ReaderPage(props: ReaderProps) {
  const { user, openLogin } = useAuth();
  const login = useRef(openLogin);
  login.current = openLogin;
  const signIn = useCallback(() => {
    if (document.fullscreenElement) {
      void document.exitFullscreen().catch(() => {}).finally(() => login.current());
    } else login.current();
  }, []);
  const owner = user ? Number(user.id) : undefined;
  return <ReaderSession key={user?.id ?? "guest"} {...props} owner={owner} signIn={signIn} />;
}

function ReaderSession({ target, onClose, onConfigure, onNoteSaved, owner, signIn }: ReaderProps & {
  owner?: number;
  signIn: () => void;
}) {
  const { locale, tr } = usePreferences();
  const [snapshot, setSnapshot] = useState<ReaderSnapshot | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [skipPdf, setSkipPdf] = useState(false);
  const [failedPdf, setFailedPdf] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [narrow, setNarrow] = useState(() => matchMedia(narrowScreen).matches);
  const [panel, setPanel] = useState(() => !matchMedia(narrowScreen).matches);
  const [full, setFull] = useState(false);
  const [tab, setTab] = useState<Tab>("analysis");
  const [activeChat, setActiveChat] = useState(false);
  const [activeTranslation, setActiveTranslation] = useState(false);
  const [prompt, setPrompt] = useState<{ revision: number; text: string }>();
  const [selection, setSelection] = useState<ReaderSelection | null>(null);
  const [visiblePage, setVisiblePage] = useState<{ version: string | null; page: number }>();
  const [translationDraft, setTranslationDraft] = useState<{ version: string; selection: ReaderSelection; revision: number } | null>(null);
  const [linkOpen, setLinkOpen] = useState(false);
  const [annotationDraft, setAnnotationDraft] = useState<ReaderSelection | null>(null);
  const [annotationText, setAnnotationText] = useState("");
  const [draft, setDraft] = useState("");
  const [mutating, setMutating] = useState(false);
  const [actionError, setActionError] = useState("");
  const reader = useRef<HTMLElement>(null);
  const back = useRef<HTMLButtonElement>(null);
  const initialNote = useRef(false);
  const navigateAnchor = useRef<((position: ReaderPosition) => void) | null>(null);
  const progressFlush = useRef<(() => Promise<boolean>) | null>(null);
  const alive = useRef(false);
  const inFlight = useRef(false);
  const leaving = useRef(false);
  const targetId = snapshot?.id ?? target.id;
  const targetKind = target.kind;
  const translate = useRef(tr);
  translate.current = tr;

  const writeNote = useCallback(async (text: string) => {
    if (owner === undefined) return;
    await savePaperNote({ id: targetId, kind: targetKind }, owner, text);
    onNoteSaved();
  }, [owner, targetId, targetKind, onNoteSaved]);
  const note = useAutosave<string>("", writeNote, 750);

  useEffect(() => {
    alive.current = true;
    const viewport = matchMedia(narrowScreen);
    const resize = (event: MediaQueryListEvent) => setNarrow(event.matches);
    const fullscreenChanged = () => setFull(document.fullscreenElement === reader.current);
    viewport.addEventListener("change", resize);
    document.addEventListener("fullscreenchange", fullscreenChanged);
    back.current?.focus();
    return () => {
      alive.current = false;
      viewport.removeEventListener("change", resize);
      document.removeEventListener("fullscreenchange", fullscreenChanged);
    };
  }, []);

  useEffect(() => {
    if (target.kind === "local" && owner === undefined) { setLoading(false); return; }
    const controller = new AbortController();
    let current = true;
    const timeout = window.setTimeout(() => controller.abort(), 120_000);
    const value = { id: target.id, kind: target.kind };
    setLoading(true);
    setError("");
    void (async () => {
      try {
        const initial = await loadReader(value, skipPdf, controller.signal, owner);
        if (!current) return;
        setSnapshot(initial);
        if (!initialNote.current) {
          initialNote.current = true;
          note.seed(initial.note);
          setDraft(initial.note);
        }
        if (target.kind === "cloud" && initial.can_prepare) {
          const result = await prepareReader(value, skipPdf, controller.signal, owner);
          if (current) setSnapshot(result);
        }
      } catch (failure) {
        if (!current) return;
        const t = translate.current;
        setError(failure instanceof ApiError && failure.status === 401
          ? t("登录状态已变化，请重新登录。", "Your session changed. Sign in again.")
          : failure instanceof ApiError && failure.code === "reader_busy"
            ? t("全文正在准备，可以稍后重试。", "The full text is being prepared. Try again shortly.")
            : t("暂时无法取得论文材料。", "The paper material could not be loaded."));
      } finally {
        clearTimeout(timeout);
        if (current) setLoading(false);
      }
    })();
    return () => {
      current = false;
      controller.abort();
      clearTimeout(timeout);
    };
  }, [target.id, target.kind, owner, skipPdf, attempt, note.seed]);

  const closeLink = useCallback(() => setLinkOpen(false), []);
  const onPageChange = useCallback((version: string | null, page: number) => {
    setVisiblePage((previous) => previous && previous.version === version && previous.page === page ? previous : { version, page });
  }, []);
  const navigatePage = useCallback((page: number) => navigateAnchor.current?.({ page, offset: 0 }), []);
  const closeAnnotation = useCallback(() => { if (!inFlight.current) setAnnotationDraft(null); }, []);
  const registerProgress = useCallback((flush: (() => Promise<boolean>) | null) => { progressFlush.current = flush; }, []);
  const registerNavigator = useCallback((navigate: ((position: ReaderPosition) => void) | null) => { navigateAnchor.current = navigate; }, []);
  const pdfFailure = useCallback(() => {
    setSelection(null);
    setTranslationDraft(null);
    if (targetKind === "cloud" && !skipPdf) setSkipPdf(true);
    else setFailedPdf(true);
  }, [targetKind, skipPdf]);

  async function close(configure = false) {
    if (leaving.current) return;
    leaving.current = true;
    if (!await note.flush()) {
      setTab("notes");
      setPanel(true);
      leaving.current = false;
      return;
    }
    await progressFlush.current?.();
    if (!alive.current) return;
    if (configure) onConfigure();
    else onClose();
  }

  function retry() {
    setSkipPdf(false);
    setFailedPdf(false);
    setSelection(null);
    setTranslationDraft(null);
    setAttempt((value) => value + 1);
  }

  function chooseTab(value: Tab) {
    setTab(value);
    setPanel(true);
    if (value === "chat") setActiveChat(true);
    if (value === "translation") setActiveTranslation(true);
  }

  function tabKeys(event: KeyboardEvent<HTMLButtonElement>) {
    const index = tabNames.indexOf(tab);
    let next: Tab;
    if (event.key === "ArrowRight") next = tabNames[(index + 1) % tabNames.length];
    else if (event.key === "ArrowLeft") next = tabNames[(index + tabNames.length - 1) % tabNames.length];
    else if (event.key === "Home") next = tabNames[0];
    else if (event.key === "End") next = tabNames[tabNames.length - 1];
    else return;
    event.preventDefault();
    chooseTab(next);
    document.getElementById(`reader-tab-${next}`)?.focus();
  }

  async function mutate(operation: () => Promise<void>) {
    if (inFlight.current) return false;
    inFlight.current = true;
    setMutating(true);
    setActionError("");
    try {
      await operation();
      return true;
    } catch (failure) {
      if (!alive.current) return false;
      if (failure instanceof ApiError && failure.status === 401) signIn();
      setActionError(tr("保存未完成，请重试。", "The change could not be saved. Please retry."));
      return false;
    } finally {
      inFlight.current = false;
      if (alive.current) setMutating(false);
    }
  }

  function markRead() {
    if (!snapshot || owner === undefined) return;
    void mutate(async () => {
      const value = await setPaperRead(snapshot, owner, !snapshot.is_read);
      if (alive.current) setSnapshot((previous) => previous && { ...previous, ...value });
    });
  }

  function highlight(value: ReaderSelection, text: string) {
    if (owner === undefined) { signIn(); return; }
    const version = snapshot?.document.version;
    if (!snapshot || !version) return;
    void mutate(async () => {
      const annotation = await addAnnotation(snapshot, owner, version, value, text.trim());
      if (!alive.current) return;
      setSnapshot((current) => current?.document.version === version
        ? { ...current, annotations: [...current.annotations, annotation] } : current);
      setAnnotationDraft(null);
      setSelection(null);
      window.getSelection()?.removeAllRanges();
    });
  }

  function removeAnnotation(id: string) {
    if (!snapshot || owner === undefined) return Promise.resolve(false);
    return mutate(async () => {
      await deleteAnnotation(snapshot, owner, id);
      if (alive.current) setSnapshot((current) => current && { ...current, annotations: current.annotations.filter((item) => item.id !== id) });
    });
  }

  function locate(annotation: ReaderAnnotation) {
    if (narrow) setPanel(false);
    const offset = annotation.rects.length ? Math.max(0, Math.min(...annotation.rects.map((rect) => rect.y)) - 0.07) : 0;
    requestAnimationFrame(() => navigateAnchor.current?.({ page: annotation.page, offset, annotationId: annotation.id }));
  }

  function ask(value: ReaderSelection) {
    if (owner === undefined) { signIn(); return; }
    const place = snapshot?.document.format === "pdf"
      ? tr(`第 ${value.page} 页`, `page ${value.page}`)
      : tr(`原文段落 ${value.page}`, `text block ${value.page}`);
    setPrompt((previous) => ({
      revision: (previous?.revision ?? 0) + 1,
      text: tr(`请解释${place}中的这段原文。\n\n${value.quote}`, `Please explain this passage from ${place}.\n\n${value.quote}`),
    }));
    chooseTab("chat");
    setSelection(null);
    window.getSelection()?.removeAllRanges();
  }

  function translateSelection(value: ReaderSelection) {
    if (owner === undefined) { signIn(); return; }
    const version = snapshot?.document.version;
    if (!version) return;
    setTranslationDraft((previous) => ({ version, selection: value, revision: (previous?.revision ?? 0) + 1 }));
    chooseTab("translation");
    setSelection(null);
    window.getSelection()?.removeAllRanges();
  }

  async function fullscreen() {
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else await reader.current?.requestFullscreen();
    } catch { setActionError(tr("当前窗口无法进入全屏。", "Fullscreen is unavailable in this window.")); }
  }

  const source = snapshot?.document;
  const currentPage = visiblePage && visiblePage.version === source?.version
    ? visiblePage.page : snapshot?.progress?.page ?? 1;
  const canAnnotate = source?.format === "pdf" || source?.format === "html";
  const title = (locale === "zh" ? snapshot?.title_zh || snapshot?.title : snapshot?.title) || tr("论文阅读", "Paper reader");
  const original = externalLink(snapshot?.source_url || source?.source_url);
  const download = source?.format === "pdf" && source.pdf_url?.startsWith("/api/v1/") ? source.pdf_url : null;
  const scope = source && {
    pdf: tr("PDF 原文", "PDF"),
    html: tr("HTML 正文", "HTML full text"),
    abstract: tr("完整摘要", "Full abstract"),
    excerpt: tr("摘要节选", "Abstract excerpt"),
    unavailable: tr("全文未取得", "Full text unavailable"),
  }[source.format];
  const readsLocal = !!snapshot?.linked_pdf && source?.format === "pdf" && !skipPdf;
  const analysisId = readsLocal ? snapshot!.linked_pdf!.id : targetId;
  const chatTitle = readsLocal ? snapshot!.linked_pdf!.title : snapshot?.title || title;
  const labels = {
    analysis: tr("技术解读", "Technical review"),
    translation: tr("翻译", "Translation"),
    chat: tr("AI 对话", "AI chat"),
    notes: tr("我的笔记", "My notes"),
  };
  const changeLink = owner !== undefined ? () => setLinkOpen(true) : signIn;
  const showError = error || actionError;

  return (
    <main className="reader-shell" ref={reader} aria-label={tr("论文阅读器", "Paper reader")}>
      <header className="reader-header">
        <button className="icon-button reader-back" ref={back} type="button" onClick={() => void close()}
          aria-label={tr("退出阅读", "Close reader")} title={tr("退出阅读", "Close reader")}>
          <ArrowLeft size={21} aria-hidden="true" />
        </button>
        <div className="reader-identity">
          <h1 title={title}>{title}</h1>
          {scope && <span>{readsLocal ? tr("已关联 PDF", "Linked PDF") : scope}</span>}
        </div>
        <div className="reader-header-actions">
          {download && <a className="icon-button" href={download} download={source?.download_name ?? ""}
            aria-label={tr("下载 PDF", "Download PDF")} title={tr("下载 PDF", "Download PDF")}><Download size={19} /></a>}
          {original && <a className="icon-button" href={original} target="_blank" rel="noreferrer"
            aria-label={tr("论文原页", "Source page")} title={tr("论文原页", "Source page")}><ExternalLink size={18} /></a>}
          {target.kind === "cloud" && snapshot && <button className="icon-button" type="button" onClick={changeLink}
            aria-label={tr("关联本地 PDF", "Link a local PDF")} title={tr("关联本地 PDF", "Link a local PDF")} disabled={loading}>
            <Link2 size={19} />
          </button>}
          {document.fullscreenEnabled && <button className="icon-button reader-fullscreen" type="button" onClick={() => void fullscreen()}
            aria-label={full ? tr("退出全屏", "Exit fullscreen") : tr("全屏", "Fullscreen")} title={full ? tr("退出全屏", "Exit fullscreen") : tr("全屏", "Fullscreen")}>
            {full ? <Minimize size={18} /> : <Maximize size={18} />}
          </button>}
          <button className="icon-button reader-panel-toggle" type="button" aria-expanded={panel} aria-controls="reader-assistance"
            aria-label={panel ? tr("收起辅助面板", "Hide reading tools") : tr("展开辅助面板", "Show reading tools")}
            title={panel ? tr("收起辅助面板", "Hide reading tools") : tr("展开辅助面板", "Show reading tools")}
            onClick={() => setPanel((value) => !value)}>{panel ? <PanelRightClose size={20} /> : <PanelRightOpen size={20} />}</button>
        </div>
      </header>
      {showError && <div className="reader-notice reader-error" role="alert">{showError}
        {error && <button className="reader-text-button" type="button" onClick={retry}>{tr("重试", "Retry")}</button>}
        {!error && <button className="icon-button" type="button" aria-label={tr("关闭提示", "Dismiss notice")} onClick={() => setActionError("")}><X size={16} /></button>}
      </div>}
      <div className={`reader-layout${panel ? " has-panel" : ""}${panel && tab === "translation" ? " is-translation" : ""}`}>
        <div className="reader-main" inert={panel && narrow && tab !== "translation"}>
          {target.kind === "local" && owner === undefined ? <div className="reader-placeholder">
            <p>{tr("登录后可阅读自己的 PDF。", "Sign in to read your uploaded PDF.")}</p>
            <button className="button primary" type="button" onClick={signIn}>{tr("登录", "Sign in")}</button>
          </div> : loading ? <div className="reader-placeholder" role="status">
            {tr("正在读取原文…", "Loading the paper…")}
          </div> : snapshot ? <>
            {(source?.format === "abstract" || source?.format === "excerpt" || source?.format === "unavailable" || failedPdf) && <div className="reader-notice">
              <span>{failedPdf ? tr("无法打开上传的 PDF。", "Unable to open the uploaded PDF.") : tr("当前未取得可站内阅读的全文。", "Full text is unavailable in the reader.")}</span>
              {original && <a href={original} target="_blank" rel="noreferrer">{tr("打开原站", "Open source page")}</a>}
              {target.kind === "cloud" && <button className="reader-text-button" type="button" onClick={changeLink}>{tr("关联 PDF", "Link PDF")}</button>}
              {(skipPdf || failedPdf) && <button className="reader-text-button" type="button" onClick={retry}>{tr("重试 PDF", "Retry PDF")}</button>}
            </div>}
            <ReaderOriginal key={`${targetId}:${source?.version ?? source?.format}:${attempt}`} snapshot={snapshot} owner={owner}
              onSelection={setSelection} onPageChange={onPageChange} registerFlush={registerProgress} onNavigateReady={registerNavigator}
              onPdfFailure={pdfFailure} failedPdf={failedPdf} />
          </> : <div className="reader-placeholder">
            <p>{tr("论文材料暂时无法打开。", "The paper could not be opened.")}</p>
            <button className="button secondary" type="button" onClick={owner === undefined ? signIn : retry}>{owner === undefined ? tr("登录", "Sign in") : tr("重试", "Retry")}</button>
          </div>}
          {selection && !loading && !!source?.version && !failedPdf && <div className="reader-selection" aria-label={tr("选中文字操作", "Actions for selected text")}
            onPointerDown={(event) => { if (event.pointerType === "mouse") event.preventDefault(); }}>
            <button className="button secondary" type="button" disabled={mutating || linkOpen}
              onClick={() => translateSelection(selection)}><Languages size={16} />{tr("翻译", "Translate")}</button>
            {canAnnotate && <>
              <button className="button secondary" type="button" disabled={mutating || linkOpen}
                onClick={() => highlight(selection, "")}><Highlighter size={16} />{tr("高亮", "Highlight")}</button>
              <button className="button secondary" type="button" disabled={mutating || linkOpen} onClick={() => {
                if (owner === undefined) { signIn(); return; }
                setAnnotationText("");
                setAnnotationDraft(selection);
              }}><NotebookPen size={16} />{tr("批注", "Annotate")}</button>
              <button className="button secondary" type="button" disabled={mutating || linkOpen}
                onClick={() => ask(selection)}><MessageSquareText size={16} />{tr("提问", "Ask AI")}</button>
            </>}
          </div>}
        </div>
        <aside id="reader-assistance" className="reader-aside" hidden={!panel}
          aria-label={tr("阅读辅助", "Reading tools")}>
          <div className="reader-tabs" role="tablist" aria-label={tr("阅读辅助", "Reading tools")}>
            {tabNames.map((name) => <button type="button" key={name} id={`reader-tab-${name}`} role="tab"
              aria-selected={tab === name} aria-controls={`reader-panel-${name}`} tabIndex={tab === name ? 0 : -1}
              onClick={() => chooseTab(name)} onKeyDown={tabKeys}>{labels[name]}</button>)}
          </div>
          <div role="tabpanel" id="reader-panel-analysis" aria-labelledby="reader-tab-analysis" hidden={tab !== "analysis"} className="reader-panel-scroll">
            {snapshot && (panel || tab !== "analysis") && <div className="reader-analysis" key={analysisId}>
              <ReadingGuide onAsk={(text) => {
                if (owner === undefined) { signIn(); return; }
                setPrompt((previous) => ({ revision: (previous?.revision ?? 0) + 1, text }));
                chooseTab("chat");
              }} />
              <PaperReview paperId={analysisId} openLogin={signIn} configure={() => void close(true)} />
            </div>}
          </div>
          <div role="tabpanel" id="reader-panel-translation" aria-labelledby="reader-tab-translation" hidden={tab !== "translation"} className="reader-panel-scroll reader-panel-translation">
            {snapshot && activeTranslation && !loading && !failedPdf && <Suspense fallback={<p className="reader-muted" role="status">{tr("正在打开翻译…", "Opening translation…")}</p>}>
              <TranslationPanel key={snapshot.document.version ?? snapshot.document.format} snapshot={snapshot} owner={owner} page={currentPage}
                selection={translationDraft?.version === source?.version ? translationDraft?.selection ?? null : null}
                selectionRevision={translationDraft?.version === source?.version ? translationDraft?.revision ?? 0 : 0}
                visible={panel && tab === "translation"} onNavigate={navigatePage}
                configure={() => void close(true)} openLogin={signIn} />
            </Suspense>}
          </div>
          <div role="tabpanel" id="reader-panel-chat" aria-labelledby="reader-tab-chat" hidden={tab !== "chat"} className="reader-panel-chat">
            {snapshot && activeChat && <ReaderChat key={analysisId} paperId={analysisId} title={chatTitle} signedIn={owner !== undefined} visible={panel && tab === "chat"}
              openLogin={signIn} configure={() => void close(true)} prompt={prompt} />}
          </div>
          <div role="tabpanel" id="reader-panel-notes" aria-labelledby="reader-tab-notes" hidden={tab !== "notes"} className="reader-panel-scroll">
            {snapshot && owner !== undefined ? <ReaderNotes draft={draft} status={note.status} isRead={snapshot.is_read}
              annotations={snapshot.annotations} pdf={source?.format === "pdf"} onChange={(value) => { setDraft(value); note.update(value); }}
              onSave={() => void note.flush()} onRead={markRead} onLocate={locate} onDelete={removeAnnotation} busy={mutating} />
              : <div className="reader-panel-empty"><p>{tr("登录后可保存阅读位置和笔记。", "Sign in to keep your position and notes.")}</p>
                <button className="button secondary" type="button" onClick={signIn}>{tr("登录", "Sign in")}</button></div>}
          </div>
        </aside>
      </div>
      {linkOpen && owner !== undefined && snapshot && <LinkPdfDialog snapshot={snapshot} owner={owner} onClose={closeLink}
        beforeChange={async () => { await progressFlush.current?.(); }} onLinked={(value) => {
          setLinkOpen(false);
          setSelection(null);
          setTranslationDraft(null);
          setPrompt(undefined);
          setFailedPdf(false);
          setSnapshot(value);
          setSkipPdf(false);
          if (!value.linked_pdf && value.can_prepare) setAttempt((count) => count + 1);
        }} />}
      {annotationDraft && <Dialog label={tr("添加批注", "Add annotation")} onClose={closeAnnotation} className="reader-annotation-dialog">
        <h2>{tr("添加批注", "Add annotation")}</h2>
        <blockquote>{annotationDraft.quote}</blockquote>
        <form onSubmit={(event) => { event.preventDefault(); highlight(annotationDraft, annotationText); }}>
          <label>{tr("批注内容", "Annotation")}<textarea value={annotationText} onChange={(event) => setAnnotationText(event.target.value)}
            maxLength={2000} rows={4} required disabled={mutating} /></label>
          {actionError && <p className="reader-error" role="alert">{actionError}</p>}
          <button className="button primary" type="submit" disabled={!annotationText.trim() || mutating}>{tr("保存批注", "Save annotation")}</button>
        </form>
      </Dialog>}
    </main>
  );
}
