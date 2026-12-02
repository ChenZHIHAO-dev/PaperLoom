import { useEffect, useState } from "react";
import { Bookmark, Download, Trash2, NotebookPen } from "lucide-react";
import type { Paper } from "../../shared/types";
import { usePreferences } from "../settings/preferences";
import { useAuth } from "../auth/AuthProvider";
import { Empty, Loading, Failure } from "../../shared/State";
import { loadLibrary } from "./api";
export function LibraryPage({
  openPaper,
  toggleSaved,
  revision,
}: {
  openPaper: (p: Paper) => void;
  toggleSaved: (p: Paper) => void;
  revision: number;
}) {
  const { locale, tr } = usePreferences();
  const { user, openLogin } = useAuth();
  const [papers, setPapers] = useState<Paper[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [filter, setFilter] = useState<"all" | "notes">("all");
  useEffect(() => {
    if (!user) {
      setPapers([]);
      return;
    }
    let live = true;
    setBusy(true);
    setError(false);
    loadLibrary()
      .then((d) => {
        if (live) setPapers(d.items);
      })
      .catch(() => {
        if (live) setError(true);
      })
      .finally(() => {
        if (live) setBusy(false);
      });
    return () => {
      live = false;
    };
  }, [user, revision, attempt]);
  const visible = filter === "notes" ? papers.filter((p) => p.note) : papers;
  return (
    <>
      <header className="page-heading">
        <div>
          <h1>{tr("我的收藏", "My collection")}</h1>
          <p>
            {tr(
              "管理已收藏的论文与阅读笔记。",
              "Manage saved papers and reading notes.",
            )}
          </p>
        </div>
        {user && papers.length > 0 && (
          <a
            className="button secondary"
            href={`/api/v1/export?format=bibtex&ids=${papers.map((p) => p.id).join(",")}`}
          >
            <Download size={16} />
            <span>{tr("导出 BibTeX", "Export BibTeX")}</span>
          </a>
        )}
      </header>
      {!user ? (
        <Empty
          title={tr("登录后管理收藏", "Sign in to manage saved papers")}
          body={tr(
            "登录后可以收藏论文、保存笔记和导出引用。",
            "Sign in to save papers, write notes, and export citations.",
          )}
          action={
            <button className="button primary" onClick={openLogin}>
              {tr("登录并开始收藏", "Sign in to start saving")}
            </button>
          }
        />
      ) : (
        <>
          <div className="library-tabs">
            <button
              className={filter === "all" ? "selected" : ""}
              onClick={() => setFilter("all")}
            >
              <Bookmark size={17} />
              {tr("全部收藏", "All saved")}
              <span>{papers.length}</span>
            </button>
            <button
              className={filter === "notes" ? "selected" : ""}
              onClick={() => setFilter("notes")}
            >
              <NotebookPen size={17} />
              {tr("有笔记", "With notes")}
              <span>{papers.filter((p) => p.note).length}</span>
            </button>
          </div>
          {busy ? (
            <Loading label={tr("正在读取收藏…", "Loading saved papers…")} />
          ) : error ? (
            <Failure
              label={tr(
                "收藏暂时无法读取。",
                "My collection could not be loaded.",
              )}
              retry={() => setAttempt(attempt + 1)}
            />
          ) : visible.length === 0 ? (
            <Empty
              title={tr("暂无收藏", "No saved papers")}
              body={tr(
                "发现页的书签按钮，可以把论文放进这里。",
                "Use the bookmark on any paper to add it here.",
              )}
            />
          ) : (
            <div className="library-list">
              {visible.map((p) => (
                <article className="library-item" key={p.id}>
                  <div className={`book-spine spine-${p.cover_style}`}>
                    <span>
                      {p.title.split(":")[0].split(" ").slice(0, 3).join(" ")}
                    </span>
                    <small>{p.year}</small>
                  </div>
                  <div className="library-item-content">
                    <div className="card-meta">
                      <span>{p.venue || p.source}</span>
                      <span>{p.year}</span>
                    </div>
                    <button
                      className="result-title"
                      onClick={() => openPaper(p)}
                    >
                      {locale === "zh" ? p.title_zh || p.title : p.title}
                    </button>
                    <p>
                      {p.note ||
                        (locale === "zh" ? p.summary_zh : p.summary_en)}
                    </p>
                    <button
                      className="text-button"
                      onClick={() => openPaper(p)}
                    >
                      {p.note
                        ? tr("继续阅读与笔记", "Continue reading & notes")
                        : tr("开始阅读", "Start reading")}
                    </button>
                  </div>
                  <button
                    className="icon-button muted"
                    onClick={() => toggleSaved(p)}
                    aria-label={tr("取消收藏", "Remove from collection")}
                  >
                    <Trash2 size={18} />
                  </button>
                </article>
              ))}
            </div>
          )}
        </>
      )}
    </>
  );
}
