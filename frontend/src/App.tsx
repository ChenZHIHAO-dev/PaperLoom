import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import {
  Search,
  Plus,
  Compass,
  Bookmark,
  CalendarDays,
  UserRound,
  MessageSquareText,
  PanelLeftClose,
  PanelLeftOpen,
  X,
} from "lucide-react";
import { Logo } from "./shared/Logo";
import { useAutoHideNavigation } from "./shared/useAutoHideNavigation";
import { usePreferences } from "./features/settings/preferences";
import { useAuth } from "./features/auth/AuthProvider";
import type { Paper, View } from "./shared/types";
import { setPaperSaved } from "./features/library/api";
import type { Card, Candidate } from "./features/cards/api";
import { CardFeed, ComposerPage } from "./features/cards/CardFeed";
import { SavedCard } from "./features/cards/CardReader";
import { LibraryPage } from "./features/library/LibraryPage";
import { PaperDetail } from "./features/paper/PaperDetail";
import { ConferencesPage } from "./features/deadlines/ConferencesPage";
import { SettingsPage } from "./features/settings/SettingsPage";
import { ChatPage } from "./features/chat/ChatPage";
import type { ReaderKind } from "./features/reader/types";

const ReaderPage = lazy(() => import("./features/reader/ReaderPage").then((module) => ({ default: module.ReaderPage })));
const views: View[] = ["discover", "search", "library", "deadlines", "chat", "profile"];
function storedSidebarCollapsed() {
  try { return localStorage.getItem("pl.sidebarCollapsed") === "true"; }
  catch { return false; }
}
function locationState() {
  const q = new URLSearchParams(location.search);
  const raw = q.get("view");
  const view = raw === "settings" ? "profile" : (raw as View);
  const readerId = q.get("reader");
  const readerKind = q.get("readerSource");
  return {
    view: views.includes(view) ? view : ("discover" as View),
    query: q.get("q") || "",
    paper: q.get("paper"),
    compose: q.get("compose"),
    conversation: q.get("conversation") || null,
    modelConfig: view === "profile" && q.get("panel") === "model-config",
    reader: readerId && (readerKind === "cloud" || readerKind === "local")
      ? { id: readerId, kind: readerKind as ReaderKind }
      : null,
  };
}
export function App() {
  const { tr } = usePreferences();
  const { user, openLogin } = useAuth();
  const [route, setRoute] = useState<ReturnType<typeof locationState> & {
    saved?: { mode: Card["status"]; at: number; owner: number | string };
  }>(locationState);
  const composing = user && !route.reader ? route.compose : null;
  const allowReturn = useRef(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(storedSidebarCollapsed);
  const { hidden: navHidden, navRef } = useAutoHideNavigation(
    `${route.view}|${route.query}|${route.paper || ""}|${route.conversation || ""}`,
  );
  const [query, setQuery] = useState(route.query);
  const [revision, setRevision] = useState(0);
  const [toast, setToast] = useState("");
  const [savingIds, setSavingIds] = useState<Set<string>>(new Set());
  useEffect(() => {
    try { localStorage.setItem("pl.sidebarCollapsed", JSON.stringify(sidebarCollapsed)); }
    catch { /* Keep the visibility control usable when device storage is blocked. */ }
  }, [sidebarCollapsed]);
  useEffect(() => {
    const editorUrl = location.href;
    const handle = () => {
      const editor = composing && document.querySelector<HTMLElement>(".pl-compose");
      if (!allowReturn.current && editor && (
        editor.dataset.busy === "true" ||
        (editor.dataset.dirty === "true" && !window.confirm(tr("放弃未保存的修改？", "Discard unsaved changes?")))
      )) {
        history.pushState({paperLoomComposer:true}, "", editorUrl);
        return;
      }
      allowReturn.current = false;
      const next = locationState();
      setRoute(previous => composing || next.compose ? { ...next, saved: previous.saved } : next);
      setQuery(next.query);
    };
    window.addEventListener("popstate", handle);
    return () => window.removeEventListener("popstate", handle);
  }, [composing, tr]);
  useEffect(() => setRevision((v) => v + 1), [user]);
  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(""), 2800);
    return () => clearTimeout(timer);
  }, [toast]);
  function navigate(view: View, q = "", modelConfig = false) {
    const params = new URLSearchParams();
    if (view !== "discover") params.set("view", view);
    if (q) params.set("q", q);
    if (view === "profile" && modelConfig) params.set("panel", "model-config");
    history.pushState({}, "", `/${params.toString() ? "?" + params : ""}`);
    setRoute(locationState());
    setQuery(q);
    window.scrollTo(0, 0);
  }
  function openComposer(item?: Card | Candidate) {
    if (!user) return openLogin();
    const params = new URLSearchParams(location.search);
    params.delete("paper");
    params.set("compose", !item ? "new" : item.status === "candidate" ? "source:" + item.paper_id : item.id);
    history.pushState({ paperLoomComposer: true }, "", `/?${params}`);
    const next = locationState();
    setRoute(previous => ({ ...next, saved: previous.saved }));
  }
  const closeComposer = useCallback(() => {
    if (history.state?.paperLoomComposer) {
      // The editor's own back action has already confirmed any unsaved changes.
      allowReturn.current = true;
      history.back();
    } else {
      const params = new URLSearchParams(location.search);
      params.delete("compose");
      history.replaceState({}, "", params.size ? "/?" + params : "/");
      setRoute(locationState());
    }
  }, []);
  function cardSaved(card: Card) {
    history.replaceState({}, "", "/");
    setRoute({ ...locationState(), saved: user ? { mode: card.status, at: Date.now(), owner: user.id } : undefined });
    setQuery("");
    setToast(card.status === "published" ? tr("已发布到首页", "Published") :
      card.status === "draft" ? tr("已保存到草稿", "Draft saved") : tr("已归档", "Archived"));
    window.scrollTo(0, 0);
  }
  const closeModelConfig = useCallback(() => {
    const params = new URLSearchParams(location.search);
    if (params.get("panel") !== "model-config") return;
    params.delete("panel");
    history.replaceState(history.state, "", `/${params.size ? "?" + params : ""}`);
    setRoute((previous) => ({ ...previous, modelConfig: false }));
  }, []);
  const closePaper = useCallback(() => {
    const params = new URLSearchParams(location.search);
    params.delete("paper");
    history.replaceState({}, "", `/${params.toString() ? "?" + params : ""}`);
    setRoute((v) => ({ ...v, paper: null }));
  }, []);
  const selectConversation = useCallback((id: string | null) => {
    const params = new URLSearchParams(location.search);
    if (id) params.set("conversation", id);
    else params.delete("conversation");
    const next = `/${params.toString() ? "?" + params : ""}`;
    if (next !== location.pathname + location.search) history.pushState({}, "", next);
    setRoute((previous) => ({ ...previous, conversation: id }));
  }, []);
  function openPaper(p: Paper) {
    const params = new URLSearchParams(location.search);
    params.set("paper", p.id);
    history.pushState({}, "", `/?${params}`);
    setRoute((v) => ({ ...v, paper: p.id }));
  }
  const openReader = useCallback((kind: ReaderKind, id: string) => {
    const params = new URLSearchParams(location.search);
    params.set("reader", id);
    params.set("readerSource", kind);
    history.pushState({ paperLoomReader: true }, "", `/?${params}`);
    setRoute((previous) => ({ ...previous, reader: { kind, id } }));
  }, []);
  const closeReader = useCallback(() => {
    if (history.state?.paperLoomReader === true) {
      history.back();
      return;
    }
    const params = new URLSearchParams(location.search);
    const local = params.get("readerSource") === "local";
    params.delete("reader");
    params.delete("readerSource");
    if (local && !params.get("view")) params.set("view", "library");
    history.replaceState({}, "", `/${params.size ? "?" + params : ""}`);
    setRoute(locationState());
  }, []);
  const readerNoteSaved = useCallback(() => setRevision((value) => value + 1), []);
  async function toggleSaved(p: Pick<Paper,"id"|"saved">): Promise<boolean | null> {
    if (!user) {
      openLogin();
      return null;
    }
    if (savingIds.has(p.id)) return null;
    setSavingIds((v) => new Set(v).add(p.id));
    try {
      const result = await setPaperSaved(p.id, !p.saved);
      setRevision((v) => v + 1);
      setToast(
        result.saved
          ? tr("已加入收藏", "Saved to your collection")
          : tr("已取消收藏", "Removed from your collection"),
      );
      return result.saved;
    } catch {
      setToast(
        tr("操作未完成，请重试。", "Could not save this change. Please retry."),
      );
      return null;
    } finally {
      setSavingIds((v) => {
        const next = new Set(v);
        next.delete(p.id);
        return next;
      });
    }
  }
  const nav = [
    { id: "discover" as View, Icon: Compass, label: tr("发现", "Discover") },
    { id: "library" as View, Icon: Bookmark, label: tr("论文库", "Library") },
    {
      id: "deadlines" as View,
      Icon: CalendarDays,
      label: tr("会期", "Conferences"),
    },
    { id: "chat" as View, Icon: MessageSquareText, label: tr("AI 对话", "AI chat") },
    { id: "profile" as View, Icon: UserRound, label: tr("我的", "My") },
  ];
  return (
    <>
      <div className={route.reader || composing ? "app-under-reader" : undefined} inert={!!route.reader || !!composing}>
      <a href="#main" className="skip-link">
        {tr("跳到内容", "Skip to content")}
      </a>
      <aside className={`sidebar${sidebarCollapsed ? " is-collapsed" : ""}`}>
        <div className="sidebar-header">
          <button
            id="sidebar-brand"
            className="brand-button"
            hidden={sidebarCollapsed}
            aria-label="PaperLoom home"
            onClick={() => navigate("discover")}
          >
            <Logo />
          </button>
          <button
            className="icon-button sidebar-toggle"
            type="button"
            aria-controls="desktop-navigation sidebar-brand"
            aria-expanded={!sidebarCollapsed}
            aria-label={sidebarCollapsed ? tr("显示左侧导航", "Show sidebar") : tr("隐藏左侧导航", "Hide sidebar")}
            title={sidebarCollapsed ? tr("显示左侧导航", "Show sidebar") : tr("隐藏左侧导航", "Hide sidebar")}
            onClick={() => setSidebarCollapsed((value) => !value)}
          >
            {sidebarCollapsed ? <PanelLeftOpen size={20} aria-hidden="true" /> : <PanelLeftClose size={20} aria-hidden="true" />}
          </button>
        </div>
        <div id="desktop-navigation" className="sidebar-content" hidden={sidebarCollapsed} inert={sidebarCollapsed} aria-hidden={sidebarCollapsed}>
          <nav aria-label={tr("主导航", "Main navigation")}>
            {nav
              .filter((v) => v.id !== "profile")
              .map(({ id, Icon, label }) => (
                <button
                  className={`nav-item ${route.view === id ? "active" : ""}`}
                  key={id}
                  onClick={() => navigate(id)}
                  aria-current={route.view === id ? "page" : undefined}
                >
                  <Icon size={21} />
                  <span>{label}</span>
                  {route.view === id && <span className="nav-indicator" />}
                </button>
              ))}
          </nav>
          <div className="profile-entry">
            <button
              className={route.view === "profile" ? "active" : ""}
              onClick={() => navigate("profile")}
              aria-current={route.view === "profile" ? "page" : undefined}
            >
              <span className="avatar">
                <UserRound size={21} />
              </span>
              <span>
                <strong>{tr("我的", "My")}</strong>
                <small>
                  {user ? user.username : tr("账户与设置", "Account & settings")}
                </small>
              </span>
            </button>
          </div>
        </div>
      </aside>
      <div className={`app-shell${sidebarCollapsed ? " is-sidebar-collapsed" : ""}`}>
        <header className="topbar">
          <button
            className="mobile-brand brand-button"
            onClick={() => navigate("discover")}
            aria-label="PaperLoom home"
          >
            <Logo small />
          </button>
          <form
            className="global-search"
            role="search"
            onSubmit={(e) => {
              e.preventDefault();
              navigate("search", query.trim());
            }}
          >
            <Search size={20} />
            <input
              aria-label={tr(
                "搜索论文、作者或关键词",
                "Search papers, authors, or topics",
              )}
              placeholder={tr(
                "搜索论文、作者或关键词",
                "Search papers, authors, or topics",
              )}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
            {query ? (
              <button
                className="search-clear"
                type="button"
                aria-label={tr("清空搜索", "Clear search")}
                onClick={() => setQuery("")}
              >
                <X size={16} />
              </button>
            ) : (
              <kbd>⌕</kbd>
            )}
          </form>
          <div className="topbar-actions">
            {user && (
              <button className="button primary pl-publish" onClick={() => openComposer()}>
                <Plus size={18} aria-hidden="true" />
                {tr("发布", "Publish")}
              </button>
            )}
            <button
              className="login-button"
              onClick={user ? () => navigate("profile") : openLogin}
              aria-label={
                user ? tr("我的账户", "My account") : tr("登录", "Sign in")
              }
            >
              {user ? (
                <span className="avatar tiny">
                  <UserRound size={17} />
                </span>
              ) : (
                tr("登录", "Sign in")
              )}
            </button>
          </div>
        </header>
        <main id="main" className="main-content">
          {route.view === "discover" || route.view === "search" ? (
            <CardFeed key={JSON.stringify([route.view,route.query,user?.id,route.saved?.at])}
              initialMode={route.saved && route.saved.owner === user?.id ? route.saved.mode : "published"}
              onEdit={openComposer}
              search={route.view==="search"?route.query:undefined}
              onHome={()=>navigate("discover")}
              configure={()=>navigate("profile","",true)}
              openPaper={openPaper} toggleSaved={toggleSaved} revision={revision}
            />
          ) : route.view === "library" ? (
            <LibraryPage
              openPaper={openPaper}
              openLocalReader={(id) => openReader("local", id)}
              toggleSaved={toggleSaved}
              revision={revision}
            />
          ) : route.view === "deadlines" ? (
            <ConferencesPage onOpenPaper={openPaper} />
          ) : route.view === "chat" ? (
            <ChatPage conversationId={route.conversation} onSelect={selectConversation} onConfigure={() => navigate("profile", "", true)} />
          ) : (
            <SettingsPage openModelConfig={route.modelConfig} onModelConfigClose={closeModelConfig} />
          )}
        </main>
        <footer className="site-footer">
          <span>PaperLoom</span>
          <span>{tr("论文发现与阅读", "Paper discovery and reading")}</span>
        </footer>
      </div>
      <nav
        className={`mobile-nav ${navHidden ? "is-hidden" : ""}`}
        ref={navRef}
        aria-hidden={navHidden}
        inert={navHidden}
        aria-label={tr("移动导航", "Mobile navigation")}
      >
        {nav.map(({ id, Icon, label }) => (
          <button
            className={route.view === id ? "active" : ""}
            key={id}
            onClick={() => navigate(id)}
            aria-label={label}
            aria-current={route.view === id ? "page" : undefined}
          >
            <Icon size={21} />
            <span>{id === "deadlines" ? tr("会期", "Dates") : label}</span>
          </button>
        ))}
      </nav>
      {route.paper && !route.reader && !composing && (/^card-[0-9a-f]{32}$/.test(route.paper) ?
        <SavedCard key={JSON.stringify([user?.id,route.paper])} id={route.paper} onClose={closePaper}
          configure={()=>navigate("profile","",true)} toggleSaved={toggleSaved} onEdit={openComposer}/> :
        <PaperDetail
          key={`${user?.id ?? "guest"}:${route.paper}`}
          id={route.paper}
          onConfigure={() => navigate("profile", "", true)}
          onClose={closePaper}
          onRead={(id) => openReader("cloud", id)}
          toggleSaved={toggleSaved}
          onNoteSaved={() => setRevision((v) => v + 1)}
        />
      )}{" "}
      {toast && (
        <div className="toast" role="status">
          {toast}
        </div>
      )}
      </div>
      {composing && (
        <ComposerPage key={JSON.stringify([user?.id,composing])} target={composing}
          onClose={closeComposer} onSaved={cardSaved} />
      )}
      {route.reader && (
        <Suspense fallback={<div className="reader-loading-route" role="status">{tr("正在打开阅读器…", "Opening reader…")}</div>}>
          <ReaderPage key={`${route.reader.kind}:${route.reader.id}`} target={route.reader} onClose={closeReader}
            onConfigure={() => navigate("profile", "", true)} onNoteSaved={readerNoteSaved} />
        </Suspense>
      )}
    </>
  );
}
