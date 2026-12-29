import { useEffect, useState } from "react";
import { CalendarDays, Clock3, ExternalLink, MapPin } from "lucide-react";
import type { Conference, Paper } from "../../shared/types";
import { usePreferences } from "../settings/preferences";
import { Empty, Failure, Loading } from "../../shared/State";
import { loadConferencePapers } from "./api";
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
  originalEventTime,
  dateOnlyNote,
  advisoryTypes,
  submissionTypes,
} from "./conferenceUtils";
import { EligibilityBadge } from "./VenueResults";
import { VenuePagination } from "./VenuePagination";
import { usePlanningTimezone } from "./PlanningTimezone";
import { DateChanges } from "./DateChanges";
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
            <DateChanges item={item} />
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
                  "日期型节点按来源时区的日历天数计数；日历导出为全天标记。",
                  "Date-only countdowns use source-zone calendar days; calendar exports use all-day markers.",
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
                  const sources = new Map<
                    string,
                    { kind: string; checked: string; urls: Set<string> }
                  >();
                  for (const event of grouped) {
                    const checked = (
                      event.verified_at ||
                      event.source_checked_at ||
                      ""
                    ).slice(0, 10);
                    const kind = event.source_kind || "unknown";
                    const key = `${kind}|${checked}`;
                    if (!sources.has(key))
                      sources.set(key, { kind, checked, urls: new Set() });
                    if (event.source_url)
                      sources.get(key)!.urls.add(event.source_url);
                  }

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
                      <div className="track-provenance">
                        {[...sources.values()].map((source, index) => (
                          <span key={index}>
                            {source.kind === "community"
                              ? tr("社区日历", "Community calendar")
                              : source.kind === "official"
                                ? tr("官网", "Official")
                                : tr("来源待核验", "Source unconfirmed")}
                            {source.checked
                              ? ` · ${tr("检查", "Checked")} ${source.checked}`
                              : ""}
                            {[...source.urls].map((url, sourceIndex) => (
                              <a
                                key={url}
                                href={url}
                                target="_blank"
                                rel="noreferrer"
                                aria-label={`${tr("来源", "Source")} ${sourceIndex + 1}`}
                              >
                                {/CallForPapers/i.test(url)
                                  ? tr("征稿页", "CFP")
                                  : /Dates|dates/.test(url)
                                    ? tr("日期页", "Dates")
                                    : tr("来源链接", "Source link")}
                                <ExternalLink size={12} aria-hidden="true" />
                              </a>
                            ))}
                          </span>
                        ))}
                      </div>
                      <ol className="deadline-timeline">
                        {grouped.map((event, index) => {
                          const past = passed(event, now),
                            deadline = isDeadline(event),
                            state = advisoryTypes.has(event.type)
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
                              className={`deadline-event ${past === true ? "past" : ""} ${event === next ? "next" : ""} ${submissionTypes.has(event.type) ? "submission-event" : "secondary-event"}`}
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
                              <strong className="deadline-date">
                                {originalEventTime(event, locale)}
                              </strong>
                              {localEventTime(event, locale, timezone) && (
                                <small className="deadline-local-time">
                                  {localEventTime(event, locale, timezone)}
                                </small>
                              )}
                              {event.precision !== "minute" && (
                                <small className="date-only-note">
                                  {dateOnlyNote(event, locale)}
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
