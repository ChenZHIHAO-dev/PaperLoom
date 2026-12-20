import { useEffect, useState } from "react";
import { CalendarDays, Clock3, ExternalLink, MapPin } from "lucide-react";
import type { Conference, Paper } from "../../shared/types";
import { usePreferences } from "../settings/preferences";
import { Empty, Failure, Loading } from "../../shared/State";
import { conferenceCalendarUrl, loadConferencePapers } from "./api";
import {
  name,
  fieldName,
  formatDate,
  passed,
  nextEvent,
  localEventTime,
  sourceLabel,
  isDeadline,
  trackName,
  displayEdition,
  canExportCalendar,
} from "./conferenceUtils";
import { EligibilityBadge } from "./VenueResults";
import { CalendarDownload } from "./CalendarDownload";
import { VenuePagination } from "./VenuePagination";
import { usePlanningTimezone } from "./PlanningTimezone";
const PAGE_SIZE = 12;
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

export function ConferenceDetails({
  item: originalItem,
  now,
  onOpenPaper,
}: {
  item: Conference;
  now: number;
  onOpenPaper?: (paper: Paper) => void;
}) {
  const item = displayEdition(originalItem, now);
  const timezone = usePlanningTimezone();
  const { locale, tr } = usePreferences(),
    [tab, setTab] = useState<"dates" | "papers">("dates");
  const events = [...(item.events || [])].sort((a, b) =>
      a.date.localeCompare(b.date),
    ),
    groups = [
      ...new Set(
        events.map(
          (e) => `${e.edition_year || item.year || ""}::${e.track || "main"}`,
        ),
      ),
    ],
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
                : tr("未收录 CCF", "Outside CCF directory")}
            </span>
            <span className="conference-field">{fieldName(item, locale)}</span>
          </div>
          <h2>
            {name(item)} {item.year || ""}
          </h2>
          {item.full_name && <p>{item.full_name}</p>}
          <EligibilityBadge item={item} />
          <span className="conference-source-label">
            {sourceLabel(item, locale)}
          </span>
        </div>
        {tab === "papers" ? (
          <RelatedPapers key={item.id} item={item} onOpenPaper={onOpenPaper} />
        ) : (
          <>
            {item.kind !== "journal" && (
              <div className="conference-calendar-action">
                <CalendarDownload
                  url={conferenceCalendarUrl(item.id, locale)}
                  label={
                    canExportCalendar(item)
                      ? tr("导出日历", "Export calendar")
                      : tr("暂无可导出节点", "No dates to export")
                  }
                  disabled={!canExportCalendar(item)}
                />
                <p>
                  {tr(
                    "仅公布日期的节点显示为全天标记，不代表具体截稿钟点。",
                    "Date-only milestones appear as all-day markers, not exact submission times.",
                  )}
                </p>
              </div>
            )}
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
                groups.map((group) => {
                  const grouped = events.filter(
                    (e) =>
                      `${e.edition_year || item.year || ""}::${e.track || "main"}` ===
                      group,
                  );
                  const [year, rawTrack] = group.split("::");
                  const track = rawTrack.replace(/^\d{4}[·:/ -]+/, "");
                  const allPast = grouped.every((e) => passed(e, now) === true);
                  return (
                    <details
                      className="deadline-track"
                      key={group}
                      open={!allPast}
                    >
                      <summary>
                        {year} {trackName(track, locale)}
                        {allPast ? (
                          <span>{tr("节点均已结束", "All dates passed")}</span>
                        ) : (
                          <>
                            <span className="track-expand-label">
                              {tr("展开节点", "Expand milestones")}
                            </span>
                            <span className="track-collapse-label">
                              {tr("收起节点", "Collapse milestones")}
                            </span>
                          </>
                        )}
                      </summary>
                      <ol className="deadline-timeline">
                        {grouped.map((event, index) => {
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
                              {localEventTime(event, locale, timezone) && (
                                <small className="deadline-local-time">
                                  {tr("显示时区：", "Selected zone: ")}
                                  {localEventTime(event, locale, timezone)}
                                </small>
                              )}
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
                    </details>
                  );
                })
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
