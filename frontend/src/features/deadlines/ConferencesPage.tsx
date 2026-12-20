import { useCallback, useEffect, useRef, useState } from "react";
import { CalendarDays } from "lucide-react";
import type { Conference, ConferenceList, Paper } from "../../shared/types";
import { usePreferences } from "../settings/preferences";
import { Dialog } from "../../shared/Dialog";
import { Empty, Failure, Loading } from "../../shared/State";
import {
  conferenceCalendarUrl,
  loadConferences,
  loadVenue,
  type ConferenceFilters,
} from "./api";
import { name, displayEdition, canExportCalendar } from "./conferenceUtils";
import { VenuePagination } from "./VenuePagination";
import { ConferenceDetails } from "./ConferenceDetails";
import { VenueResults, FollowButton } from "./VenueResults";
import { useVenuePreferences } from "./venuePreferences";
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
import "./layout.css";
import { ConferenceControls } from "./ConferenceControls";
import { DeadlineSyncStatus } from "./DeadlineSyncStatus";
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
  const reloadList = useCallback(() => setAttempt((value) => value + 1), []);
  return (
    <PlanningTimezone.Provider value={timezone}>
      <div className="deadlines-page">
        <header className="page-heading conference-heading">
          <div className="deadline-page-title">
            <h1>{tr("会议与截稿", "Conferences and deadlines")}</h1>
            <span>CCF 2026</span>
          </div>
          <DeadlineSyncStatus
            sync={data.sync}
            warning={warning}
            busy={busy}
            coverage={data.coverage}
            onReload={reloadList}
          />
        </header>
        <ConferenceControls
          view={view}
          onView={selectView}
          filters={filters}
          onFilters={changeFilters}
          query={query}
          onQuery={setQuery}
          data={data}
          mode={displayMode}
          onMode={setDisplayMode}
          priority={prioritizeFollowed}
          onPriority={(value) => {
            setPrioritizeFollowed(value);
            setPage(1);
          }}
          timezone={timezone}
          onTimezone={setTimezone}
          onShare={share}
          shareState={shareState}
          followed={followed}
        />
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
                    ? tr(
                        "导出会议日历；仅日期节点为全天标记",
                        "Export venue calendar; date-only nodes use all-day markers",
                      )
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
      </div>
    </PlanningTimezone.Provider>
  );
}
