import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import {
  Search,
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
import { DiscoverPage } from "./features/discover/DiscoverPage";
import { SearchPage } from "./features/search/SearchPage";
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
  const [route, setRoute] = useState(locationState);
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
    const handle = () => {
      const next = locationState();
      setRoute(next);
      setQuery(next.query);
    };
    window.addEventListener("popstate", handle);
    return () => window.removeEventListener("popstate", handle);
  }, []);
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
    setRoute({ view, query: q, paper: null, conversation: null, reader: null, modelConfig: view === "profile" && modelConfig });
    setQuery(q);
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
  async function toggleSaved(p: Paper): Promise<boolean | null> {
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
      <div className={route.reader ? "app-under-reader" : undefined} inert={!!route.reader}>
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
          {route.view === "discover" ? (
            <DiscoverPage
              openPaper={openPaper}
              toggleSaved={toggleSaved}
              revision={revision}
            />
          ) : route.view === "search" ? (
            <SearchPage
              query={route.query}
              openPaper={openPaper}
              toggleSaved={toggleSaved}
              revision={revision}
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
      {route.paper && !route.reader && (
        <PaperDetail
          id={route.paper}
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
      {route.reader && (
        <Suspense fallback={<div className="reader-loading-route" role="status">{tr("正在打开阅读器…", "Opening reader…")}</div>}>
          <ReaderPage key={`${route.reader.kind}:${route.reader.id}`} target={route.reader} onClose={closeReader}
            onConfigure={() => navigate("profile", "", true)} onNoteSaved={readerNoteSaved} />
        </Suspense>
      )}
    </>
  );
}
