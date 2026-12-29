import { ArrowUpRight, MapPin, Star } from "lucide-react";
import type { Conference, DeadlineEvent } from "../../shared/types";
import { usePreferences } from "../settings/preferences";
import {
  name,
  fieldName,
  formatDate,
  nextEvent,
  passed,
  sourceLabel,
  submissionTypes,
  localEventTime,
  displayEdition,
  canExportCalendar,
  advisoryTypes,
  timelineScope,
  timelineStageEvent,
  originalEventTime,
  dateOnlyNote,
} from "./conferenceUtils";
import { CalendarDownload } from "./CalendarDownload";
import { conferenceCalendarUrl } from "./api";
import { usePlanningTimezone } from "./PlanningTimezone";
import { DateChangeBadge } from "./DateChanges";
import "./reading.css";

export function FollowButton({
  item,
  active,
  onToggle,
}: {
  item: Conference;
  active: boolean;
  onToggle: (id: string) => void;
}) {
  const { tr } = usePreferences();
  if (item.kind === "journal") return null;
  return (
    <button
      className={`venue-follow ${active ? "active" : ""}`}
      aria-pressed={active}
      aria-label={`${active ? tr("取消关注", "Unfollow") : tr("关注", "Follow")} ${name(item)}`}
      title={
        active ? tr("取消关注", "Unfollow") : tr("关注会议", "Follow venue")
      }
      onClick={() => onToggle(item.id)}
    >
      <Star
        size={19}
        fill={active ? "currentColor" : "none"}
        aria-hidden="true"
      />
    </button>
  );
}

export function EligibilityBadge({ item }: { item: Conference }) {
  const { tr } = usePreferences();
  const state = item.submission_eligibility;
  if (item.kind === "journal" || !state) return null;
  const label =
    state === "existing_abstract"
      ? tr("仅已登记摘要可补全文", "Existing abstracts only")
      : state === "closed"
        ? tr("新投稿已截止", "Submissions closed")
        : state === "new_submission"
          ? tr("新投稿未截止", "Submission deadline ahead")
          : tr("投稿资格待核验", "Eligibility unconfirmed");
  return <span className={`venue-eligibility ${state}`}>{label}</span>;
}

const stages = [
  ["abstract", ["abstract"], "摘要", "Abstract"],
  ["full", ["full", "submission"], "全文", "Paper"],
  [
    "rebuttal",
    ["rebuttal", "discussion_start", "rebuttal_start"],
    "Rebuttal",
    "Rebuttal",
  ],
  ["notification", ["notification", "final_decision"], "通知", "Decision"],
  ["conference", ["conference_start"], "开会", "Meeting"],
] as const;

export function MiniTimeline({ item, now }: { item: Conference; now: number }) {
  const { locale, tr } = usePreferences();
  if (item.kind === "journal")
    return (
      <span className="conference-source-label">
        {tr("按期刊投稿通知安排", "See journal submission notices")}
      </span>
    );
  const { year: edition, next, events } = timelineScope(item, now);
  const summary = item.edition_summaries?.find((e) => e.year === edition);
  const start =
    summary?.start_date ||
    (edition === item.year ? item.start_date : undefined);
  const crossYear =
    new Set([
      ...events.map((e) => e.date.slice(0, 4)),
      ...(start ? [start.slice(0, 4)] : []),
    ]).size > 1;
  return (
    <ol
      className="venue-mini-timeline"
      aria-label={tr("论文与会期阶段", "Paper and conference milestones")}
    >
      {stages.map(([id, types, zh, en]) => {
        const event: DeadlineEvent | undefined =
          timelineStageEvent(events, types, now, next) ||
          (id === "conference" && start
            ? {
                type: id,
                date: start,
                precision: "date",
                timezone: null,
                source_url: "",
                label_zh: zh,
                label_en: en,
              }
            : undefined);
        const isNext = !!event && event === nextEvent(item, now);
        const state = isNext
          ? "next"
          : event
            ? passed(event, now) === true
              ? "past"
              : "known"
            : "unknown";
        return (
          <li
            key={id}
            className={state}
            aria-current={isNext ? "step" : undefined}
          >
            <span className="stage-point" aria-hidden="true" />
            <span>{locale === "zh" ? zh : en}</span>
            <small>
              {event
                ? (crossYear
                    ? event.date.slice(2)
                    : event.date.slice(5)
                  ).replaceAll("-", "/")
                : tr("未公布", "TBA")}
            </small>
            {isNext && (
              <small className="stage-current-label">
                {tr("下一节点", "Next")}
              </small>
            )}
            <span className="sr-only">
              {event
                ? `${event.date} ${state === "past" ? tr("已过", "Passed") : tr("已公布", "Announced")}`
                : tr("未知日期", "Unknown date")}
            </span>
          </li>
        );
      })}
    </ol>
  );
}

