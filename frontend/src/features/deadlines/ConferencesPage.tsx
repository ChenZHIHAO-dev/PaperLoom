import { useCallback, useEffect, useRef, useState } from "react";
import {
  ArrowUpRight,
  CalendarDays,
  Clock3,
  ExternalLink,
  MapPin,
  Search,
} from "lucide-react";
import type {
  Conference,
  ConferenceList,
  DeadlineEvent,
  Paper,
} from "../../shared/types";
import { usePreferences } from "../settings/preferences";
import { Dialog } from "../../shared/Dialog";
import { Empty, Failure, Loading } from "../../shared/State";
import {
  loadConferencePapers,
  loadConferences,
  type ConferenceFilters,
} from "./api";

const PAGE_SIZE = 12;
const defaults: ConferenceFilters = {
  rank: "A,B",
  field: "ai",
  kind: "conference",
  status: "upcoming",
  query: "",
};
const deadlineTypes = new Set([
  "abstract",
  "full",
  "submission",
  "paper",
  "account",
  "account_creation",
  "account_registration",
  "openreview_account",
  "registration",
  "camera_ready",
]);
function name(item: Conference) {
  return item.name || item.short_name || item.title || item.id;
}
function fieldName(item: Conference, locale: string) {
  return locale === "zh"
    ? item.ccf_field_zh || item.field_zh
    : item.ccf_field_en || item.field_en;
}
function formatDate(raw: string | undefined | null, locale: string) {
  if (!raw) return "";
  const date = raw.match(/^\d{4}-\d{2}-\d{2}/)?.[0];
  if (!date) return raw;
  return new Date(`${date}T12:00:00Z`).toLocaleDateString(
    locale === "zh" ? "zh-CN" : "en-GB",
    { year: "numeric", month: "short", day: "numeric", timeZone: "UTC" },
  );
}
function formatMoment(raw: string | undefined | null, locale: string) {
  if (!raw) return "";
  const value = new Date(raw);
  return Number.isNaN(value.valueOf())
    ? raw
    : value.toLocaleString(locale === "zh" ? "zh-CN" : "en-GB", {
        month: "short",
        day: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      });
}
/** Compare reported precision in its original timezone; never add a displayed clock. */
function passed(event: DeadlineEvent, now: number): boolean | undefined {
  if (event.utc) {
    const time = Date.parse(event.utc);
    if (Number.isFinite(time)) return now > time;
  }
  if (!event.date) return undefined;
  let zone = event.timezone || "",
    current = new Date(now);
  if (/AoE/i.test(zone)) zone = "Etc/GMT+12";
  const fixed = zone.match(/UTC([+-])(\d{1,2})(?::(\d{2}))?/);
  if (fixed) {
    current = new Date(
      now +
        (Number(fixed[2]) * 60 + Number(fixed[3] || 0)) *
          (fixed[1] === "+" ? 1 : -1) *
          60000,
    );
    zone = "UTC";
  }
  if (zone)
    try {
      const parts = new Intl.DateTimeFormat("en-GB", {
        timeZone: zone,
        year: "numeric",
        month: "2-digit",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
        hourCycle: "h23",
      }).formatToParts(current);
      const get = (key: string) =>
        parts.find((p) => p.type === key)?.value || "";
      const today = `${get("year")}-${get("month")}-${get("day")}`;
      if (event.precision === "date") return today > event.date.slice(0, 10);
      if (event.time)
        return (
          `${today}T${get("hour")}:${get("minute")}` >
          `${event.date.slice(0, 10)}T${event.time.slice(0, 5)}`
        );
    } catch {
      /* Retain server state for source timezone names unsupported by this browser. */
    }
  if (event.status === "expired") return true;
  if (event.status === "upcoming" || event.status === "date_only") return false;
  return undefined;
}
function isDeadline(event: DeadlineEvent) {
  return event.is_deadline ?? deadlineTypes.has(event.type);
}
function nextEvent(item: Conference, now: number) {
  return (item.events || [])
    .filter(
      (e) =>
        isDeadline(e) && e.type !== "camera_ready" && passed(e, now) === false,
    )
    .sort((a, b) => (a.utc || a.date).localeCompare(b.utc || b.date))[0];
}
function trackName(track: string, locale: string) {
  const labels: Record<string, [string, string]> = {
    main: ["主会", "Main track"],
    regular: ["常规论文", "Regular papers"],
    industry: ["行业论文", "Industry papers"],
    research: ["研究论文", "Research papers"],
    regular_and_industry: ["常规与行业论文", "Regular and industry"],
    research_and_operational_systems: [
      "研究与系统论文",
      "Research and operational systems",
    ],
  };
  return labels[track]?.[locale === "zh" ? 0 : 1] || track.replaceAll("_", " ");
}

