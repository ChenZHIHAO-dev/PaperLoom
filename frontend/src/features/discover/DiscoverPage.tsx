import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Bookmark, Check, ChevronDown, SlidersHorizontal } from "lucide-react";
import type { Paper, Topic } from "../../shared/types";
import { usePreferences } from "../settings/preferences";
import { loadFeed, loadTopics } from "./api";
import { SourceStatus } from "./SourceStatus";
import { PaperCover } from "../../shared/PaperCover";
import { PublicationInfo } from "../../shared/PublicationInfo";
import { visibleTopics } from "../../shared/topics";
import { Empty, Failure, Loading } from "../../shared/State";
import { Pagination } from "../../shared/Pagination";
import { Dialog } from "../../shared/Dialog";
import { useFeatureNotice } from "../../shared/FeatureNotice";

const PAGE_SIZE = 50;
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
  const [selectedTopics, setSelectedTopics] = useState<string[]>([]);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [draftTopics, setDraftTopics] = useState<string[]>([]);
  const notifyPending = useFeatureNotice();
  const closeFilters = useCallback(() => setFiltersOpen(false), []);
  const [sort, setSort] = useState("recommended");
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [onlyInterests, setOnlyInterests] = useState(false);
  const [total, setTotal] = useState(0);
  const selectedInterests = useMemo(
    () => (onlyInterests ? interests : selectedTopics),
    [onlyInterests, interests, selectedTopics],
  );
  const filterKey = JSON.stringify([topic, sort, selectedInterests]);
  const [position, setPosition] = useState({ key: filterKey, page: 1 });
  const page = position.key === filterKey ? position.page : 1;
  const resultsRef = useRef<HTMLElement>(null);
  const sourcesUpdated = useCallback(() => {
    setAttempt((value) => value + 1);
  }, []);
  useEffect(() => {
    setPosition((current) =>
      current.key === filterKey ? current : { key: filterKey, page: 1 },
    );
  }, [filterKey]);
  useEffect(() => {
    loadTopics()
      .then((value) => {
        setTopics(visibleTopics(value));
        setTopic((current) => (current === "embodied" ? "all" : current));
      })
      .catch(() => {});
  }, []);
  useEffect(() => {
    let live = true;
    let correctingPage = false;
    setBusy(true);
    setError(false);
    loadFeed(topic, sort, selectedInterests, (page - 1) * PAGE_SIZE, PAGE_SIZE)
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
  }, [topic, sort, revision, attempt, selectedInterests, filterKey, page]);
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
  const sortLabel =
    sort === "latest"
      ? tr("最新发布", "Latest first")
      : tr("目录顺序", "Catalog order");
  const sortTitle = `${tr("排序", "Sort")}: ${sortLabel}`;
  return (
    <>
      <header className="page-heading discover-heading">
        <div>
          <h1>{tr("发现论文", "Discover papers")}</h1>
        </div>
        <button
          className="button secondary"
          onClick={() => {
            setDraftTopics(
              onlyInterests
                ? interests
                : topic === "all"
                  ? selectedTopics
                  : [topic],
            );
            setFiltersOpen(true);
          }}
        >
          <SlidersHorizontal size={16} />
          {tr("筛选", "Filters")}
          {selectedTopics.length > 0 && (
            <span className="filter-count">{selectedTopics.length}</span>
          )}
        </button>
      </header>
      <SourceStatus onUpdated={sourcesUpdated} />
      <div className="feed-toolbar">
        <div
          className="topic-tabs"
          aria-label={tr("研究方向", "Research topic")}
        >
          <button
            className={
              topic === "all" && !selectedTopics.length && !onlyInterests
                ? "selected"
                : ""
            }
            aria-pressed={
              topic === "all" && !selectedTopics.length && !onlyInterests
            }
            onClick={() => {
              setTopic("all");
              setSelectedTopics([]);
              setOnlyInterests(false);
            }}
          >
            {tr("全部", "All papers")}
          </button>
          {topics.map((t) => (
            <button
              key={t.id}
              className={
                topic === t.id || selectedTopics.includes(t.id)
                  ? "selected"
                  : ""
              }
              aria-pressed={topic === t.id || selectedTopics.includes(t.id)}
              onClick={() => {
                setTopic(t.id);
                setSelectedTopics([]);
                setOnlyInterests(false);
              }}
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
              {tr("目录顺序", "Catalog order")}
            </option>
            <option value="latest">{tr("最新发布", "Latest first")}</option>
          </select>
          <ChevronDown size={14} aria-hidden="true" />
        </div>
      </div>
      {selectedTopics.length > 0 && !onlyInterests && (
        <div className="active-filters">
          <span>{tr("匹配任一方向", "Match any topic")}</span>
          <button className="text-button" onClick={() => setSelectedTopics([])}>
            {tr("清除筛选", "Clear filters")}
          </button>
        </div>
      )}
      {filtersOpen && (
        <Dialog
          label={tr("筛选论文", "Filter papers")}
          onClose={closeFilters}
          className="filter-dialog"
        >
          <header className="filter-dialog-heading">
            <h2>{tr("筛选论文", "Filter papers")}</h2>
            <p>
              {tr(
                "选择多个方向，显示匹配其中任一方向的论文。",
                "Select topics to show papers matching any of them.",
              )}
            </p>
          </header>
          <div className="filter-dialog-content">
            <fieldset className="topic-picker">
              <legend>{tr("研究方向", "Research topics")}</legend>
              {topics.map((t) => (
                <label key={t.id}>
                  <input
                    type="checkbox"
                    checked={draftTopics.includes(t.id)}
                    onChange={() =>
                      setDraftTopics((current) =>
                        current.includes(t.id)
                          ? current.filter((id) => id !== t.id)
                          : [...current, t.id],
                      )
                    }
                  />
                  <span>{locale === "zh" ? t.label_zh : t.label_en}</span>
                </label>
              ))}
            </fieldset>
            <section className="planned-filters">
              <h3>{tr("更多筛选", "More filters")}</h3>
              <div>
                {[
                  ["同时匹配所有方向", "Match all topics"],
                  ["会议与期刊", "Venue"],
                  ["发表年份", "Publication year"],
                  [
                    "高引用 / Best Paper / Oral",
                    "Citations / Best Paper / Oral",
                  ],
                ].map(([zh, en]) => (
                  <button
                    className="button secondary"
                    key={en}
                    onClick={notifyPending}
                  >
                    {tr(zh, en)}
                    <span className="pending-label">
                      {tr("待完善", "Planned")}
                    </span>
                  </button>
                ))}
              </div>
            </section>
          </div>
          <footer className="filter-dialog-footer">
            <button className="text-button" onClick={() => setDraftTopics([])}>
              {tr("重置", "Reset")}
            </button>
            <button
              className="button primary"
              onClick={() => {
                setTopic("all");
                setSelectedTopics(draftTopics);
                setOnlyInterests(false);
                closeFilters();
              }}
            >
              {tr("应用筛选", "Apply filters")}
            </button>
          </footer>
        </Dialog>
      )}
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
      <section
        className="feed-results"
        aria-label={tr("论文列表", "Paper list")}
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
            label={tr("论文列表上方分页", "Paper list top pagination")}
            onPageChange={changePage}
          />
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
        ) : papers.length === 0 ? (
          <Empty
            title={tr("这里暂时还没有论文", "No papers here yet")}
            body={tr(
              "换个方向，或关闭兴趣筛选。",
              "Try another topic or turn off the interest filter.",
            )}
          />
        ) : (
          <div className="paper-grid">
            {papers.map((paper, index) => (
              <article className="paper-card" key={paper.id}>
                <button
                  className="cover-button"
                  onClick={() => openPaper(paper)}
                  aria-label={
                    locale === "zh"
                      ? paper.title_zh || paper.title
                      : paper.title
                  }
                >
                  <PaperCover
                    style={paper.cover_style}
                    year={paper.year}
                    index={(page - 1) * PAGE_SIZE + index}
                  />
                </button>
                <div className="card-content">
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
                    className="card-title"
                    onClick={() => openPaper(paper)}
                  >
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
                    <span
                      title={
                        paper.topic_assignment === "keyword_rules"
                          ? tr(
                              "方向依据题名、摘要和标签的词法规则匹配，供筛选参考。",
                              "Direction matched by lexical rules over title, abstract and tags; use as a filter aid.",
                            )
                          : undefined
                      }
                    >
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
        {!error && total > 0 && (
          <Pagination
            page={page}
            total={total}
            pageSize={PAGE_SIZE}
            itemCount={papers.length}
            busy={busy}
            label={tr("论文列表下方分页", "Paper list bottom pagination")}
            onPageChange={changePage}
          />
        )}
      </section>
      <p className="feed-end">
        {tr(
          "卡片预览为自绘技术示意，非论文原图。",
          "Card previews are illustrated technical schematics, not source-paper figures.",
        )}
      </p>
    </>
  );
}
