import { useEffect, useRef, useState } from "react";
import { Bookmark, FilePenLine, ArrowLeft, Search } from "lucide-react";
import type { Paper } from "../../shared/types";
import { useAuth } from "../auth/AuthProvider";
import { usePreferences } from "../settings/preferences";
import { Empty, Failure, Loading } from "../../shared/State";
import { Pagination } from "../../shared/Pagination";
import { PublicationInfo } from "../../shared/PublicationInfo";
import { searchPapers } from "./api";

const PAGE_SIZE = 50;

/** Keep excerpts as React text: indexed metadata is not trusted HTML. */
function highlightTerms(text: string, terms: string[]) {
  const alternatives = [...new Set(terms)]
    .filter(Boolean)
    .sort((a, b) => b.length - a.length)
    .map((term) => term.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  if (!alternatives.length) return text;
  return text
    .split(new RegExp(`(${alternatives.join("|")})`, "giu"))
    .map((part, index) => (index % 2 ? <mark key={index}>{part}</mark> : part));
}

export function SearchPage({
  query,
  writePost,
  onReset,
  openPaper,
  toggleSaved,
  revision,
}: {
  query: string;
  writePost: (id:string) => void;
  onReset: () => void;
  openPaper: (p: Paper) => void;
  toggleSaved: (p: Paper) => void;
  revision: number;
}) {
  const { locale, tr } = usePreferences();
  const { user } = useAuth();
  const [papers, setPapers] = useState<Paper[]>([]);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [scope, setScope] = useState<"all" | "title">("all");
  const [total, setTotal] = useState(0);
  const filterKey = JSON.stringify([query, scope]);
  const [position, setPosition] = useState({ key: filterKey, page: 1 });
  const page = position.key === filterKey ? position.page : 1;
  const resultsRef = useRef<HTMLElement>(null);
  useEffect(() => {
    setPosition((current) =>
      current.key === filterKey ? current : { key: filterKey, page: 1 },
    );
  }, [filterKey]);
  useEffect(() => {
    let live = true;
    let correctingPage = false;
    setBusy(true);
    setError(false);
    searchPapers(query, scope, (page - 1) * PAGE_SIZE, PAGE_SIZE)
      .then((data) => {
        if (!live) return;
        setTotal(data.total);
        const lastPage = Math.max(1, Math.ceil(data.total / PAGE_SIZE));
        if (page > lastPage) {
          correctingPage = true;
          setPosition({ key: filterKey, page: lastPage });
          return;
        }
        setPapers(data.items);
      })
      .catch(() => {
        if (live) setError(true);
      })
      .finally(() => {
        if (live && !correctingPage) setBusy(false);
      });
    return () => {
      live = false;
    };
  }, [query, scope, revision, attempt, filterKey, page]);

  function changePage(nextPage: number) {
    if (busy) return;
    const lastPage = Math.max(1, Math.ceil(total / PAGE_SIZE));
    const targetPage = Math.min(lastPage, Math.max(1, nextPage));
    if (targetPage === page) return;
    setBusy(true);
    setPosition({ key: filterKey, page: targetPage });
    resultsRef.current?.focus({ preventScroll: true });
    resultsRef.current?.scrollIntoView({ block: "start" });
  }

  const fieldLabel = (field: string) => {
    const labels: Record<string, [string, string]> = {
      title: ["题名", "Title"],
      title_zh: ["中文题名", "Chinese title"],
      abstract: ["摘要", "Abstract"],
      summary_zh: ["中文简介", "Chinese summary"],
      authors: ["作者", "Authors"],
      tags: ["标签", "Tags"],
      arxiv_id: ["arXiv ID", "arXiv ID"],
    };
    const label = labels[field];
    return label ? tr(...label) : field;
  };

  return (
    <>
      <header className="page-heading">
        <div>
          <h1>{tr("论文库", "Papers")}</h1>
          <p>
            {query
              ? tr(`“${query}” 的搜索结果`, `Results for “${query}”`)
              : tr(
                  "按题名、摘要、作者、标签或 arXiv ID 查找。",
                  "Find papers by title, abstract, author, tag, or arXiv ID.",
                )}
          </p>
        </div>
        <button type="button" className="button secondary" onClick={onReset}>
          <ArrowLeft size={16}/>{tr("返回论文库","All papers")}
        </button>
      </header>
      <div className="search-scope-control">
        <label htmlFor="search-scope">{tr("搜索范围", "Search scope")}</label>
        <select
          id="search-scope"
          value={scope}
          onChange={(event) => setScope(event.target.value as "all" | "title")}
        >
          <option value="all">
            {tr("题名、摘要等", "All indexed fields")}
          </option>
          <option value="title">{tr("仅题名", "Title only")}</option>
        </select>
      </div>
      <p className="search-explanation">
        {tr(
          "关键词匹配，不代表论文采用了该方法。摘要中的命中可能是性能对比、验证对象或方法介绍；多个搜索词须全部匹配。",
          "Keyword matches do not establish that a paper uses the method. An abstract may mention a comparison, verification target, or method description. Every search term must match.",
        )}
      </p>
      <section
        className="search-results-region"
        aria-label={tr("搜索结果", "Search results")}
        aria-busy={busy}
        ref={resultsRef}
        tabIndex={-1}
      >
        {!error && (
          <Pagination
            page={page}
            total={total}
            pageSize={PAGE_SIZE}
            itemCount={papers.length}
            busy={busy}
            label={tr("搜索结果上方分页", "Search results top pagination")}
            onPageChange={changePage}
          />
        )}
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
              "尝试英文关键词、作者姓氏或 arXiv ID，或调整搜索范围。",
              "Try an English keyword, an author, an arXiv ID, or a different search scope.",
            )}
          />
        ) : (
          <div className="search-results">
            {papers.map((paper) => (
              <article className="search-result" key={paper.id}>
                <span className="result-glyph" aria-hidden="true">
                  <Search size={22} />
                </span>
                <div className="result-main">
                  <div className="card-meta">
                    <span title={tr("采集来源", "Acquisition source")}>
                      {paper.source}
                    </span>
                    <span
                      title={tr(
                        "记录年份，可能为预印本首投年份",
                        "Record year; may be the first preprint submission year",
                      )}
                    >
                      {paper.year}
                    </span>
                  </div>
                  <PublicationInfo paper={paper} />
                  <button
                    className="result-title"
                    onClick={() => openPaper(paper)}
                  >
                    {locale === "zh"
                      ? paper.title_zh || paper.title
                      : paper.title}
                  </button>
                  {locale === "zh" &&
                    paper.title_zh &&
                    paper.title_zh !== paper.title && (
                      <p className="result-original">{paper.title}</p>
                    )}
                  {(locale === "zh" ? paper.summary_zh : paper.summary_en) && (
                    <p>
                      {locale === "zh" ? paper.summary_zh : paper.summary_en}
                    </p>
                  )}
                  {!!paper.search_match?.fields.length && (
                    <div className="search-match">
                      <p className="search-match-fields">
                        {tr("命中：", "Matched: ")}
                        {paper.search_match.fields
                          .map(fieldLabel)
                          .join(tr("、", ", "))}
                      </p>
                      <p className="search-match-snippet">
                        <span className="search-match-source">
                          {fieldLabel(paper.search_match.field)}
                          {tr("原文：", " excerpt: ")}
                        </span>
                        {highlightTerms(
                          paper.search_match.snippet,
                          paper.search_match.terms,
                        )}
                      </p>
                    </div>
                  )}
                  <span className="result-authors">
                    {paper.authors.slice(0, 3).join(", ")}
                    {paper.authors.length > 3 ? " et al." : ""}
                  </span>
                  {user && (
                    <button type="button" className="pl-write" onClick={() => writePost(paper.id)}>
                      <FilePenLine size={16}/>{tr("写解读", "Write a post")}
                    </button>
                  )}
                </div>
                <button
                  className={`icon-button ${paper.saved ? "is-saved" : ""}`}
                  onClick={() => toggleSaved(paper)}
                  aria-label={
                    paper.saved ? tr("取消收藏", "Unsave") : tr("收藏", "Save")
                  }
                  aria-pressed={paper.saved}
                >
                  <Bookmark
                    size={20}
                    fill={paper.saved ? "currentColor" : "none"}
                  />
                </button>
              </article>
            ))}
          </div>
        )}
        {!error && total > 0 && (
          <Pagination
            page={page}
            total={total}
            pageSize={PAGE_SIZE}
            itemCount={papers.length}
            busy={busy}
            label={tr("搜索结果下方分页", "Search results bottom pagination")}
            onPageChange={changePage}
          />
        )}
      </section>
    </>
  );
}