function VenuePagination({
  page,
  total,
  count,
  busy,
  onChange,
}: {
  page: number;
  total: number;
  count: number;
  busy: boolean;
  onChange: (page: number) => void;
}) {
  const { tr } = usePreferences(),
    pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  return (
    <nav
      className="venue-pagination"
      aria-label={tr("会议与期刊分页", "Venue pagination")}
    >
      <span aria-live="polite">
        {busy
          ? tr("加载中…", "Loading…")
          : tr(
              `共 ${total} 项${count ? `，第 ${(page - 1) * PAGE_SIZE + 1}–${(page - 1) * PAGE_SIZE + count} 项` : ""}`,
              `${total} venues${count ? ` · ${(page - 1) * PAGE_SIZE + 1}–${(page - 1) * PAGE_SIZE + count}` : ""}`,
            )}
      </span>
      {pages > 1 && (
        <div>
          <button
            disabled={busy || page === 1}
            onClick={() => onChange(page - 1)}
          >
            {tr("上一页", "Previous")}
          </button>
          <span>
            {page} / {pages}
          </span>
          <button
            disabled={busy || page >= pages}
            onClick={() => onChange(page + 1)}
          >
            {tr("下一页", "Next")}
          </button>
        </div>
      )}
    </nav>
  );
}

