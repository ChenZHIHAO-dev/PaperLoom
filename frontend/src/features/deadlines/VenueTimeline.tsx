import type { Conference } from "../../shared/types";
import { usePreferences } from "../settings/preferences";
import {
  displayEdition,
  formatDate,
  name,
  trackName,
  sourceZone,
} from "./conferenceUtils";
import { dayValue, stages, timelineMarks } from "./timelineData";
import { DateChangeBadge } from "./DateChanges";
import "./timeline.css";

function GridLines({ months }: { months: { left: number }[] }) {
  return (
    <div className="venue-timeline-grid" aria-hidden="true">
      {months.map((month, index) => (
        <i key={index} style={{ left: `${month.left * 100}%` }} />
      ))}
    </div>
  );
}

export function VenueTimeline({
  items,
  now,
  onOpen,
}: {
  items: Conference[];
  now: number;
  onOpen: (item: Conference) => void;
}) {
  const { locale, tr } = usePreferences();
  const current = new Date(now);
  const start = Date.UTC(current.getUTCFullYear(), current.getUTCMonth(), 1);
  const end = Date.UTC(current.getUTCFullYear(), current.getUTCMonth() + 12, 1);
  const today = Date.UTC(
    current.getUTCFullYear(),
    current.getUTCMonth(),
    current.getUTCDate(),
  );
  const todayLeft = ((today - start) / (end - start)) * 100;
  const months = Array.from({ length: 12 }, (_, index) => {
    const date = new Date(
      Date.UTC(current.getUTCFullYear(), current.getUTCMonth() + index, 1),
    );
    return {
      left: (date.valueOf() - start) / (end - start),
      label: date.toLocaleDateString(locale === "zh" ? "zh-CN" : "en-GB", {
        year: "numeric",
        month: "short",
        timeZone: "UTC",
      }),
    };
  });
  return (
    <section
      className="venue-timeline"
      aria-label={tr("当前页会议时间轴", "Timeline of venues on this page")}
    >
      <div className="venue-timeline-caption">
        <strong>{tr("当前页会议", "Venues on this page")}</strong>
        <span>
          {tr(
            "未来12个月 · 按来源日期排列，非统一时区时刻",
            "Next 12 months · reported calendar dates, not normalized instants",
          )}
        </span>
      </div>
      <ul
        className="venue-timeline-legend"
        aria-label={tr("阶段图例", "Milestone legend")}
      >
        {stages.map(([key, zh, en]) => (
          <li key={key}>
            <i className={`timeline-symbol is-${key}`} aria-hidden="true" />
            {locale === "zh" ? zh : en}
          </li>
        ))}
      </ul>
      <div
        className="venue-timeline-scroll"
        role="region"
        tabIndex={0}
        aria-label={tr(
          "可横向滚动的月份与会议",
          "Scrollable months and venues",
        )}
      >
        <div className="venue-timeline-canvas">
          <div className="venue-timeline-row venue-timeline-axis">
            <div className="venue-timeline-label">
              {tr("会议／届次", "Venue / edition")}
            </div>
            <div className="venue-timeline-plot">
              {months.map((month, index) => (
                <span
                  key={index}
                  className="venue-timeline-month"
                  style={{ left: `${month.left * 100}%` }}
                >
                  {month.label}
                </span>
              ))}
              <span
                className="venue-timeline-today-label"
                style={{ left: `${todayLeft}%` }}
              >
                {tr("今天 (UTC)", "Today (UTC)")}
              </span>
            </div>
          </div>
          {items.map((original) => {
            const item = displayEdition(original, now),
              marks = timelineMarks(original, start, end);
            const height = Math.max(
              64,
              (Math.max(0, ...marks.map((mark) => mark.lane)) + 1) * 48 + 16,
            );
            return (
              <div key={item.id} className="venue-timeline-row">
                <div className="venue-timeline-label">
                  <button onClick={() => onOpen(original)}>
                    {name(item)} {item.year || ""}
                  </button>
                  <span>
                    {item.ccf_rank
                      ? `CCF ${item.ccf_rank}`
                      : tr("未收录 CCF", "Outside CCF")}
                    <DateChangeBadge item={item} />
                  </span>
                </div>
                <div
                  className="venue-timeline-plot"
                  style={{ minHeight: height }}
                >
                  <GridLines months={months} />
                  <span
                    className="venue-timeline-today"
                    style={{ left: `${todayLeft}%` }}
                    aria-hidden="true"
                  />
                  {!marks.length && (
                    <p className="venue-timeline-unavailable">
                      {(item.events || []).some(
                        (event) => dayValue(event.date) !== undefined,
                      ) || item.start_date
                        ? tr(
                            "已知节点不在此时间窗内",
                            "Known dates fall outside this window",
                          )
                        : tr("日期待公布", "Dates pending")}
                    </p>
                  )}
                  {marks.map((mark, index) => {
                    const label = stages.find(([key]) => key === mark.kind)!;
                    const event = mark.event;
                    const details = [
                      name(item),
                      mark.year,
                      event?.track
                        ? trackName(
                            event.track.replace(/^\d{4} · /, ""),
                            locale,
                          )
                        : tr("会期", "Meeting"),
                      event
                        ? locale === "zh"
                          ? event.label_zh
                          : event.label_en
                        : label[locale === "zh" ? 1 : 2],
                      formatDate(mark.date, locale),
                      mark.end ? `– ${formatDate(mark.end, locale)}` : "",
                      event?.time || "",
                      event?.timezone ? sourceZone(event.timezone, locale) : "",
                      event?.precision === "date"
                        ? tr("仅公布日期", "Date only")
                        : "",
                    ]
                      .filter(Boolean)
                      .join(" · ");
                    return (
                      <span key={index}>
                        {!!mark.width && (
                          <i
                            className="venue-timeline-range"
                            aria-hidden="true"
                            style={{
                              left: `${mark.left * 100}%`,
                              width: `${mark.width * 100}%`,
                              top: 24 + mark.lane * 48,
                            }}
                          />
                        )}
                        <button
                          className={`venue-timeline-mark ${mark.width ? "is-range" : ""}`}
                          style={{
                            left: `${(mark.left + mark.width / 2) * 100}%`,
                            width: mark.width
                              ? `${mark.width * 100}%`
                              : undefined,
                            top: 8 + mark.lane * 48,
                          }}
                          title={details}
                          aria-label={details}
                          onClick={() => onOpen(original)}
                        >
                          {!mark.width && (
                            <i
                              className={`timeline-symbol is-${mark.kind}`}
                              aria-hidden="true"
                            />
                          )}
                        </button>
                      </span>
                    );
                  })}
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </section>
  );
}