function DateBlock({ item, now }: { item: Conference; now: number }) {
  const { locale, tr } = usePreferences();
  const timezone = usePlanningTimezone();
  const next = nextEvent(item, now);
  const last = (item.events || [])
    .filter(
      (e) =>
        submissionTypes.has(e.type) &&
        (!e.edition_year || e.edition_year === item.year),
    )
    .sort((a, b) => a.date.localeCompare(b.date))
    .at(-1);
  const event = next || last;
  const advice = (item.events || [])
    .filter((e) => advisoryTypes.has(e.type) && passed(e, now) === false)
    .sort((a, b) => a.date.localeCompare(b.date))[0];
  const remaining =
    next?.precision === "minute" && next.utc
      ? Math.max(0, Math.ceil((Date.parse(next.utc) - now) / 86400000))
      : next?.days_remaining;
  return (
    <div
      className={`conference-card-deadline ${next && ["abstract", "full", "submission"].includes(next.type) && typeof remaining === "number" && remaining >= 0 && remaining <= 30 ? (remaining <= 7 ? "due-week" : "due-month") : ""}`}
    >
      <span>
        {item.kind === "journal"
          ? tr("投稿安排", "Submissions")
          : next
            ? tr("下一投稿节点", "Next submission action")
            : event && passed(event, now) === true
              ? tr("投稿已截止", "Submissions closed")
              : tr("日期待公布", "Dates pending")}
      </span>
      <strong>
        {event
          ? originalEventTime(event, locale)
          : item.kind === "journal"
            ? tr("查看期刊通知", "See journal notices")
            : tr("待公布／待核验", "Pending / not checked")}
      </strong>
      {event && localEventTime(event, locale, timezone) && (
        <small className="deadline-local-time">
          {localEventTime(event, locale, timezone)}
        </small>
      )}
      {event && (
        <small>{locale === "zh" ? event.label_zh : event.label_en}</small>
      )}
      {event && event.precision !== "minute" && (
        <small
          className="date-only-note"
          title={tr(
            "剩余天数按来源时区的日历日期计算，不表示精确剩余时长。",
            "Remaining days use calendar dates in the source timezone, not an exact duration.",
          )}
        >
          {dateOnlyNote(event, locale)}
        </small>
      )}
      {advice && (
        <small className="deadline-advice">
          {tr(
            `建议 ${advice.date} 前注册 OpenReview 账户`,
            `Suggested OpenReview account creation by ${advice.date}`,
          )}
        </small>
      )}
      {typeof remaining === "number" &&
        Number.isFinite(remaining) &&
        remaining >= 0 && (
          <small
            className="deadline-remaining"
            title={tr(
              "日期型按来源时区的日历天数计算；精确节点按剩余时长折算天数。",
              "Date-only nodes count source-zone calendar days; precise instants use remaining duration.",
            )}
          >
            {remaining === 0
              ? tr("来源当地今天", "Today in the source timezone")
              : tr(
                  `距节点 ${remaining} 天`,
                  `${remaining} days until this date`,
                )}
          </small>
        )}
      <EligibilityBadge item={item} />
    </div>
  );
}

