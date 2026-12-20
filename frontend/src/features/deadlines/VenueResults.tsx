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
} from "./conferenceUtils";
import { CalendarDownload } from "./CalendarDownload";
import { conferenceCalendarUrl } from "./api";
import { usePlanningTimezone } from "./PlanningTimezone";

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
  const edition = nextEvent(item, now)?.edition_year || item.year;
  const next = nextEvent(item, now);
  const events = (item.events || []).filter(
    (e) => !e.edition_year || e.edition_year === edition,
  );
  const summary = item.edition_summaries?.find((e) => e.year === edition);
  const start =
    summary?.start_date ||
    (edition === item.year ? item.start_date : undefined);
  return (
    <ol
      className="venue-mini-timeline"
      aria-label={tr("论文与会期阶段", "Paper and conference milestones")}
    >
      {stages.map(([id, types, zh, en]) => {
        const candidates = events
          .filter((e) => (types as readonly string[]).includes(e.type))
          .sort((a, b) => a.date.localeCompare(b.date));
        const event: DeadlineEvent | undefined =
          (next && candidates.includes(next) ? next : undefined) ||
          (id === "rebuttal"
            ? candidates.find((e) => e.type === "rebuttal")
            : undefined) ||
          candidates.find((e) => passed(e, now) === false) ||
          candidates.at(-1) ||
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
                ? event.date.slice(5).replace("-", "/")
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
          ? formatDate(event.date, locale)
          : item.kind === "journal"
            ? tr("查看期刊通知", "See journal notices")
            : tr("待公布／待核验", "Pending / not checked")}
      </strong>
      {event && (
        <small>
          {locale === "zh" ? event.label_zh : event.label_en}
          {event.time && event.precision === "minute"
            ? ` · ${event.time} ${event.timezone || ""}`
            : event.timezone
              ? ` · ${event.timezone}`
              : ""}
        </small>
      )}
      {typeof remaining === "number" &&
        Number.isFinite(remaining) &&
        remaining >= 0 && (
          <small className="deadline-remaining">
            {remaining === 0
              ? tr("来源当地今天", "Today in the source timezone")
              : tr(
                  `距节点 ${remaining} 天`,
                  `${remaining} days until this date`,
                )}
          </small>
        )}
      {event && localEventTime(event, locale, timezone) && (
        <small>
          {tr("显示时区：", "Selected zone: ")}
          {localEventTime(event, locale, timezone)}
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
              <h2>{name(item)}</h2>
              <p className="venue-full-name">{item.full_name}</p>
              <p className="conference-field">{fieldName(item, locale)}</p>
              <span className="conference-source-label">
                {sourceLabel(item, locale)}
              </span>
              {item.location && (
                <p className="conference-location">
                  <MapPin size={14} aria-hidden="true" />
                  {item.location}
                </p>
              )}
              {item.start_date && (
                <p className="conference-meeting-date">
                  {tr("会期：", "Meeting: ")}
                  <span className="venue-date-point">
                    {formatDate(item.start_date, locale)}
                  </span>
                  {item.end_date && item.end_date !== item.start_date ? (
                    <>
                      {" "}
                      –{" "}
                      <span className="venue-date-point">
                        {formatDate(item.end_date, locale)}
                      </span>
                    </>
                  ) : null}
                </p>
              )}
              <DateBlock item={item} now={now} />
              <MiniTimeline item={item} now={now} />
              <span className="conference-card-link">
                {tr("重要节点与论文", "Dates and papers")}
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
