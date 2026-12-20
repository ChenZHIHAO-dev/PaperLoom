import { useCallback, useEffect, useRef, useState } from "react";
import {
  CalendarDays,
  Clock3,
  LayoutGrid,
  List,
  Search,
  GitBranch,
  Link,
} from "lucide-react";
import type { Conference, ConferenceList, Paper } from "../../shared/types";
import { usePreferences } from "../settings/preferences";
import { Dialog } from "../../shared/Dialog";
import { Empty, Failure, Loading } from "../../shared/State";
import {
  followedCalendarUrl,
  conferenceCalendarUrl,
  loadConferences,
  loadVenue,
  type ConferenceFilters,
} from "./api";
import {
  name,
  formatMoment,
  displayEdition,
  canExportCalendar,
} from "./conferenceUtils";
import { VenuePagination } from "./VenuePagination";
import { ConferenceDetails } from "./ConferenceDetails";
import { VenueResults, FollowButton } from "./VenueResults";
import { useVenuePreferences, researchTags } from "./venuePreferences";
import { CalendarDownload } from "./CalendarDownload";
import {
  readPlanningLocation,
  planningUrl,
  viewFilters,
  type PlanningView,
  type TimezoneChoice,
} from "./planningLocation";
import { PlanningTimezone } from "./PlanningTimezone";
import { VenueTimeline } from "./VenueTimeline";
import "./planning.css";
const PAGE_SIZE = 12;
export function ConferencesPage({
  onOpenPaper,
}: {
  onOpenPaper?: (paper: Paper) => void;
}) {
  const { locale, tr } = usePreferences();
  const initial = useRef(readPlanningLocation(location.search)).current;
  const { followed, toggleFollow, displayMode, setDisplayMode } =
    useVenuePreferences(initial.mode);
  const [view, setView] = useState<PlanningView>(initial.view);
  const [filters, setFilters] = useState<ConferenceFilters>(initial.filters),
    [query, setQuery] = useState(initial.filters.query),
    [data, setData] = useState<ConferenceList>({
      items: [],
      total: 0,
      offset: 0,
      limit: PAGE_SIZE,
    }),
    [page, setPage] = useState(initial.page),
    [busy, setBusy] = useState(true),
    [error, setError] = useState(false),
    [warning, setWarning] = useState(false),
    [attempt, setAttempt] = useState(0),
    [now, setNow] = useState(Date.now),
    [selected, setSelected] = useState<Conference | null>(null);
  const [prioritizeFollowed, setPrioritizeFollowed] = useState(
    initial.priority,
  );
  const [timezone, setTimezone] = useState<TimezoneChoice>(initial.timezone);
  const [venueId, setVenueId] = useState(initial.venue);
  const [venueError, setVenueError] = useState(false);
  const [venueLoading, setVenueLoading] = useState(!!initial.venue);
  const [shareState, setShareState] = useState<"copied" | "failed" | null>(
    null,
  );
  const [desktopControls, setDesktopControls] = useState(
    () => window.matchMedia("(min-width: 769px)").matches,
  );
  const [advancedOpen, setAdvancedOpen] = useState(false);
  useEffect(() => {
    const media = window.matchMedia("(min-width: 769px)");
    const change = () => setDesktopControls(media.matches);
    media.addEventListener("change", change);
    return () => media.removeEventListener("change", change);
  }, []);
  const closeDetails = useCallback(() => {
      if (history.state?.paperloomVenue) history.back();
      else {
        setSelected(null);
        setVenueId(null);
        setVenueError(false);
      }
    }, []),
    results = useRef<HTMLElement>(null),
    loadedKey = useRef("");
  const locationValue = {
    view,
    filters,
    page,
    mode: displayMode,
    timezone,
    priority: prioritizeFollowed,
    venue: venueId,
  };
  useEffect(() => {
    const restore = () => {
      if (new URLSearchParams(location.search).get("view") !== "deadlines")
        return;
      const value = readPlanningLocation(location.search);
      setView(value.view);
      setFilters(value.filters);
      setQuery(value.filters.query);
      setPage(value.page);
      setTimezone(value.timezone);
      setPrioritizeFollowed(value.priority);
      setVenueId(value.venue);
      setSelected(null);
      setDisplayMode(value.mode || "cards");
    };
    window.addEventListener("popstate", restore);
    return () => window.removeEventListener("popstate", restore);
  }, []);
  useEffect(() => {
    if (new URLSearchParams(location.search).get("view") !== "deadlines")
      return;
    const url = planningUrl(location.search, locationValue);
    if (url !== location.pathname + location.search)
      history.replaceState(history.state, "", url);
  }, [view, filters, page, displayMode, timezone, prioritizeFollowed, venueId]);
  useEffect(() => {
    let live = true;
    setVenueError(false);
    if (!venueId) {
      setSelected(null);
      setVenueLoading(false);
      return;
    }
    setVenueLoading(true);
    loadVenue(venueId)
      .then((item) => {
        if (live) setSelected(item);
      })
      .catch(() => {
        if (live) {
          setSelected(null);
          setVenueError(true);
        }
      })
      .finally(() => {
        if (live) setVenueLoading(false);
      });
    return () => {
      live = false;
    };
  }, [venueId, attempt]);
  function openDetails(item: Conference) {
    setSelected(item);
    setVenueId(item.id);
    history.pushState(
      { ...history.state, paperloomVenue: true },
      "",
      planningUrl(location.search, { ...locationValue, venue: item.id }),
    );
  }
  async function share() {
    try {
      await navigator.clipboard.writeText(location.href);
      setShareState("copied");
    } catch {
      setShareState("failed");
    }
  }
  const effectiveFilters = {
    ...filters,
    ids: view === "followed" ? followed.join(",") : undefined,
    priority_ids: prioritizeFollowed ? followed.join(",") : undefined,
  };
  const key = JSON.stringify([effectiveFilters, page]);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 60000);
    return () => clearInterval(timer);
  }, []);
  useEffect(() => {
    setSelected((current) =>
      current
        ? data.items.find((item) => item.id === current.id) || current
        : current,
    );
  }, [data.items]);
  useEffect(() => {
    let live = true;
    const foreground = loadedKey.current !== key;
    if (foreground) setBusy(true);
    setError(false);
    setWarning(false);
    loadConferences(effectiveFilters, (page - 1) * PAGE_SIZE, PAGE_SIZE)
      .then((value) => {
        if (!live) return;
        const last = Math.max(1, Math.ceil(value.total / PAGE_SIZE));
        if (page > last) {
          setPage(last);
          return;
        }
        loadedKey.current = key;
        setData(value);
      })
      .catch(() => {
        if (live) {
          if (foreground) setError(true);
          else setWarning(true);
        }
      })
      .finally(() => {
        if (live) setBusy(false);
      });
    return () => {
      live = false;
    };
  }, [filters, page, attempt, now, key]);
  function changeFilters(patch: Partial<ConferenceFilters>) {
    setFilters((current) => {
      const next = { ...current, ...patch };
      if (next.kind !== "conference" || next.status !== "upcoming")
        next.days = 0;
      return next;
    });
    setPage(1);
  }
  function changePage(value: number) {
    if (busy) return;
    setPage(value);
    results.current?.scrollIntoView({ block: "start" });
    results.current?.focus({ preventScroll: true });
  }
  function reset() {
    setFilters(viewFilters(view));
    setQuery("");
    setPage(1);
  }
  function selectView(section: typeof view) {
    setView(section);
    setFilters(viewFilters(section));
    setQuery("");
    setPage(1);
  }
  const sync = data.sync,
    syncWarning = sync?.status === "degraded";
  return (
    <PlanningTimezone.Provider value={timezone}>
      <>
        <header className="page-heading conference-heading">
          <h1>{tr("会议与截稿", "Conferences and deadlines")}</h1>
          <span className="conference-heading-hint">
            <Clock3 size={16} aria-hidden="true" />
            {tr("CCF 2026 分类", "CCF 2026 directory")}
          </span>
        </header>
        <div
          className="conference-directory-tabs"
          aria-label={tr("会议与期刊", "Conferences and journals")}
        >
          {(
            [
              ["ccf", tr("CCF 会议", "CCF conferences")],
              ["systems", tr("体系结构与 AI Infra", "Architecture & AI Infra")],
              ["followed", tr("我的关注", "Following")],
              ["journals", tr("期刊", "Journals")],
            ] as const
          ).map(([section, label]) => (
            <button
              key={section}
              className={view === section ? "selected" : ""}
              aria-pressed={view === section}
              onClick={() => selectView(section)}
            >
              {label}
            </button>
          ))}
        </div>
        {view === "systems" && data.coverage && !busy && (
          <p className="venue-coverage">
            {tr(
              `官网核验 ${data.coverage.official} · 社区日历 ${data.coverage.community} · 待核验 ${data.coverage.unknown}`,
              `Official ${data.coverage.official} · Community ${data.coverage.community} · Unconfirmed ${data.coverage.unknown}`,
            )}
          </p>
        )}
        <div className="conference-filter-bar">
          {(view === "ccf" || view === "journals") && (
            <>
              <label>
                {tr("领域", "Field")}
                <select
                  value={filters.field}
                  onChange={(e) => changeFilters({ field: e.target.value })}
                >
                  <option value="all">{tr("全部领域", "All fields")}</option>
                  {(
                    data.fields || [
                      {
                        id: "ai",
                        label_zh: "人工智能",
                        label_en: "Artificial intelligence",
                      },
                    ]
                  ).map((field) => (
                    <option key={field.id} value={field.id}>
                      {locale === "zh" ? field.label_zh : field.label_en}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                {tr("级别", "Rank")}
                <select
                  value={filters.rank}
                  onChange={(e) => changeFilters({ rank: e.target.value })}
                >
                  {[
                    ["A,B", "CCF A + B"],
                    ["A", "CCF A"],
                    ["B", "CCF B"],
                    ["C", "CCF C"],
                    ["all", tr("全部级别", "All ranks")],
                    ["unranked", tr("未收录 CCF", "Outside CCF directory")],
                  ].map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>
            </>
          )}
          <form
            className="conference-search"
            role="search"
            onSubmit={(e) => {
              e.preventDefault();
              changeFilters({ query: query.trim() });
            }}
          >
            <Search size={17} aria-hidden="true" />
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={tr(
                "搜索简称或会议名称",
                "Search acronym or venue name",
              )}
              aria-label={tr(
                "搜索会议或期刊",
                "Search conferences or journals",
              )}
            />
            <button type="submit">{tr("搜索", "Search")}</button>
          </form>
        </div>
        {view === "systems" && (
          <>
            <div
              className="venue-tag-controls"
              aria-label={tr(
                "研究方向（多选匹配任一方向）",
                "Research tags (match any)",
              )}
            >
              {researchTags.map(([id, zh, en]) => {
                const values = filters.tags?.split(",").filter(Boolean) || [];
                const active = values.includes(id);
                return (
                  <button
                    key={id}
                    aria-pressed={active}
                    className={active ? "selected" : ""}
                    onClick={() =>
                      changeFilters({
                        tags: (active
                          ? values.filter((v) => v !== id)
                          : [...values, id]
                        ).join(","),
                      })
                    }
                  >
                    {locale === "zh" ? zh : en}
                  </button>
                );
              })}
            </div>
          </>
        )}
        <div
          className={`venue-view-tools ${view === "followed" ? "has-following" : ""}`}
        >
          <div
            className="venue-display-toggle"
            aria-label={tr("显示方式", "Display mode")}
          >
            <button
              aria-pressed={displayMode === "cards"}
              onClick={() => setDisplayMode("cards")}
            >
              <LayoutGrid size={17} aria-hidden="true" />
              {tr("卡片", "Cards")}
            </button>
            <button
              aria-pressed={displayMode === "table"}
              onClick={() => setDisplayMode("table")}
            >
              <List size={17} aria-hidden="true" />
              {tr("表格", "Table")}
            </button>
            {filters.kind === "conference" && (
              <button
                aria-pressed={displayMode === "timeline"}
                onClick={() => setDisplayMode("timeline")}
              >
                <GitBranch size={17} aria-hidden="true" />
                {tr("时间轴", "Timeline")}
              </button>
            )}
          </div>
          {view === "followed" && followed.length > 0 && (
            <CalendarDownload
              url={followedCalendarUrl(followed, locale)}
              label={`${tr("导出全部关注日历", "Export followed calendar")} (${followed.length})`}
            />
          )}
          {view === "followed" && followed.length > 0 && (
            <p>
              {tr(
                "仅导出已有日期，未知节点不写入日历；全天标记不代表具体截稿钟点。",
                "Only known dates are exported. Unknown milestones are omitted; all-day markers do not specify exact cutoff times.",
              )}
            </p>
          )}
          {view === "followed" && (
            <p>
              {tr(
                "关注保存在当前设备浏览器，不是账户云端同步。",
                "Following is saved in this device's browser, not synced to an account.",
              )}
            </p>
          )}
        </div>
        <details
          className="venue-advanced"
          open={desktopControls || advancedOpen}
          onToggle={(event) => {
            if (!desktopControls) setAdvancedOpen(event.currentTarget.open);
          }}
        >
          <summary>{tr("筛选与排序", "Filters and sorting")}</summary>
          <div className="venue-advanced-body">
            {filters.kind === "conference" && (
              <div className="venue-quick-filters">
                <label>
                  <input
                    type="checkbox"
                    checked={!!filters.new_submission_only}
                    onChange={(e) =>
                      changeFilters({ new_submission_only: e.target.checked })
                    }
                  />
                  {tr("仅看可新投", "New submissions only")}
                </label>
                <label>
                  <input
                    type="checkbox"
                    checked={!!filters.official_only}
                    onChange={(e) =>
                      changeFilters({ official_only: e.target.checked })
                    }
                  />
                  {tr("仅看官网核验", "Official dates only")}
                </label>
              </div>
            )}
            <label className="venue-priority-toggle">
              <input
                type="checkbox"
                checked={prioritizeFollowed}
                onChange={(event) => {
                  setPrioritizeFollowed(event.target.checked);
                  setPage(1);
                }}
              />
              {tr("置顶已关注", "Prioritize followed")}
            </label>
            {filters.kind === "conference" && (
              <div className="conference-planning-controls">
                <label>
                  {tr("排序", "Order")}
                  <select
                    value={filters.sort}
                    onChange={(e) =>
                      changeFilters({
                        sort: e.target.value as ConferenceFilters["sort"],
                      })
                    }
                  >
                    <option value="rank">
                      {tr("CCF 级别优先", "CCF rank first")}
                    </option>
                    <option value="conference_date">
                      {tr("会议举办时间", "Conference date")}
                    </option>
                    <option value="deadline">
                      {tr("最近截稿优先", "Next deadline first")}
                    </option>
                  </select>
                </label>
                <label>
                  {tr("显示时区", "Display timezone")}
                  <select
                    value={timezone}
                    onChange={(e) =>
                      setTimezone(e.target.value as TimezoneChoice)
                    }
                  >
                    <option value="local">
                      {tr("浏览器本地", "Browser local")}
                    </option>
                    <option value="Asia/Shanghai">
                      {tr("北京时间 (UTC+8)", "Beijing (UTC+8)")}
                    </option>
                    <option value="Etc/GMT+12">AoE (UTC−12)</option>
                    <option value="UTC">UTC</option>
                    <option value="America/Los_Angeles">
                      {tr(
                        "太平洋时间 (PT，含夏令时)",
                        "Pacific (PT, daylight saving)",
                      )}
                    </option>
                  </select>
                </label>
                <label>
                  {tr("时间范围", "Time window")}
                  <select
                    value={filters.days}
                    disabled={filters.status !== "upcoming"}
                    onChange={(e) =>
                      changeFilters({
                        days: Number(
                          e.target.value,
                        ) as ConferenceFilters["days"],
                      })
                    }
                  >
                    <option value="0">{tr("不限", "Any date")}</option>
                    {[30, 90, 180].map((day) => (
                      <option key={day} value={day}>
                        {tr(`未来 ${day} 天`, `Next ${day} days`)}
                      </option>
                    ))}
                  </select>
                </label>
                {filters.status !== "upcoming" && (
                  <span>
                    {tr(
                      "选择“即将截止”可限定时间范围",
                      "Select Upcoming to use a time window",
                    )}
                  </span>
                )}
              </div>
            )}
            <div className="venue-share-control">
              <button className="text-button" onClick={share}>
                <Link size={16} aria-hidden="true" />
                {tr("复制当前页面链接", "Copy this view link")}
              </button>
              {shareState && (
                <span role="status">
                  {shareState === "copied"
                    ? tr("链接已复制", "Link copied")
                    : tr(
                        "请复制地址栏中的链接",
                        "Copy the link from the address bar",
                      )}
                </span>
              )}
            </div>
            <div className="conference-sync" role="status">
              <span className={syncWarning || warning ? "sync-warning" : ""}>
                {warning
                  ? tr(
                      "暂时无法刷新，保留上次列表。",
                      "Refresh failed; showing the previous list.",
                    )
                  : sync?.status === "running"
                    ? tr("正在校准来源…", "Checking date sources…")
                    : syncWarning
                      ? tr(
                          "部分来源检查失败，保留已有日期。",
                          "Some source checks failed; saved dates are retained.",
                        )
                      : sync?.last_success
                        ? tr(
                            `最近校准 ${formatMoment(sync.last_success, locale)}`,
                            `Last source check ${formatMoment(sync.last_success, locale)}`,
                          )
                        : tr(
                            "尚无成功的在线校准记录",
                            "No successful online source check yet",
                          )}
              </span>
              <button
                className="text-button"
                onClick={() => setAttempt((v) => v + 1)}
              >
                {tr("刷新列表", "Refresh list")}
              </button>
            </div>
            {sync && (
              <details className="conference-sync-details">
                <summary>
                  {tr("更新记录（每日校准）", "Refresh history (daily checks)")}
                </summary>
                <p className="conference-sync-times">
                  {sync.last_attempt && (
                    <span title={sync.last_attempt}>
                      {tr("最近检查尝试：", "Last attempt: ")}
                      {formatMoment(sync.last_attempt, locale)}
                    </span>
                  )}
                  {sync.last_success && (
                    <span title={sync.last_success}>
                      {tr("最近成功：", "Last success: ")}
                      {formatMoment(sync.last_success, locale)}
                    </span>
                  )}
                  {sync.next_check && (
                    <span title={sync.next_check}>
                      {tr("下次检查：", "Next check: ")}
                      {formatMoment(sync.next_check, locale)}
                    </span>
                  )}
                </p>
              </details>
            )}
            <p className="conference-list-note">
              {filters.kind === "conference"
                ? filters.profile === "ai_systems"
                  ? tr(
                      "机器学习、系统与体系结构的精选会议，包含未收录 CCF 的 MLSys。",
                      "Selected machine-learning, systems and architecture venues, including MLSys outside the CCF directory.",
                    )
                  : filters.sort === "deadline"
                    ? tr(
                        "按最近投稿节点排列；未知日期与已截止会议排在其后。",
                        "Ordered by the next submission action, followed by unknown or closed venues.",
                      )
                    : tr(
                        "CCF A 优先，其次 B；同级按最近投稿节点排列。未公布日期可在“日期待公布”中查看。",
                        "CCF A precedes B; venues within each rank follow their next submission date. Find unknown dates under Dates pending.",
                      )
                : tr(
                    "期刊按 CCF 级别排列；特定专刊和轮次以来源通知为准。",
                    "Journals are ordered by CCF rank. Check source notices for special issues and submission rounds.",
                  )}
            </p>
          </div>
        </details>
        {venueLoading && !selected && (
          <p role="status">
            {tr("正在读取会议详情…", "Loading venue details…")}
          </p>
        )}
        {venueError && (
          <div role="alert" className="venue-detail-error">
            <span>
              {tr(
                "会议不存在或暂时无法读取。",
                "This venue is unavailable or could not be loaded.",
              )}
            </span>
            <button
              className="text-button"
              onClick={() => setAttempt((v) => v + 1)}
            >
              {tr("重试", "Retry")}
            </button>
            <button className="text-button" onClick={closeDetails}>
              {tr("关闭", "Dismiss")}
            </button>
          </div>
        )}
        {filters.kind === "conference" && (
          <div
            className="venue-status-tabs"
            aria-label={tr("日期状态", "Date status")}
          >
            {[
              ["upcoming", tr("即将截止", "Upcoming")],
              ["all", tr("全部会议", "All venues")],
              ["expired", tr("已截止", "Closed")],
              ["unknown", tr("日期待公布", "Dates pending")],
            ].map(([value, label]) => (
              <button
                key={value}
                aria-pressed={filters.status === value}
                className={filters.status === value ? "selected" : ""}
                onClick={() => changeFilters({ status: value })}
              >
                {label}
              </button>
            ))}
          </div>
        )}
        <section
          ref={results}
          className="conference-results"
          tabIndex={-1}
          aria-busy={busy}
          aria-label={tr("会议与期刊列表", "Conference and journal list")}
        >
          <VenuePagination
            page={page}
            total={data.total}
            count={data.items.length}
            busy={busy}
            onChange={changePage}
          />
          {busy ? (
            <Loading label={tr("正在读取目录…", "Loading directory…")} />
          ) : error ? (
            <Failure
              label={tr("目录暂不可用。", "The directory could not be loaded.")}
              retry={() => setAttempt((v) => v + 1)}
            />
          ) : !data.items.length ? (
            <div className="venue-empty">
              <Empty
                title={
                  view === "followed" && !followed.length
                    ? tr("尚未关注会议", "No followed venues yet")
                    : tr(
                        "没有符合筛选条件的条目",
                        "No venues match these filters",
                      )
                }
                body={
                  view === "followed" && !followed.length
                    ? tr(
                        "在会议卡片、表格或详情中点击星标，即可加入此设备的关注列表。",
                        "Use the star on a venue card, table row or details to follow it on this device.",
                      )
                    : tr(
                        "尝试全部日期状态、其他领域或清除搜索。",
                        "Try all date states, another field or clear the search.",
                      )
                }
              />
              <div>
                {view === "followed" && !followed.length ? (
                  <>
                    <button
                      className="button secondary"
                      onClick={() => selectView("systems")}
                    >
                      {tr(
                        "查看体系结构与 AI Infra",
                        "Browse Architecture & AI Infra",
                      )}
                    </button>
                    <button
                      className="text-button"
                      onClick={() => selectView("ccf")}
                    >
                      {tr("查看 CCF 会议", "Browse CCF conferences")}
                    </button>
                  </>
                ) : (
                  <>
                    <button
                      className="button secondary"
                      onClick={() => changeFilters({ status: "all" })}
                    >
                      {tr("查看全部日期状态", "Show all date states")}
                    </button>
                    <button className="text-button" onClick={reset}>
                      {tr("重置筛选", "Reset filters")}
                    </button>
                  </>
                )}
              </div>
            </div>
          ) : (
            <>
              {displayMode === "timeline" &&
              filters.kind === "conference" &&
              desktopControls ? (
                <VenueTimeline
                  items={data.items}
                  now={now}
                  onOpen={openDetails}
                />
              ) : (
                <VenueResults
                  items={data.items}
                  now={now}
                  mode={displayMode === "table" ? "table" : "cards"}
                  followed={followed}
                  onFollow={toggleFollow}
                  onOpen={openDetails}
                />
              )}
            </>
          )}
          {!busy && !error && data.total > PAGE_SIZE && (
            <VenuePagination
              page={page}
              total={data.total}
              count={data.items.length}
              busy={busy}
              onChange={changePage}
            />
          )}
        </section>
        {selected && (
          <Dialog
            label={`${name(selected)} ${tr("会期详情", "venue details")}`}
            onClose={closeDetails}
            className="conference-dialog"
          >
            <header className="conference-dialog-header">
              <FollowButton
                item={selected}
                active={followed.includes(selected.id)}
                onToggle={toggleFollow}
              />
              <CalendarDays size={19} aria-hidden="true" />
              <span>
                {name(selected)} {displayEdition(selected, now).year || ""} ·{" "}
                {tr("会期详情", "Venue details")}
              </span>
              <CalendarDownload
                compact
                url={conferenceCalendarUrl(selected.id, locale)}
                label={
                  canExportCalendar(selected)
                    ? tr("导出会议日历", "Export venue calendar")
                    : tr("暂无可导出节点", "No dates to export")
                }
                disabled={!canExportCalendar(selected)}
              />
            </header>
            <ConferenceDetails
              item={selected}
              now={now}
              onOpenPaper={
                onOpenPaper
                  ? (paper) => {
                      setSelected(null);
                      setVenueId(null);
                      history.replaceState(
                        {},
                        "",
                        planningUrl(location.search, {
                          ...locationValue,
                          venue: null,
                        }),
                      );
                      onOpenPaper(paper);
                    }
                  : undefined
              }
            />
          </Dialog>
        )}
      </>
    </PlanningTimezone.Provider>
  );
}