type Props = {
  items: Conference[];
  now: number;
  mode: "cards" | "table";
  followed: string[];
  onFollow: (id: string) => void;
  onOpen: (item: Conference) => void;
};
export function VenueResults({
  items,
  now,
  mode,
  followed,
  onFollow,
  onOpen,
}: Props) {
  const { locale, tr } = usePreferences();
  const displayItems = items.map((item) => displayEdition(item, now));
  return (
    <div className={`venue-results is-${mode}`}>
      <div className="conference-grid">
        {displayItems.map((item) => (
          <article className="conference-card" key={item.id}>
            <FollowButton
              item={item}
              active={followed.includes(item.id)}
              onToggle={onFollow}
            />
            <button
              className="conference-card-open"
              onClick={() => onOpen(item)}
              aria-label={`${tr("查看会期详情", "View venue details")}: ${name(item)} ${item.year || ""}`}
            >
              <div className="conference-card-top">
                <span className="ccf-badge">
                  {item.ccf_rank
                    ? `CCF ${item.ccf_rank}`
                    : tr("未收录 CCF", "Outside CCF")}
                </span>
                <span className="conference-year">
                  {item.year ||
                    (item.kind === "journal"
                      ? tr("期刊", "Journal")
                      : tr("届次待公布", "Edition TBA"))}
                </span>
              </div>
              <div className="venue-card-title">
                <h2>{name(item)}</h2>
                <span className="conference-source-label">
                  {item.source_kind === "official"
                    ? tr("官网", "Official")
                    : item.source_kind === "community"
                      ? tr("社区", "Community")
                      : sourceLabel(item, locale)}
                </span>
                <DateChangeBadge item={item} />
              </div>
              <p className="venue-full-name">{item.full_name}</p>
              <p className="conference-field">{fieldName(item, locale)}</p>
              {(item.location || item.start_date) && (
                <p className="venue-meeting-line">
                  <MapPin size={14} aria-hidden="true" />
                  <span>
                    {[
                      item.location,
                      item.start_date
                        ? `${item.start_date}${item.end_date && item.end_date !== item.start_date ? ` – ${item.end_date}` : ""}`
                        : "",
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                  </span>
                </p>
              )}
              <DateBlock item={item} now={now} />
              <MiniTimeline item={item} now={now} />
              <span className="conference-card-link">
                <ArrowUpRight size={15} aria-hidden="true" />
              </span>
            </button>
          </article>
        ))}
      </div>
      {mode === "table" && (
        <div
          className="venue-table-wrap"
          role="region"
          aria-label={tr("会议对照表", "Venue comparison table")}
          tabIndex={0}
        >
          <table className="venue-table">
            <thead>
              <tr>
                {[
                  tr("会议", "Venue"),
                  tr("分级与领域", "Rank / field"),
                  tr("投稿节点", "Submission"),
                  tr("会期与地点", "Dates / location"),
                  tr("阶段", "Milestones"),
                  tr("操作", "Actions"),
                ].map((title) => (
                  <th scope="col" key={title}>
                    {title}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {displayItems.map((item) => (
                <tr key={item.id}>
                  <td>
                    <button
                      className="venue-table-name"
                      onClick={() => onOpen(item)}
                    >
                      {name(item)} {item.year || ""}
                    </button>
                    <small>{sourceLabel(item, locale)}</small>
                    <DateChangeBadge item={item} />
                  </td>
                  <td>
                    <span className="ccf-badge">
                      {item.ccf_rank
                        ? `CCF ${item.ccf_rank}`
                        : tr("未收录CCF", "Outside CCF")}
                    </span>
                    <small>{fieldName(item, locale)}</small>
                  </td>
                  <td>
                    <DateBlock item={item} now={now} />
                  </td>
                  <td>
                    {item.start_date ? (
                      <>
                        <span className="venue-date-point">
                          {formatDate(item.start_date, locale)}
                        </span>
                        {item.end_date !== item.start_date && item.end_date ? (
                          <>
                            {" "}
                            –{" "}
                            <span className="venue-date-point">
                              {formatDate(item.end_date, locale)}
                            </span>
                          </>
                        ) : null}
                      </>
                    ) : (
                      tr("待公布", "TBA")
                    )}
                    {item.location && <small>{item.location}</small>}
                  </td>
                  <td>
                    <MiniTimeline item={item} now={now} />
                  </td>
                  <td>
                    <FollowButton
                      item={item}
                      active={followed.includes(item.id)}
                      onToggle={onFollow}
                    />
                    {item.kind === "conference" && (
                      <CalendarDownload
                        compact
                        url={conferenceCalendarUrl(item.id, locale)}
                        label={`${tr("导出日历", "Export calendar")}: ${name(item)}`}
                        disabled={!canExportCalendar(item)}
                      />
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
