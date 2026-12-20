import { useCallback, useEffect, useRef, useState } from "react";
import { CalendarDays, Clock3, LayoutGrid, List, Search } from "lucide-react";
import type { Conference, ConferenceList, Paper } from "../../shared/types";
import { usePreferences } from "../settings/preferences";
import { Dialog } from "../../shared/Dialog";
import { Empty, Failure, Loading } from "../../shared/State";
import {
  followedCalendarUrl,
  conferenceCalendarUrl,
  loadConferences,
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
import "./planning.css";
const PAGE_SIZE = 12;
const defaults: ConferenceFilters = {
  profile: "all",
  sort: "rank",
  days: 0,
  rank: "A,B",
  field: "ai",
  kind: "conference",
  status: "upcoming",
  query: "",
};
export function ConferencesPage({
  onOpenPaper,
}: {
  onOpenPaper?: (paper: Paper) => void;
}) {
  const { locale, tr } = usePreferences();
  const { followed, toggleFollow, displayMode, setDisplayMode } =
    useVenuePreferences();
  const [view, setView] = useState<"ccf" | "systems" | "followed" | "journals">(
    "ccf",
  );
  const [filters, setFilters] = useState<ConferenceFilters>(defaults),
    [query, setQuery] = useState(""),
    [data, setData] = useState<ConferenceList>({
      items: [],
      total: 0,
      offset: 0,
      limit: PAGE_SIZE,
    }),
    [page, setPage] = useState(1),
    [busy, setBusy] = useState(true),
    [error, setError] = useState(false),
    [warning, setWarning] = useState(false),
    [attempt, setAttempt] = useState(0),
    [now, setNow] = useState(Date.now),
    [selected, setSelected] = useState<Conference | null>(null);
  const [prioritizeFollowed, setPrioritizeFollowed] = useState(false);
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
  const closeDetails = useCallback(() => setSelected(null), []),
    results = useRef<HTMLElement>(null),
    loadedKey = useRef("");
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
    setFilters(
      view === "systems" || view === "followed"
        ? {
            ...defaults,
            profile: view === "systems" ? "ai_systems" : "all",
            field: "all",
            rank: "all",
            status: "all",
            sort: "deadline",
          }
        : {
            ...defaults,
            kind: filters.kind,
            status: filters.kind === "journal" ? "all" : "upcoming",
          },
    );
    setQuery("");
    setPage(1);
  }
  function selectView(section: typeof view) {
    setView(section);
    setFilters(
      section === "systems" || section === "followed"
        ? {
            ...defaults,
            profile: section === "systems" ? "ai_systems" : "all",
            field: "all",
            rank: "all",
            status: "all",
            sort: "deadline",
          }
        : {
            ...defaults,
            kind: section === "journals" ? "journal" : "conference",
            status: section === "journals" ? "all" : "upcoming",
          },
    );
    setQuery("");
    setPage(1);
  }
  const sync = data.sync,
    syncWarning = sync?.status === "degraded";
  return (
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
            aria-label={tr("搜索会议或期刊", "Search conferences or journals")}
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
                {tr("时间范围", "Time window")}
                <select
                  value={filters.days}
                  disabled={filters.status !== "upcoming"}
                  onChange={(e) =>
                    changeFilters({
                      days: Number(e.target.value) as ConferenceFilters["days"],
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
          <VenueResults
            items={data.items}
            now={now}
            mode={displayMode}
            followed={followed}
            onFollow={toggleFollow}
            onOpen={setSelected}
          />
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
                    closeDetails();
                    onOpenPaper(paper);
                  }
                : undefined
            }
          />
        </Dialog>
      )}
    </>
  );
}
