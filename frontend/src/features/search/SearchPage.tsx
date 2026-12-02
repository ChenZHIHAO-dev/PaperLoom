import { useEffect, useState } from "react";
import { Bookmark, Search } from "lucide-react";
import type { Paper } from "../../shared/types";
import { usePreferences } from "../settings/preferences";
import { Empty, Failure, Loading } from "../../shared/State";
import { searchPapers } from "./api";
export function SearchPage({
  query,
  openPaper,
  toggleSaved,
  revision,
}: {
  query: string;
  openPaper: (p: Paper) => void;
  toggleSaved: (p: Paper) => void;
  revision: number;
}) {
  const { locale, tr } = usePreferences();
  const [papers, setPapers] = useState<Paper[]>([]);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setBusy(true);
    setError(false);
    searchPapers(query)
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
  }, [query, revision, attempt]);
  return (
    <>
      <header className="page-heading">
        <div>
          <h1>{tr("搜索文献", "Search papers")}</h1>
          <p>
            {query
              ? tr(`“${query}” 的搜索结果`, `Results for “${query}”`)
              : tr(
                  "按标题、作者、关键词或 arXiv ID 查找。",
                  "Find a title, author, keyword, or arXiv ID.",
                )}
          </p>
        </div>
        <Search size={25} className="heading-icon" />
      </header>
      {busy ? (
        <Loading label={tr("正在查找…", "Searching…")} />
      ) : error ? (
        <Failure
          label={tr(
            "搜索未完成，请重试。",
            "Search did not complete. Please retry.",
          )}
          retry={() => setAttempt(attempt + 1)}
        />
      ) : papers.length === 0 ? (
        <Empty
          title={tr("没有找到相关论文", "No matching papers")}
          body={tr(
            "尝试英文关键词、作者姓氏或 arXiv ID。",
            "Try an English keyword, an author, or an arXiv ID.",
          )}
        />
      ) : (
        <>
          <p className="results-count">
            {tr(
              `找到 ${papers.length} 篇论文`,
              `Found ${papers.length} papers`,
            )}
          </p>
          <div className="search-results">
            {papers.map((p) => (
              <article className="search-result" key={p.id}>
                <span className="result-glyph">
                  <Search size={22} />
                </span>
                <div className="result-main">
                  <div className="card-meta">
                    <span>{p.venue || p.source}</span>
                    <span>{p.year}</span>
                  </div>
                  <button className="result-title" onClick={() => openPaper(p)}>
                    {locale === "zh" ? p.title_zh || p.title : p.title}
                  </button>
                  {locale === "zh" && (
                    <p className="result-original">{p.title}</p>
                  )}
                  <p>{locale === "zh" ? p.summary_zh : p.summary_en}</p>
                  <span className="result-authors">
                    {p.authors.slice(0, 3).join(", ")}
                    {p.authors.length > 3 ? " et al." : ""}
                  </span>
                </div>
                <button
                  className={`icon-button ${p.saved ? "is-saved" : ""}`}
                  onClick={() => toggleSaved(p)}
                  aria-label={
                    p.saved ? tr("取消收藏", "Unsave") : tr("收藏", "Save")
                  }
                  aria-pressed={p.saved}
                >
                  <Bookmark
                    size={20}
                    fill={p.saved ? "currentColor" : "none"}
                  />
                </button>
              </article>
            ))}
          </div>
        </>
      )}
    </>
  );
}
