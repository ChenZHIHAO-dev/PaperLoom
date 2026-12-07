import { useCallback, useEffect, useState } from "react";
import {
  CalendarDays,
  ExternalLink,
  Clock3,
  MapPin,
  ArrowUpRight,
} from "lucide-react";
import type { Conference, DeadlineEvent } from "../../shared/types";
import { usePreferences } from "../settings/preferences";
import { useFeatureNotice } from "../../shared/FeatureNotice";
import { Dialog } from "../../shared/Dialog";
import { loadConferences } from "./api";
import { Empty, Failure, Loading } from "../../shared/State";
function hasPassed(event: DeadlineEvent): boolean | undefined {
  if (event.utc) {
    const time = new Date(event.utc).valueOf();
    if (!Number.isNaN(time)) return Date.now() > time;
  }
  if (event.status === "expired") return true;
  if (event.status === "upcoming") return false;
  if (!event.date) return undefined;
  if (/(?:Z|[+-]\d{2}:?\d{2})$/.test(event.date)) {
    const time = new Date(event.date).valueOf();
    return Number.isNaN(time) ? undefined : Date.now() > time;
  }
  if (!event.timezone) return undefined;
  let zone = event.timezone === "AoE" ? "Etc/GMT+12" : event.timezone;
  let now = new Date();
  const fixed = zone.match(/UTC([+-])(\d{2}):(\d{2})/);
  if (fixed) {
    const offset =
      (Number(fixed[2]) * 60 + Number(fixed[3])) * (fixed[1] === "+" ? 1 : -1);
    now = new Date(Date.now() + offset * 60000);
    zone = "UTC";
  }
  try {
    const parts = new Intl.DateTimeFormat("en-GB", {
      timeZone: zone,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    }).formatToParts(now);
    const get = (key: string) => parts.find((p) => p.type === key)?.value || "";
    const today = `${get("year")}-${get("month")}-${get("day")}`;
    if (event.precision === "date") return today > event.date.slice(0, 10);
    const deadline = event.time
      ? `${event.date.slice(0, 10)}T${event.time}`
      : event.date.replace(" ", "T").slice(0, 16);
    return `${today}T${get("hour")}:${get("minute")}` > deadline;
  } catch {
    return undefined;
  }
}
function trackLabel(track: string, locale: string) {
  const labels: Record<string, [string, string]> = {
    main: ["主会", "Main track"],
    regular_and_industry: ["常规与行业论文", "Regular and industry"],
    regular: ["常规论文", "Regular papers"],
    industry: ["行业论文", "Industry papers"],
    research: ["研究论文", "Research papers"],
    research_and_operational_systems: [
      "研究与系统论文",
      "Research and operational systems",
    ],
  };
  return labels[track]?.[locale === "zh" ? 0 : 1] || track.replaceAll("_", " ");
}
function formatDate(raw: string, locale: string) {
  const date = raw.match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (!date) return raw;
  return new Date(`${date[0]}T12:00:00Z`).toLocaleDateString(
    locale === "zh" ? "zh-CN" : "en-GB",
    { year: "numeric", month: "short", day: "numeric", timeZone: "UTC" },
  );
}
function conferenceName(item: Conference) {
  return item.name || item.title || item.short_name || item.id;
}

