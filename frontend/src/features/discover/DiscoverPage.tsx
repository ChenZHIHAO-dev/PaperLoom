import { useCallback, useEffect, useState } from "react";
import { Bookmark, Check, ChevronDown, SlidersHorizontal } from "lucide-react";
import type { Paper, Topic } from "../../shared/types";
import { usePreferences } from "../settings/preferences";
import { loadFeed, loadTopics } from "./api";
import { SourceStatus } from "./SourceStatus";
import { PaperCover } from "../../shared/PaperCover";
import { Empty, Failure, Loading } from "../../shared/State";
export function DiscoverPage({
  openPaper,
  toggleSaved,
  revision,
}: {
  openPaper: (p: Paper) => void;
  toggleSaved: (p: Paper) => void;
  revision: number;
}) {
  const { locale, tr, interests } = usePreferences();
  const [papers, setPapers] = useState<Paper[]>([]);
  const [topics, setTopics] = useState<Topic[]>([]);
  const [topic, setTopic] = useState("all");
  const [sort, setSort] = useState("recommended");
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [onlyInterests, setOnlyInterests] = useState(false);
  const sourcesUpdated = useCallback(() => setAttempt((v) => v + 1), []);
  useEffect(() => {
    loadTopics()
      .then(setTopics)
      .catch(() => {});
  }, []);
  useEffect(() => {
    let live = true;
    setBusy(true);
    setError(false);
    loadFeed(topic, sort)
      .then((data) => {
        if (live) setPapers(data.items);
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
  }, [topic, sort, revision, attempt]);
  const visible =
    onlyInterests && interests.length
      ? papers.filter((p) => interests.includes(p.topic))
      : papers;
  const sortLabel =
    sort === "latest"
      ? tr("最新发布", "Latest first")
      : tr("精选排序", "Curated order");
  const sortTitle = `${tr("排序", "Sort")}: ${sortLabel}`;
  return (
    <>
      <header className="page-heading">
        <div>
          <h1>{tr("发现论文", "Discover papers")}</h1>
          <p>
            {tr(
              "浏览 arXiv 与会议论文，按研究方向筛选。",
              "Browse arXiv and conference papers by research topic.",
            )}
          </p>
        </div>
      </header>
      <SourceStatus onUpdated={sourcesUpdated} />
      <div className="feed-toolbar">
        <div
          className="topic-tabs"
          aria-label={tr("研究方向", "Research topic")}
        >
          <button
            className={topic === "all" ? "selected" : ""}
            onClick={() => setTopic("all")}
          >
            {tr("全部", "All papers")}
          </button>
          {topics.map((t) => (
            <button
              key={t.id}
              className={topic === t.id ? "selected" : ""}
              onClick={() => setTopic(t.id)}
            >
              {locale === "zh" ? t.label_zh : t.label_en}
            </button>
          ))}
        </div>
        <div className="sort-control" title={sortTitle}>
          <SlidersHorizontal size={15} aria-hidden="true" />
          <select
            value={sort}
            onChange={(e) => setSort(e.target.value)}
            aria-label={tr("排序", "Sort")}
            title={sortTitle}
          >
            <option value="recommended">
              {tr("精选排序", "Curated order")}
            </option>
            <option value="latest">{tr("最新发布", "Latest first")}</option>
          </select>
          <ChevronDown size={14} aria-hidden="true" />
        </div>
      </div>
      {interests.length > 0 && (
        <div className="interest-filter">
          <button
            className={onlyInterests ? "active" : ""}
            onClick={() => setOnlyInterests(!onlyInterests)}
          >
            {onlyInterests && <Check size={14} />}{" "}
            {tr("只看我的方向", "Only my interests")}
          </button>
        </div>
      )}
      {busy ? (
        <Loading label={tr("正在整理文献…", "Gathering papers…")} />
      ) : error ? (
        <Failure
          label={tr(
            "暂时无法取得论文，请重试。",
            "Papers could not be loaded. Please retry.",
          )}
          retry={() => setAttempt(attempt + 1)}
        />
      ) : visible.length === 0 ? (
        <Empty
          title={tr("这里暂时还没有论文", "No papers here yet")}
          body={tr(
            "换个方向，或关闭兴趣筛选。",
            "Try another topic or turn off the interest filter.",
          )}
        />
      ) : (
        <div className="paper-grid">
          {visible.map((paper, index) => (
            <article className="paper-card" key={paper.id}>
              <button
                className="cover-button"
                onClick={() => openPaper(paper)}
                aria-label={
                  locale === "zh" ? paper.title_zh || paper.title : paper.title
                }
              >
                <PaperCover
                  style={paper.cover_style}
                  year={paper.year}
                  index={index}
                />
              </button>
              <div className="card-content">
                <div className="card-meta">
                  <span>{paper.venue || paper.source}</span>
                  <span>{paper.year}</span>
                </div>
                <button className="card-title" onClick={() => openPaper(paper)}>
                  {locale === "zh"
                    ? paper.title_zh || paper.title
                    : paper.title}
                </button>
                <p className="card-summary">
                  {(locale === "zh"
                    ? paper.summary_zh || paper.summary_en
                    : paper.summary_en) ||
                    paper.abstract ||
                    tr(
                      "仅书目信息，摘要尚未导入。",
                      "Bibliographic record only; abstract not imported.",
                    )}
                </p>
                <div className="card-footer">
                  <span className="topic-dot" />
                  <span>
                    {locale === "zh"
                      ? paper.topic_label_zh
                      : paper.topic_label_en}
                  </span>
                  <button
                    className={`save-button ${paper.saved ? "saved" : ""}`}
                    onClick={() => toggleSaved(paper)}
                    aria-label={
                      paper.saved
                        ? tr("取消收藏", "Remove from library")
                        : tr("收藏论文", "Save paper")
                    }
                    aria-pressed={paper.saved}
                  >
                    <Bookmark
                      size={18}
                      fill={paper.saved ? "currentColor" : "none"}
                    />
                  </button>
                </div>
              </div>
            </article>
          ))}
        </div>
      )}
      <p className="feed-end">
        {tr(
          "卡片预览为自绘技术示意，非论文原图。",
          "Card previews are illustrated technical schematics, not source-paper figures.",
        )}
      </p>
    </>
  );
}
