import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { FilePenLine, Bookmark, Check, ChevronDown, GalleryVerticalEnd, LayoutGrid, SlidersHorizontal } from "lucide-react";
import type { Paper, Topic } from "../../shared/types";
import { usePreferences } from "../settings/preferences";
import { useAuth } from "../auth/AuthProvider";
import { emptyFeedFilters, loadFeed, loadFeedFilterOptions, loadTopics } from "./api";
import type { FeedFilterOptions, FeedFilters, FeedPaper, Recognition } from "./api";
import { SourceStatus } from "./SourceStatus";
import { PaperCover } from "../../shared/PaperCover";
import { PublicationInfo } from "../../shared/PublicationInfo";
import { visibleTopics } from "../../shared/topics";
import { Empty, Failure, Loading } from "../../shared/State";
import { Pagination } from "../../shared/Pagination";
import { Dialog } from "../../shared/Dialog";
import { QuickRead } from "./QuickRead";
import { paperStep } from "./quickReadNavigation";

const PAGE_SIZE = 50;
type FilterDraft = Omit<FeedFilters, "year_from" | "year_to" | "min_citations"> & {
  year_from: string;
  year_to: string;
  citations_enabled: boolean;
  citation_minimum: string;
};
const filterDraft = (value: FeedFilters): FilterDraft => ({
  ...value,
  venues: [...value.venues],
  recognitions: [...value.recognitions],
  year_from: value.year_from === undefined ? "" : String(value.year_from),
  year_to: value.year_to === undefined ? "" : String(value.year_to),
  citations_enabled: value.min_citations !== undefined,
  citation_minimum: String(value.min_citations ?? 100),
});
export function DiscoverPage({
  openPaper,
  writePost,
  toggleSaved,
  revision,
}: {
  openPaper: (p: Paper) => void;
  writePost: (id: string) => void;
  toggleSaved: (p: Paper) => void;
  revision: number;
}) {
  const { locale, tr, interests } = usePreferences();
  const { user } = useAuth();
  const [papers, setPapers] = useState<FeedPaper[]>([]);
  const [topics, setTopics] = useState<Topic[]>([]);
  const [topic, setTopic] = useState("all");
  const [selectedTopics, setSelectedTopics] = useState<string[]>([]);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [draftTopics, setDraftTopics] = useState<string[]>([]);
  const [filters, setFilters] = useState<FeedFilters>(emptyFeedFilters);
  const [draftFilters, setDraftFilters] = useState<FilterDraft>(() => filterDraft(emptyFeedFilters()));
  const [filterOptions, setFilterOptions] = useState<FeedFilterOptions | null>(null);
  const [optionsError, setOptionsError] = useState(false);
  const [draftError, setDraftError] = useState("");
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
  const filterKey = JSON.stringify([topic, sort, selectedInterests, filters]);
  const [quick, setQuick] = useState(false);
  const [loadedKey, setLoadedKey] = useState("");
  const [position, setPosition] = useState({ key: filterKey, page: 1, index: 0 });
  const page = position.key === filterKey ? position.page : 1;
  const resultKey = JSON.stringify([filterKey, page, user?.id]);
  const index = position.key === filterKey ? Math.min(position.index, Math.max(0, papers.length - 1)) : 0;
  const resultsRef = useRef<HTMLElement>(null);
  const toggleRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (quick) {
      resultsRef.current?.focus({ preventScroll: true });
      resultsRef.current?.scrollIntoView({ block: "start" });
    }
  }, [quick]);
  function showGrid() {
    setQuick(false);
    toggleRef.current?.focus({ preventScroll: true });
    toggleRef.current?.scrollIntoView({ block: "start" });
  }
  const sourcesUpdated = useCallback(() => {
    setAttempt((value) => value + 1);
  }, []);
  useEffect(() => {
    setPosition((current) =>
      current.key === filterKey ? current : { key: filterKey, page: 1, index: 0 },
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
    const request = new AbortController();
    setOptionsError(false);
    loadFeedFilterOptions(request.signal)
      .then((value) => { if (!request.signal.aborted) setFilterOptions(value); })
      .catch(() => { if (!request.signal.aborted) setOptionsError(true); });
    return () => request.abort();
  }, [attempt]);
  useEffect(() => {
    let live = true;
    let correctingPage = false;
    const request = new AbortController();
    setBusy(true);
    setError(false);
    loadFeed(topic, sort, selectedInterests, (page - 1) * PAGE_SIZE, PAGE_SIZE, filters, request.signal)
      .then((data) => {
        if (!live) return;
        setTotal(data.total);
        const lastPage = Math.max(1, Math.ceil(data.total / PAGE_SIZE));
        if (page > lastPage) {
          correctingPage = true;
          setPosition({ key: filterKey, page: lastPage, index: Math.max(0, data.total - 1) % PAGE_SIZE });
          return;
        }
        setPapers(data.items);
        setLoadedKey(resultKey);
      })
      .catch(() => {
        if (live) setError(true);
      })
      .finally(() => {
        if (live && !correctingPage) setBusy(false);
      });
    return () => {
      live = false;
      request.abort();
    };
  }, [topic, sort, revision, attempt, selectedInterests, filters, filterKey, page, resultKey]);
  function changePage(nextPage: number) {
    if (busy) return;
    const lastPage = Math.max(1, Math.ceil(total / PAGE_SIZE));
    const targetPage = Math.min(lastPage, Math.max(1, nextPage));
    if (targetPage === page) return;
    setBusy(true);
    setPosition({ key: filterKey, page: targetPage, index: 0 });
    resultsRef.current?.focus({ preventScroll: true });
    resultsRef.current?.scrollIntoView({ block: "start" });
  }
  function stepPaper(direction: -1 | 1) {
    if (busy || error || !papers.length) return;
    const target = paperStep(page, index, direction, PAGE_SIZE, total);
    if (!target) return;
    if (target.page !== page) setBusy(true);
    const offset = (target.page - 1) * PAGE_SIZE + target.index;
    if (target.page !== page || offset === 0 || offset === total - 1) {
      resultsRef.current?.focus({ preventScroll: true });
    }
    setPosition({ key: filterKey, ...target });
  }
  const sortLabel =
    sort === "latest"
      ? tr("最新发布", "Latest first")
      : tr("目录顺序", "Catalog order");
  const sortTitle = `${tr("排序", "Sort")}: ${sortLabel}`;
  const venueKindLabel = (kind: FeedFilters["venue_kind"]) => ({
    all: tr("不限类型", "Any type"),
    conference: tr("会议", "Conference"),
    journal: tr("期刊", "Journal"),
    unknown: tr("类型未知／未核实", "Unknown or unverified type"),
  })[kind];
  const honorLabel = (value: Recognition) => value === "best_paper" ? "Best Paper" : "Oral";
  const venueOptions = [...(filterOptions?.venues || [])];
  for (const value of draftFilters.venues) {
    if (!venueOptions.some((item) => item.value === value)) venueOptions.push({ value, kind: "unknown", count: 0 });
  }
  const activeTopics = topic === "all" ? selectedInterests : [topic];
  const filterCount = activeTopics.length + Number(filters.venue_kind !== "all") + filters.venues.length +
    Number(filters.year_from !== undefined || filters.year_to !== undefined) +
    Number(filters.min_citations !== undefined) + filters.recognitions.length;
  const summaries: string[] = [];
  if (activeTopics.length) {
    const labels = activeTopics.map((id) => {
      const value = topics.find((item) => item.id === id);
      return value ? locale === "zh" ? value.label_zh : value.label_en : id;
    });
    summaries.push(`${onlyInterests ? tr("我的方向", "My interests") : tr("研究方向", "Topics")} · ${filters.topics_mode === "all" ? tr("全部匹配", "Match all") : tr("任一匹配", "Match any")}${tr("：", ": ")}${labels.join(tr("、", ", "))}`);
  }
  if (filters.venue_kind !== "all") summaries.push(venueKindLabel(filters.venue_kind));
  if (filters.venues.length) summaries.push(filters.venues.join(tr("、", ", ")));
  if (filters.year_from !== undefined || filters.year_to !== undefined)
    summaries.push(`${tr("发表年份", "Publication year")} ${filters.year_from ?? "…"}–${filters.year_to ?? "…"}`);
  if (filters.min_citations !== undefined) summaries.push(`${tr("已记录引用数", "Recorded citations")} ≥ ${filters.min_citations}`);
  if (filters.recognitions.length) summaries.push(filters.recognitions.map(honorLabel).join(" / "));
  const clearFilters = () => {
    setTopic("all"); setSelectedTopics([]); setOnlyInterests(false); setFilters(emptyFeedFilters());
  };
  function applyDraft() {
    const from = draftFilters.year_from.trim() ? Number(draftFilters.year_from) : undefined;
    const to = draftFilters.year_to.trim() ? Number(draftFilters.year_to) : undefined;
    if ([from, to].some((value) => value !== undefined && (!Number.isInteger(value) || value < 1800 || value > 2200))) {
      setDraftError(tr("年份需为1800至2200之间的整数，或留空不限。", "Use a whole year from 1800 to 2200, or leave it blank."));
      return;
    }
    if (from !== undefined && to !== undefined && from > to) {
      setDraftError(tr("起始年份不能晚于结束年份。", "The start year must not exceed the end year."));
      return;
    }
    const minimum = draftFilters.citations_enabled ? Number(draftFilters.citation_minimum) : undefined;
    if (draftFilters.citations_enabled && (!draftFilters.citation_minimum.trim() || !Number.isInteger(minimum) || minimum! < 0 || minimum! > 1000000000)) {
      setDraftError(tr("引用数下限需为0至1000000000之间的整数。", "Use a whole-number citation minimum from 0 to 1000000000."));
      return;
    }
    setFilters({ topics_mode: draftFilters.topics_mode, venue_kind: draftFilters.venue_kind,
      venues: [...draftFilters.venues], year_from: from, year_to: to, min_citations: minimum,
      recognitions: [...draftFilters.recognitions] });
    setTopic("all"); setSelectedTopics([...draftTopics]); setOnlyInterests(false);
    setDraftError(""); closeFilters();
  }
  return (
    <>
      <header className="page-heading discover-heading">
        <div>
          <h1>{tr("论文库", "Papers")}</h1>
        </div>
        <button
          type="button"
          className="button secondary quick-read-toggle"
          ref={toggleRef}
          onClick={() => quick ? showGrid() : setQuick(true)}
          disabled={!quick && (busy || error || !papers.length)}
        >
          {quick ? <LayoutGrid size={16} aria-hidden="true" /> : <GalleryVerticalEnd size={16} aria-hidden="true" />}
          {quick ? tr("退出速览", "Exit quick read") : tr("逐篇速览", "Quick read")}
        </button>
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
            setDraftFilters(filterDraft(filters));
            setDraftError("");
            setFiltersOpen(true);
          }}
        >
          <SlidersHorizontal size={16} />
          {tr("筛选", "Filters")}
          {filterCount > 0 && (
            <span className="filter-count">{filterCount}</span>
          )}
        </button>
      </header>
      {user?.role === "admin" && <SourceStatus onUpdated={sourcesUpdated} />}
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
      {summaries.length > 0 && (
        <div className="active-filters">
          <div className="filter-summary" aria-label={tr("已应用筛选", "Applied filters")}>
            {summaries.map((value, index) => <span key={index}>{value}</span>)}
          </div>
          <button className="text-button" onClick={clearFilters}>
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
                "按方向、发表信息及已记录的引用与荣誉筛选入库论文。",
                "Filter indexed papers by topics, publication metadata and recorded citations or recognition.",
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
            <label className="filter-option filter-topic-mode">
              <input type="checkbox" checked={draftFilters.topics_mode === "all"}
                onChange={(event) => setDraftFilters((value) => ({ ...value, topics_mode: event.target.checked ? "all" : "any" }))} />
              <span>{tr("同时匹配所有选中方向", "Match all selected topics")}</span>
            </label>
            <p className="filter-help">{tr("未勾选时，匹配任一选中方向；未选方向时不限制方向。", "Otherwise, match any selected topic. An empty topic selection leaves topics unrestricted.")}</p>
            <section className="advanced-filters">
              <h3>{tr("会议与期刊", "Conference and journal")}</h3>
              <label className="filter-field">
                <span>{tr("发表类型", "Publication type")}</span>
                <select value={draftFilters.venue_kind} onChange={(event) => setDraftFilters((value) => ({ ...value, venue_kind: event.target.value as FeedFilters["venue_kind"] }))}>
                  {(["all", "conference", "journal", "unknown"] as const).map((kind) => <option key={kind} value={kind}>
                    {venueKindLabel(kind)}{filterOptions ? ` (${kind === "all" ? filterOptions.total : filterOptions.venue_kinds.find((item) => item.value === kind)?.count ?? 0})` : ""}
                  </option>)}
                </select>
              </label>
              <fieldset className="filter-venues">
                <legend>{tr("会刊名称（可多选，任一匹配）", "Venue names (match any selected)")}</legend>
                {venueOptions.length ? venueOptions.map((item) => <label className="filter-option" key={item.value}>
                  <input type="checkbox" checked={draftFilters.venues.includes(item.value)} onChange={() => setDraftFilters((value) => ({ ...value,
                    venues: value.venues.includes(item.value) ? value.venues.filter((name) => name !== item.value) : [...value.venues, item.value] }))} />
                  <span>{item.value}</span><span className="filter-option-count">{item.count}</span>
                </label>) : <p className="filter-help">{filterOptions ? tr("当前目录尚无已记录的会刊名称。", "No venue names are recorded in the current catalog.") : tr("正在读取筛选项…", "Loading filter options…")}</p>}
              </fieldset>
              <p className="filter-help">{tr("类型与名称分别匹配已有发表记录；选择“不限”可保留发表信息未核实的预印本。选项数量基于整个入库目录，不随其他筛选联动。", "Type and venue use saved publication metadata. Leave them unrestricted to retain preprints without verified publication information. Option counts cover the whole indexed catalog, independent of other filters.")}</p>
              <h3>{tr("发表年份", "Publication year")}</h3>
              <div className="filter-year-range">
                <label className="filter-field"><span>{tr("起始年份", "From year")}</span>
                  <input type="number" min={1800} max={2200} step={1} inputMode="numeric" placeholder={tr("不限", "Any")}
                    value={draftFilters.year_from} onChange={(event) => setDraftFilters((value) => ({ ...value, year_from: event.target.value }))} />
                </label>
                <label className="filter-field"><span>{tr("结束年份", "To year")}</span>
                  <input type="number" min={1800} max={2200} step={1} inputMode="numeric" placeholder={tr("不限", "Any")}
                    value={draftFilters.year_to} onChange={(event) => setDraftFilters((value) => ({ ...value, year_to: event.target.value }))} />
                </label>
              </div>
              <p className="filter-help">{tr("仅匹配已记录的正式发表年份，不用预印本首投年份代替。两项均留空时包含年份未知的论文。", "Matches recorded formal publication years, without substituting preprint submission years. Leave both bounds blank to include papers with unknown years.")}
                {filterOptions && ` ${tr(`已记录 ${filterOptions.coverage.publication_year_known} / ${filterOptions.total} 篇。`, `${filterOptions.coverage.publication_year_known} / ${filterOptions.total} papers have a recorded publication year.`)}`}
              </p>
              <h3>{tr("引用与荣誉", "Citations and recognition")}</h3>
              <label className="filter-option">
                <input type="checkbox" checked={draftFilters.citations_enabled} onChange={(event) => setDraftFilters((value) => ({ ...value, citations_enabled: event.target.checked }))} />
                <span>{tr("按引用数下限筛选", "Set a minimum citation count")}</span>
              </label>
              <label className="filter-field filter-citation-minimum"><span>{tr("高引用阈值（至少）", "Citation threshold (at least)")}</span>
                <input type="number" min={0} max={1000000000} step={1} inputMode="numeric" disabled={!draftFilters.citations_enabled}
                  value={draftFilters.citation_minimum} onChange={(event) => setDraftFilters((value) => ({ ...value, citation_minimum: event.target.value }))} />
              </label>
              <div className="filter-honors">
                {(["best_paper", "oral"] as const).map((identifier) => <label className="filter-option" key={identifier}>
                  <input type="checkbox" checked={draftFilters.recognitions.includes(identifier)} onChange={() => setDraftFilters((value) => ({ ...value,
                    recognitions: value.recognitions.includes(identifier) ? value.recognitions.filter((item) => item !== identifier) : [...value.recognitions, identifier] }))} />
                  <span>{honorLabel(identifier)}</span><span className="filter-option-count">{filterOptions?.recognitions.find((item) => item.value === identifier)?.count ?? "—"}</span>
                </label>)}
              </div>
              <p className="filter-help">{tr("多个荣誉匹配任一项；引用数与荣誉、方向及发表条件同时满足。只使用已记录信息，未知引用数不视为0，也不从题名推断奖项。", "Selected recognitions match any. Citation, recognition, topic and publication conditions must all hold. Only recorded data is used; unknown citations are not zero and titles do not establish awards.")}
                {filterOptions && ` ${tr(`引用数已记录 ${filterOptions.coverage.citation_count_known} / ${filterOptions.total} 篇，荣誉信息已记录 ${filterOptions.coverage.recognition_known} / ${filterOptions.total} 篇。`, `Citation counts are recorded for ${filterOptions.coverage.citation_count_known} / ${filterOptions.total} papers; recognition information for ${filterOptions.coverage.recognition_known} / ${filterOptions.total}.`)}`}
              </p>
              {optionsError && <div className="filter-options-error" role="alert">
                <p>{tr("会刊选项暂时无法读取，仍可使用其他筛选条件。", "Venue options could not be loaded. Other filters remain available.")}</p>
                <button className="text-button" onClick={() => setAttempt((value) => value + 1)}>{tr("重新读取选项", "Retry loading options")}</button>
              </div>}
              {draftError && <p className="filter-draft-error" role="alert">{draftError}</p>}
            </section>
          </div>
          <footer className="filter-dialog-footer">
            <button className="text-button" onClick={() => { setDraftTopics([]); setDraftFilters(filterDraft(emptyFeedFilters())); setDraftError(""); }}>
              {tr("重置", "Reset")}
            </button>
            <button
              className="button primary"
              onClick={applyDraft}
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
        className={quick ? "feed-results quick-read-results" : "feed-results"}
        aria-label={quick ? tr("逐篇速览", "Quick read") : tr("论文列表", "Paper list")}
        onKeyDown={(event) => {
          if (!quick || event.repeat || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey || event.nativeEvent.isComposing) return;
          if (event.key === "Escape") showGrid();
          if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
            event.preventDefault();
            stepPaper(event.key === "ArrowLeft" ? -1 : 1);
          }
        }}
        aria-busy={busy}
        ref={resultsRef}
        tabIndex={-1}
      >
        {!quick && !error && (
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
        {(busy && !quick) || (!error && quick && loadedKey !== resultKey) ? (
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
            title={filterCount ? tr("没有匹配的论文", "No matching papers") : tr("这里暂时还没有论文", "No papers here yet")}
            body={filterCount ? tr("尝试放宽方向、发表信息、引用数或荣誉条件；缺少对应信息的论文不会命中该项筛选。", "Try broader topic, publication, citation or recognition conditions. Papers with missing metadata do not match the corresponding filter.") : tr("换个方向，或关闭兴趣筛选。", "Try another topic or turn off the interest filter.")}
          />
        ) : quick ? (
          <QuickRead
            busy={busy}
            paper={papers[index]}
            number={(page - 1) * PAGE_SIZE + index + 1}
            total={total}
            step={stepPaper}
            showGrid={showGrid}
            openPaper={openPaper}
            writePost={writePost}
            toggleSaved={toggleSaved}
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
                  {(typeof paper.filter_metadata?.citation_count === "number" || !!paper.filter_metadata?.recognitions.length) && (
                    <div className="card-quality" aria-label={tr("已记录引用与荣誉", "Recorded citations and recognition")}>
                      {typeof paper.filter_metadata?.citation_count === "number" && <span>
                        {tr("引用", "Citations")}: {paper.filter_metadata.citation_count.toLocaleString(locale)}
                      </span>}
                      {paper.filter_metadata?.recognitions.map((value) => <span key={value}>{honorLabel(value)}</span>)}
                    </div>
                  )}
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
                    {user && (
                      <button type="button" className="pl-write" onClick={() => writePost(paper.id)}>
                        <FilePenLine size={15} aria-hidden="true"/>{tr("写解读", "Write")}
                      </button>
                    )}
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
        {!quick && !error && total > 0 && (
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
      {!quick && <p className="feed-end">
        {tr(
          "卡片预览为自绘技术示意，非论文原图。",
          "Card previews are illustrated technical schematics, not source-paper figures.",
        )}
      </p>}
    </>
  );
}