function ConferenceDetails({ item }: { item: Conference }) {
  const { locale, tr } = usePreferences();
  const events = item.events || [];
  const groups = [...new Set(events.map((event) => event.track || ""))];
  return (
    <div className="conference-detail-body">
      <div className="conference-detail-identity">
        <span className="conference-field">
          {locale === "zh" ? item.field_zh : item.field_en}
        </span>
        <h2>
          {conferenceName(item)} {item.year}
        </h2>
        {item.track && <p>{trackLabel(item.track, locale)}</p>}
      </div>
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
          {locale === "zh" ? item.date_note_zh : item.date_note_en}
        </p>
      )}
      <section
        className="conference-deadlines"
        aria-labelledby="conference-deadlines-title"
      >
        <h3 id="conference-deadlines-title">
          {tr("投稿与通知", "Submission and notification")}
        </h3>
        <p className="conference-timezone-hint">
          {tr(
            "日期保留会议原时区；摘要与全文截止分别列出。",
            "Dates retain the original timezone. Abstract and full-paper deadlines are listed separately.",
          )}
        </p>
        {events.length ? (
          groups.map((track) => {
            const group = events.filter(
              (event) => (event.track || "") === track,
            );
            const next = group.find(
              (event) =>
                event.type !== "notification" && hasPassed(event) === false,
            );
            return (
              <section className="deadline-track" key={track || "main"}>
                {track && <h4>{trackLabel(track, locale)}</h4>}
                {group.map((event, index) => {
                  const passed = hasPassed(event);
                  const time =
                    event.precision === "minute"
                      ? event.time || event.date.match(/[T ](\d{2}:\d{2})/)?.[1]
                      : null;
                  const status =
                    event.type === "notification"
                      ? passed
                        ? tr("已通知", "Notified")
                        : tr("通知日期", "Notification")
                      : passed
                        ? tr("已截止", "Closed")
                        : event === next
                          ? tr("下一截止", "Next deadline")
                          : event.precision === "date"
                            ? tr("已公布日期", "Date announced")
                            : tr("待截止", "Upcoming");
                  return (
                    <div
                      className={`deadline-event ${passed ? "past" : ""}`}
                      key={`${event.type}-${index}`}
                    >
                      <div className="deadline-event-label">
                        <span>
                          {locale === "zh" ? event.label_zh : event.label_en}
                        </span>
                        <span className={event === next ? "deadline-next" : ""}>
                          {status}
                        </span>
                      </div>
                      <a
                        href={event.source_url || item.website}
                        target="_blank"
                        rel="noreferrer"
                      >
                        {formatDate(event.date, locale)}
                        {time ? ` ${time}` : ""}
                        <ExternalLink size={14} aria-hidden="true" />
                      </a>
                      <small>
                        {event.timezone ||
                          tr("时区未公布", "Timezone not specified")}
                        {event.precision === "date"
                          ? tr(" · 仅公布日期", " · Date only")
                          : ""}
                      </small>
                      {event.verified_at && (
                        <small>
                          {tr("核验日期：", "Checked: ")}
                          {formatDate(event.verified_at, locale)}
                        </small>
                      )}
                    </div>
                  );
                })}
              </section>
            );
          })
        ) : (
          <p className="deadline-state">
            <Clock3 size={17} aria-hidden="true" />
            <span>
              {(locale === "zh" ? item.reason_zh : item.reason_en) ||
                item.unknown_reason ||
                tr(
                  "本届日期尚未核验，请以会议官网为准。",
                  "Dates for this edition have not been verified. Check the official website.",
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
      <a
        className="button conference-official"
        href={item.website || item.url}
        target="_blank"
        rel="noreferrer"
      >
        {tr("会议官网", "Official website")}
        <ExternalLink size={16} aria-hidden="true" />
      </a>
    </div>
  );
}

export function ConferencesPage() {
  const { locale, tr } = usePreferences();
  const notifyPending = useFeatureNotice();
  const [field, setField] = useState("all");
  const [items, setItems] = useState<Conference[]>([]);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [selected, setSelected] = useState<Conference | null>(null);
  const closeDetails = useCallback(() => setSelected(null), []);
  useEffect(() => {
    let live = true;
    setBusy(true);
    setError(false);
    loadConferences()
      .then((d) => {
        if (live) setItems(d.items);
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
  }, [attempt]);
  return (
    <>
      <header className="page-heading conference-heading">
        <div>
          <h1>{tr("会议与截稿", "Conferences and deadlines")}</h1>
        </div>
        <span className="conference-heading-hint">
          <Clock3 size={16} aria-hidden="true" />
          {tr("会议原时区", "Original timezones")}
        </span>
      </header>
      <div className="conference-directory-controls">
        <div
          className="conference-directory-tabs"
          aria-label={tr("会议与期刊", "Conferences and journals")}
        >
          <button className="selected" aria-pressed="true">
            {tr("会议", "Conferences")}
          </button>
          <button onClick={() => notifyPending()}>
            {tr("期刊", "Journals")}
          </button>
        </div>
        <label>
          {tr("研究领域", "Research field")}
          <select
            value={field}
            onChange={(event) => setField(event.target.value)}
          >
            <option value="all">{tr("全部领域", "All fields")}</option>
            {[
              ...new Set(
                items
                  .map((item) => item.field_en || item.field_zh)
                  .filter(Boolean),
              ),
            ].map((value) => (
              <option key={value} value={value}>
                {locale === "zh"
                  ? items.find(
                      (item) => (item.field_en || item.field_zh) === value,
                    )?.field_zh || value
                  : value}
              </option>
            ))}
          </select>
        </label>
        <button
          className="conference-directory-pending"
          onClick={() => notifyPending()}
        >
          {tr("CCF 分级", "CCF ranking")}
        </button>
      </div>
      {busy ? (
        <Loading label={tr("正在读取会议…", "Loading venues…")} />
      ) : error ? (
        <Failure
          label={tr("会议列表暂不可用。", "Venues could not be loaded.")}
          retry={() => setAttempt(attempt + 1)}
        />
      ) : !items.length ? (
        <Empty
          title={tr("暂无会议信息", "No venue information")}
          body={tr(
            "稍后重试，或先浏览相关论文。",
            "Try again later or browse related papers.",
          )}
        />
      ) : (
        <div className="conference-grid">
          {items
            .filter(
              (item) =>
                field === "all" || (item.field_en || item.field_zh) === field,
            )
            .map((item) => {
              const events = item.events || [];
              const next = events.find(
                (event) =>
                  event.type !== "notification" && hasPassed(event) === false,
              );
              const event =
                next ||
                events.find((entry) => entry.type === "full") ||
                events[0];
              return (
                <article className="conference-card" key={item.id}>
                  <button
                    className="conference-card-open"
                    onClick={() => setSelected(item)}
                    aria-label={`${tr("查看会期详情", "View conference details")}: ${conferenceName(item)} ${item.year || ""}`}
                  >
                    <div className="conference-card-top">
                      <span className="conference-field">
                        {locale === "zh" ? item.field_zh : item.field_en}
                      </span>
                      <span className="conference-year">{item.year}</span>
                    </div>
                    <h2>{conferenceName(item)}</h2>
                    {item.location && (
                      <p className="conference-location">
                        <MapPin size={15} aria-hidden="true" />
                        {item.location}
                      </p>
                    )}
                    <p className="conference-dates">
                      {item.start_date ? (
                        <>
                          {formatDate(item.start_date, locale)}
                          {item.end_date && item.end_date !== item.start_date
                            ? ` – ${formatDate(item.end_date, locale)}`
                            : ""}
                        </>
                      ) : (
                        tr("会议日期待公布", "Conference dates to be announced")
                      )}
                    </p>
                    <div className="conference-card-deadline">
                      <span>
                        {event
                          ? next
                            ? tr("下一截止", "Next deadline")
                            : tr("投稿信息", "Submission")
                          : tr("日期状态", "Date status")}
                      </span>
                      <strong>
                        {event
                          ? formatDate(event.date, locale)
                          : tr("待核验", "Not verified")}
                      </strong>
                      <small>
                        {event
                          ? `${locale === "zh" ? event.label_zh : event.label_en} · ${event.timezone || tr("时区未公布", "Timezone unspecified")}`
                          : tr(
                              "查看会议详情与官方来源",
                              "View details and official sources",
                            )}
                      </small>
                    </div>
                    <span className="conference-view-details">
                      {tr("会期详情", "View details")}
                      <ArrowUpRight size={17} aria-hidden="true" />
                    </span>
                  </button>
                  <a
                    className="conference-card-source"
                    href={item.website || item.url}
                    target="_blank"
                    rel="noreferrer"
                  >
                    {tr("官网", "Website")}
                    <ExternalLink size={14} aria-hidden="true" />
                  </a>
                </article>
              );
            })}
        </div>
      )}
      {selected && (
        <Dialog
          label={`${conferenceName(selected)} ${tr("会期详情", "conference details")}`}
          onClose={closeDetails}
          className="conference-dialog"
        >
          <header className="conference-dialog-header">
            <CalendarDays size={19} aria-hidden="true" />
            <span>
              {conferenceName(selected)} ·{" "}
              {tr("会期详情", "Conference details")}
            </span>
          </header>
          <ConferenceDetails item={selected} />
        </Dialog>
      )}
    </>
  );
}