function RelatedPapers({
  item,
  onOpenPaper,
}: {
  item: Conference;
  onOpenPaper?: (paper: Paper) => void;
}) {
  const { locale, tr } = usePreferences();
  const [page, setPage] = useState(1),
    [data, setData] = useState<{ items: Paper[]; total: number }>({
      items: [],
      total: 0,
    }),
    [busy, setBusy] = useState(true),
    [error, setError] = useState(false),
    [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setBusy(true);
    setError(false);
    loadConferencePapers(item.id, (page - 1) * PAGE_SIZE, PAGE_SIZE)
      .then((v) => {
        if (live) setData(v);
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
  }, [item.id, page, attempt]);
  if (busy)
    return <Loading label={tr("正在读取相关论文…", "Loading venue papers…")} />;
  if (error)
    return (
      <Failure
        label={tr("论文列表暂不可用。", "Venue papers could not be loaded.")}
        retry={() => setAttempt((v) => v + 1)}
      />
    );
  return (
    <section className="venue-papers">
      <p className="conference-timezone-hint">
        {tr(
          "展示本地已入库且发表信息与该会议／期刊匹配的历届论文，不限当前届次。",
          "Locally indexed papers with matching publication information are shown across editions.",
        )}
      </p>
      {!data.items.length ? (
        <Empty
          title={tr("尚无匹配的入库论文", "No indexed papers match yet")}
          body={tr(
            "会议目录与论文采集分别维护；可通过下方 DBLP 或官方来源查找论文。",
            "The venue directory and paper collection are maintained separately. Find papers through the DBLP or official links below.",
          )}
        />
      ) : (
        <>
          <div className="venue-paper-list">
            {data.items.map((p) => (
              <article key={p.id}>
                <span>{p.publication?.year || p.year}</span>
                {onOpenPaper ? (
                  <button onClick={() => onOpenPaper(p)}>
                    {locale === "zh" ? p.title_zh || p.title : p.title}
                  </button>
                ) : (
                  <a href={p.url} target="_blank" rel="noreferrer">
                    {locale === "zh" ? p.title_zh || p.title : p.title}
                    <ExternalLink size={14} />
                  </a>
                )}
                <p>{p.authors?.join(", ")}</p>
              </article>
            ))}
          </div>
          <VenuePagination
            page={page}
            total={data.total}
            count={data.items.length}
            busy={busy}
            onChange={setPage}
          />
        </>
      )}
    </section>
  );
}

function ConferenceDetails({
  item,
  now,
  onOpenPaper,
}: {
  item: Conference;
  now: number;
  onOpenPaper?: (paper: Paper) => void;
}) {
  const { locale, tr } = usePreferences(),
    [tab, setTab] = useState<"dates" | "papers">("dates");
  const events = [...(item.events || [])].sort((a, b) =>
      a.date.localeCompare(b.date),
    ),
    groups = [...new Set(events.map((e) => e.track || ""))],
    next = nextEvent(item, now);
  return (
    <>
      <div
        className="conference-detail-tabs"
        role="tablist"
        aria-label={tr("会议详情分区", "Venue detail sections")}
      >
        <button
          role="tab"
          aria-selected={tab === "dates"}
          onClick={() => setTab("dates")}
        >
          {tr("重要节点", "Important dates")}
        </button>
        <button
          role="tab"
          aria-selected={tab === "papers"}
          onClick={() => setTab("papers")}
        >
          {tr("相关论文", "Papers")}
        </button>
      </div>
      <div className="conference-detail-body">
        <div className="conference-detail-identity">
          <div className="venue-detail-badges">
            <span className="ccf-badge">
              {item.ccf_rank
                ? `CCF ${item.ccf_rank}`
                : tr("未列入 CCF 分级", "Not CCF ranked")}
            </span>
            <span className="conference-field">{fieldName(item, locale)}</span>
          </div>
          <h2>
            {name(item)} {item.year || ""}
          </h2>
          {item.full_name && <p>{item.full_name}</p>}
        </div>
        {tab === "papers" ? (
          <RelatedPapers key={item.id} item={item} onOpenPaper={onOpenPaper} />
        ) : (
          <>
            <dl className="conference-facts">
              {item.location && (
                <div>
                  <dt>
                    <MapPin size={16} aria-hidden="true" />
                    {tr("举办地点", "Location")}
                  </dt>
                  <dd>{item.location}</dd>
                </div>
              )}
              {item.start_date && (
                <div>
                  <dt>
                    <CalendarDays size={16} aria-hidden="true" />
                    {tr("会议日期", "Conference dates")}
                  </dt>
                  <dd>
                    {formatDate(item.start_date, locale)}
                    {item.end_date && item.end_date !== item.start_date
                      ? ` – ${formatDate(item.end_date, locale)}`
                      : ""}
                  </dd>
                </div>
              )}
              {item.main_start_date &&
                (item.main_start_date !== item.start_date ||
                  item.main_end_date !== item.end_date) && (
                  <div>
                    <dt>{tr("主会日期", "Main conference")}</dt>
                    <dd>
                      {formatDate(item.main_start_date, locale)}
                      {item.main_end_date
                        ? ` – ${formatDate(item.main_end_date, locale)}`
                        : ""}
                    </dd>
                  </div>
                )}
            </dl>
            {(item.date_note_zh || item.date_note_en) && (
              <p className="conference-detail-note">
                {locale === "zh"
                  ? item.date_note_zh || item.date_note_en
                  : item.date_note_en || item.date_note_zh}
              </p>
            )}
            {item.date_conflict && (
              <aside className="conference-date-conflict">
                <strong>
                  {tr("来源日期存在差异", "Date sources disagree")}
                </strong>
                <p>
                  {tr(
                    "当前展示优先采用官方日期；社区日历的不同日期保留供核对。",
                    "Official dates take priority. Differing community dates are retained for comparison.",
                  )}
                </p>
                {(item.conflicting_events || []).map((entry, index) => (
                  <p key={`${entry.type}-${index}`}>
                    {entry.type === "abstract"
                      ? tr("摘要", "Abstract")
                      : entry.type === "full"
                        ? tr("全文", "Full paper")
                        : entry.type}
                    ：{tr("官方", "Official")}{" "}
                    {formatDate(entry.official_date, locale)} /{" "}
                    {tr("社区", "Community")}{" "}
                    {formatDate(entry.community_date, locale)}
                  </p>
                ))}
              </aside>
            )}
            <section className="conference-deadlines">
              <h3>{tr("重要时间节点", "Important dates")}</h3>
              <p className="conference-timezone-hint">
                {tr(
                  "保留来源时区与日期精度；未公布具体时刻时只显示日期。",
                  "Original timezones and precision are retained. Dates without a published clock stay date-only.",
                )}
              </p>
              {events.length ? (
                groups.map((track) => (
                  <section className="deadline-track" key={track || "main"}>
                    {track && <h4>{trackName(track, locale)}</h4>}
                    <ol className="deadline-timeline">
                      {events
                        .filter((e) => (e.track || "") === track)
                        .map((event, index) => {
                          const past = passed(event, now),
                            deadline = isDeadline(event),
                            state =
                              event.type === "account_creation"
                                ? past === true
                                  ? tr("建议日期已过", "Suggested date passed")
                                  : tr("建议完成", "Recommended by")
                                : deadline
                                  ? past === undefined
                                    ? tr("时间待核验", "Timing unconfirmed")
                                    : past === true
                                      ? tr("已截止", "Closed")
                                      : event === next
                                        ? tr("下一节点", "Next action")
                                        : tr("待截止", "Upcoming")
                                  : past === true
                                    ? tr("日期已过", "Date passed")
                                    : tr("已公布日期", "Date announced");
                          return (
                            <li
                              className={`deadline-event ${past === true ? "past" : ""} ${event === next ? "next" : ""}`}
                              key={`${event.type}-${event.date}-${index}`}
                            >
                              <div className="deadline-event-label">
                                <span>
                                  {locale === "zh"
                                    ? event.label_zh
                                    : event.label_en}
                                </span>
                                <span
                                  className={
                                    event === next ? "deadline-next" : ""
                                  }
                                >
                                  {state}
                                </span>
                              </div>
                              {event.source_url ? (
                                <a
                                  href={event.source_url}
                                  target="_blank"
                                  rel="noreferrer"
                                >
                                  {formatDate(event.date, locale)}
                                  {event.precision === "minute" && event.time
                                    ? ` ${event.time}`
                                    : ""}
                                  <ExternalLink size={14} aria-hidden="true" />
                                </a>
                              ) : (
                                <strong className="deadline-date">
                                  {formatDate(event.date, locale)}
                                </strong>
                              )}
                              <small>
                                {event.timezone ||
                                  tr("时区未公布", "Timezone not specified")}
                                {event.precision === "date"
                                  ? tr(" · 仅公布日期", " · Date only")
                                  : ""}
                              </small>
                              <small>
                                {event.source_kind === "community"
                                  ? tr("社区日历记录", "Community calendar")
                                  : tr("官方来源", "Official source")}
                                {event.verified_at
                                  ? ` · ${tr("检查", "Checked")} ${formatDate(event.verified_at, locale)}`
                                  : ""}
                              </small>
                              {event.requires_existing_abstract && (
                                <p className="deadline-eligibility">
                                  {tr(
                                    "本轮摘要已截止，全文提交需已有摘要登记。",
                                    "The abstract deadline has passed. Full-paper submission requires an existing abstract registration.",
                                  )}
                                </p>
                              )}
                            </li>
                          );
                        })}
                    </ol>
                  </section>
                ))
              ) : (
                <p className="deadline-state">
                  <Clock3 size={17} aria-hidden="true" />
                  <span>
                    {item.kind === "journal"
                      ? tr(
                          "期刊没有统一的年度截稿日期；常规投稿、专刊与特定轮次以期刊通知为准。",
                          "Journals have no shared annual deadline. Check journal notices for regular submissions, special issues and specific rounds.",
                        )
                      : (locale === "zh" ? item.reason_zh : item.reason_en) ||
                        tr(
                          "当前没有已核验的本届日期，后续校准后更新。",
                          "No checked dates are available for this edition. Future source checks may add them.",
                        )}
                  </span>
                </p>
              )}
            </section>
            {(item.eligibility_note_zh || item.eligibility_note_en) && (
              <p className="conference-detail-note">
                {locale === "zh"
                  ? item.eligibility_note_zh
                  : item.eligibility_note_en}
              </p>
            )}
          </>
        )}
        <div className="venue-source-links">
          {item.bibliography_url && (
            <a
              className="button secondary"
              href={item.bibliography_url}
              target="_blank"
              rel="noreferrer"
            >
              {tr("DBLP 论文目录", "Papers on DBLP")}
              <ExternalLink size={15} aria-hidden="true" />
            </a>
          )}
          {(item.website || item.url) && (
            <a
              className="button secondary"
              href={item.website || item.url}
              target="_blank"
              rel="noreferrer"
            >
              {tr("官方来源", "Official source")}
              <ExternalLink size={15} aria-hidden="true" />
            </a>
          )}
          {item.classification_source && (
            <a
              className="text-link"
              href={item.classification_source}
              target="_blank"
              rel="noreferrer"
            >
              {tr("CCF 分类依据", "CCF classification source")}
              <ExternalLink size={14} aria-hidden="true" />
            </a>
          )}
        </div>
      </div>
    </>
  );
}

export function ConferencesPage({
  onOpenPaper,
}: {
  onOpenPaper?: (paper: Paper) => void;
}) {
  const { locale, tr } = usePreferences();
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
  const closeDetails = useCallback(() => setSelected(null), []),
    results = useRef<HTMLElement>(null),
    loadedKey = useRef("");
  const key = JSON.stringify([filters, page]);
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
    loadConferences(filters, (page - 1) * PAGE_SIZE, PAGE_SIZE)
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
    setFilters((current) => ({ ...current, ...patch }));
    setPage(1);
  }
  function changePage(value: number) {
    if (busy) return;
    setPage(value);
    results.current?.scrollIntoView({ block: "start" });
    results.current?.focus({ preventScroll: true });
  }
  function reset() {
    setFilters({
      ...defaults,
      status: filters.kind === "journal" ? "all" : "upcoming",
      kind: filters.kind,
    });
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
        {(["conference", "journal"] as const).map((kind) => (
          <button
            key={kind}
            className={filters.kind === kind ? "selected" : ""}
            aria-pressed={filters.kind === kind}
            onClick={() =>
              changeFilters({
                kind,
                status: kind === "journal" ? "all" : "upcoming",
              })
            }
          >
            {kind === "conference"
              ? tr("会议", "Conferences")
              : tr("期刊", "Journals")}
          </button>
        ))}
      </div>
      <div className="conference-filter-bar">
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
            ].map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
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
          ? tr(
              "CCF A 优先，其次 B；同级按最近投稿节点排列。未公布日期可在“日期待公布”中查看。",
              "CCF A precedes B; venues within each rank follow their next submission date. Find unknown dates under Dates pending.",
            )
          : tr(
              "期刊按 CCF 级别排列；特定专刊和轮次以来源通知为准。",
              "Journals are ordered by CCF rank. Check source notices for special issues and submission rounds.",
            )}
      </p>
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
              title={tr(
                "没有符合筛选条件的条目",
                "No venues match these filters",
              )}
              body={tr(
                "尝试全部日期状态、其他领域或清除搜索。",
                "Try all date states, another field or clear the search.",
              )}
            />
            <div>
              <button
                className="button secondary"
                onClick={() => changeFilters({ status: "all" })}
              >
                {tr("查看全部日期状态", "Show all date states")}
              </button>
              <button className="text-button" onClick={reset}>
                {tr("重置筛选", "Reset filters")}
              </button>
            </div>
          </div>
        ) : (
          <div className="conference-grid">
            {data.items.map((item) => {
              const upcoming = nextEvent(item, now),
                last = (item.events || [])
                  .filter((e) => isDeadline(e) && e.type !== "camera_ready")
                  .at(-1),
                event = upcoming || last,
                closed = !!event && passed(event, now) === true,
                time = event?.utc ? Date.parse(event.utc) : NaN,
                days = Number.isFinite(time)
                  ? Math.max(0, Math.ceil((time - now) / 86400000))
                  : undefined;
              return (
                <article className="conference-card" key={item.id}>
                  <button
                    className="conference-card-open"
                    onClick={() => setSelected(item)}
                    aria-label={`${tr("查看会期详情", "View venue details")}: ${name(item)} ${item.year || ""}`}
                  >
                    <div className="conference-card-top">
                      <span className="ccf-badge">
                        {item.ccf_rank
                          ? `CCF ${item.ccf_rank}`
                          : tr("未分级", "Unranked")}
                      </span>
                      <span className="conference-year">
                        {item.year ||
                          (item.kind === "journal"
                            ? tr("期刊", "Journal")
                            : tr("本届待公布", "Edition pending"))}
                      </span>
                    </div>
                    <h2>{name(item)}</h2>
                    <p className="venue-full-name">
                      {item.full_name || item.title}
                    </p>
                    <p className="conference-field">
                      {fieldName(item, locale)}
                    </p>
                    {item.location && (
                      <p className="conference-location">
                        <MapPin size={14} aria-hidden="true" />
                        {item.location}
                      </p>
                    )}
                    <div className="conference-card-deadline">
                      <span>
                        {item.kind === "journal"
                          ? tr("投稿安排", "Submissions")
                          : upcoming
                            ? tr("下一投稿节点", "Next submission action")
                            : closed
                              ? tr("已截止", "Closed")
                              : tr("日期状态", "Date status")}
                      </span>
                      <strong>
                        {event
                          ? formatDate(event.date, locale)
                          : item.kind === "journal"
                            ? tr("查看期刊通知", "Check journal notices")
                            : tr("待公布／待核验", "Pending / not checked")}
                      </strong>
                      <small>
                        {event
                          ? `${locale === "zh" ? event.label_zh : event.label_en}${days !== undefined && !closed ? ` · ${tr(`约 ${days} 天`, `about ${days} days`)}` : ""}`
                          : item.kind === "journal"
                            ? tr(
                                "常规投稿与专刊分别安排",
                                "Regular submissions and special issues differ",
                              )
                            : tr(
                                "不按往年日期推算",
                                "Previous years are not used to infer dates",
                              )}
                      </small>
                    </div>
                    <span className="conference-view-details">
                      {tr("重要节点与论文", "Dates and papers")}
                      <ArrowUpRight size={17} aria-hidden="true" />
                    </span>
                  </button>
                </article>
              );
            })}
          </div>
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
            <CalendarDays size={19} aria-hidden="true" />
            <span>
              {name(selected)} {selected.year || ""} ·{" "}
              {tr("会期详情", "Venue details")}
            </span>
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
