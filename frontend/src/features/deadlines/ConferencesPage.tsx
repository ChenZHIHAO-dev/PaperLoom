import { useEffect, useState } from "react";
import { CalendarDays, ExternalLink, Clock3, MapPin } from "lucide-react";
import type { Conference, DeadlineEvent } from "../../shared/types";
import { usePreferences } from "../settings/preferences";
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
export function ConferencesPage() {
  const { locale, tr } = usePreferences();
  const [items, setItems] = useState<Conference[]>([]);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);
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
      <header className="page-heading">
        <div>
          <h1>{tr("会议与截稿", "Conferences and deadlines")}</h1>
          <p>
            {tr(
              "会议官网、投稿轮次与已核验截止时间。",
              "Official venues, submission rounds, and verified deadlines.",
            )}
          </p>
        </div>
        <CalendarDays size={25} className="heading-icon" />
      </header>
      <div className="conference-notice">
        <Clock3 size={19} />
        <div>
          <strong>
            {tr(
              "日期按会议原时区显示",
              "Dates are shown in the venue’s original timezone",
            )}
          </strong>
          <p>
            {tr(
              "摘要、全文与不同投稿轮次分别记录。未核验日期显示具体状态。",
              "Abstracts, full papers, and submission rounds are recorded separately. Unverified dates keep their source status.",
            )}
          </p>
        </div>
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
          {items.map((item) => {
            const events = item.events || [];
            return (
              <article className="conference-card" key={item.id}>
                <div className="conference-monogram">
                  <span>
                    {
                      (
                        item.name ||
                        item.short_name ||
                        item.title ||
                        item.id
                      ).split(" ")[0]
                    }
                  </span>
                  <small>{item.year || ""}</small>
                </div>
                <div className="conference-content">
                  <span className="card-meta">
                    {locale === "zh" ? item.field_zh : item.field_en}
                    {item.track ? ` / ${item.track}` : ""}
                  </span>
                  <h2>{item.name || item.title || item.short_name}</h2>
                  {item.location && (
                    <p className="conference-location">
                      <MapPin size={14} />
                      {item.location}
                    </p>
                  )}
                  {item.start_date && (
                    <p className="conference-dates">
                      {formatDate(item.start_date, locale)}
                      {item.end_date && item.end_date !== item.start_date
                        ? ` – ${formatDate(item.end_date, locale)}`
                        : ""}
                    </p>
                  )}
                  {item.main_start_date &&
                    (item.main_start_date !== item.start_date ||
                      item.main_end_date !== item.end_date) && (
                      <p className="conference-dates">
                        {tr("主会：", "Main conference: ")}
                        {formatDate(item.main_start_date, locale)}
                        {item.main_end_date
                          ? ` – ${formatDate(item.main_end_date, locale)}`
                          : ""}
                      </p>
                    )}
                  {(item.date_note_zh || item.date_note_en) && (
                    <p className="conference-eligibility">
                      {locale === "zh" ? item.date_note_zh : item.date_note_en}
                    </p>
                  )}
                  <div className="deadline-events">
                    {events.length ? (
                      [
                        ...new Set(events.map((event) => event.track || "")),
                      ].map((track) => {
                        const group = events.filter(
                          (event) => (event.track || "") === track,
                        );
                        const next = group.find(
                          (event) =>
                            event.type !== "notification" &&
                            hasPassed(event) === false,
                        );
                        return (
                          <section
                            className="deadline-track"
                            key={track || "main"}
                          >
                            {track && <h3>{trackLabel(track, locale)}</h3>}
                            {group.map((event, index) => {
                              const passed = hasPassed(event);
                              const time =
                                event.precision === "minute"
                                  ? event.time ||
                                    event.date.match(/[T ](\d{2}:\d{2})/)?.[1]
                                  : null;
                              return (
                                <div
                                  className={`deadline-event ${passed ? "past" : ""}`}
                                  key={`${event.type}-${index}`}
                                >
                                  <div className="deadline-event-label">
                                    <span>
                                      {locale === "zh"
                                        ? event.label_zh
                                        : event.label_en}
                                    </span>
                                    <span>
                                      {event.type === "notification"
                                        ? passed
                                          ? tr("已通知", "Notified")
                                          : tr("通知日期", "Notification")
                                        : passed
                                          ? tr("已截止", "Closed")
                                          : event === next
                                            ? tr("下一截止", "Next deadline")
                                            : event.precision === "date"
                                              ? tr(
                                                  "已公布日期",
                                                  "Date announced",
                                                )
                                              : tr("待截止", "Upcoming")}
                                    </span>
                                  </div>
                                  <a
                                    href={event.source_url || item.website}
                                    target="_blank"
                                    rel="noreferrer"
                                  >
                                    {formatDate(event.date, locale)}
                                    {time ? ` ${time}` : ""}
                                    <ExternalLink size={12} />
                                  </a>
                                  <small>
                                    {event.timezone ||
                                      tr(
                                        "时区未公布",
                                        "Timezone not specified",
                                      )}
                                    {event.precision === "date"
                                      ? tr(" · 仅公布日期", " · Date only")
                                      : ""}
                                  </small>
                                </div>
                              );
                            })}
                          </section>
                        );
                      })
                    ) : (
                      <div className="deadline-state">
                        <Clock3 size={15} />
                        <span>
                          {(locale === "zh"
                            ? item.reason_zh
                            : item.reason_en) ||
                            item.unknown_reason ||
                            tr(
                              "本届日期尚未核验，请以会议官网为准。",
                              "Dates for this edition have not been verified. Check the official website.",
                            )}
                        </span>
                      </div>
                    )}
                  </div>
                  {(item.eligibility_note_zh || item.eligibility_note_en) && (
                    <p className="conference-eligibility">
                      {locale === "zh"
                        ? item.eligibility_note_zh
                        : item.eligibility_note_en}
                    </p>
                  )}
                  <a
                    className="text-link"
                    href={item.website || item.url}
                    target="_blank"
                    rel="noreferrer"
                  >
                    {tr("会议官网", "Official website")}{" "}
                    <ExternalLink size={14} />
                  </a>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </>
  );
}
