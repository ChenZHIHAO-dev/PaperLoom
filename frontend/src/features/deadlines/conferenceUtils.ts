import type { Conference, DeadlineEvent } from "../../shared/types";
import type { TimezoneChoice } from "./planningLocation";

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
  "rebuttal",
  "meta_review_end",
]);
export const submissionTypes = new Set(["abstract", "full", "submission"]);
export const advisoryTypes = new Set([
  "account",
  "account_creation",
  "account_registration",
  "openreview_account",
  "registration",
]);
/** Display names never rewrite the reported source value. */
export function sourceZone(raw: string | null | undefined, locale = "zh") {
  if (!raw) return locale === "zh" ? "时区未公布" : "Timezone not published";
  return /AoE|^UTC-12(?::00)?$|^Etc\/GMT\+12$/i.test(raw.trim())
    ? "AoE (UTC-12)"
    : raw;
}
export function originalEventTime(event: DeadlineEvent, locale: string) {
  return event.precision === "minute" && event.time
    ? `${event.date} ${event.time.slice(0, 5)} ${sourceZone(event.timezone, locale)}`
    : event.date;
}
export function dateOnlyNote(event: DeadlineEvent, locale: string) {
  return locale === "zh"
    ? `仅公布日期 · ${sourceZone(event.timezone, locale)} · 未公布具体钟点`
    : `Date only · ${sourceZone(event.timezone, locale)} · Exact time not published`;
}
/** One exact edition/track is used for a compact timeline, never an inter-round composite. */
export function timelineScope(item: Conference, now: number) {
  const next = nextEvent(item, now);
  const anchor =
    next ||
    (item.events || [])
      .filter((e) => submissionTypes.has(e.type))
      .sort((a, b) => a.date.localeCompare(b.date))
      .at(-1);
  const year = anchor?.edition_year || item.year;
  const track = anchor?.track || "main";
  const events = anchor
    ? (item.events || []).filter(
        (e) =>
          (e.edition_year || item.year) === year &&
          (e.track || "main") === track,
      )
    : [];
  return { anchor, next, year, track, events };
}
/** Inconsistent source stages stay unknown in the compact view; details retain every report. */
export function timelineStageEvent(
  events: DeadlineEvent[],
  types: readonly string[],
  now: number,
  next?: DeadlineEvent,
) {
  const fullDate = events
    .filter((e) => ["full", "submission"].includes(e.type))
    .map((e) => e.date)
    .sort()
    .at(-1);
  const afterFull = types.some((t) =>
    [
      "rebuttal",
      "notification",
      "final_decision",
      "discussion_start",
      "rebuttal_start",
    ].includes(t),
  );
  const candidates = events
    .filter(
      (e) =>
        types.includes(e.type) &&
        (!afterFull || !fullDate || e.date >= fullDate),
    )
    .sort((a, b) => a.date.localeCompare(b.date));
  return (
    (next && candidates.includes(next) ? next : undefined) ||
    candidates.find((e) => e.type === "rebuttal") ||
    candidates.find((e) => passed(e, now) === false) ||
    candidates.at(-1)
  );
}
export function name(item: Conference) {
  return item.name || item.short_name || item.title || item.id;
}
export function fieldName(item: Conference, locale: string) {
  return locale === "zh"
    ? item.ccf_field_zh || item.field_zh
    : item.ccf_field_en || item.field_en;
}
export function formatDate(raw: string | undefined | null, locale: string) {
  if (!raw) return "";
  const date = raw.match(/^\d{4}-\d{2}-\d{2}/)?.[0];
  if (!date) return raw;
  return new Date(`${date}T12:00:00Z`).toLocaleDateString(
    locale === "zh" ? "zh-CN" : "en-GB",
    { year: "numeric", month: "short", day: "numeric", timeZone: "UTC" },
  );
}
export function formatMoment(raw: string | undefined | null, locale: string) {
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
export function localEventTime(
  event: DeadlineEvent,
  locale: string,
  choice: TimezoneChoice = "local",
) {
  if (event.precision !== "minute" || !event.utc) return "";
  const value = new Date(event.utc);
  if (!Number.isFinite(value.valueOf())) return "";
  const zone =
    choice === "local"
      ? Intl.DateTimeFormat().resolvedOptions().timeZone
      : choice;
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone: zone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(value);
  const get = (key: string) => parts.find((p) => p.type === key)?.value || "";
  const label =
    zone === "Asia/Shanghai"
      ? locale === "zh"
        ? "北京时间"
        : "Beijing time"
      : zone === "America/Los_Angeles"
        ? locale === "zh"
          ? "太平洋时间"
          : "Pacific time"
        : zone === "Etc/GMT+12"
          ? "AoE (UTC-12)"
          : zone === "UTC"
            ? "UTC"
            : `${locale === "zh" ? "本地时间" : "Local time"} (${zone})`;
  return `${label} ${get("year")}-${get("month")}-${get("day")} ${get("hour")}:${get("minute")}`;
}

export function sourceLabel(item: Conference, locale: string) {
  if (item.kind === "journal")
    return locale === "zh" ? "书目目录" : "Bibliographic directory";
  if (!item.events?.length)
    return locale === "zh" ? "日期待公布／核验" : "Dates pending / not checked";
  const labels: Record<string, [string, string]> = {
    official: ["官网日期", "Official dates"],
    community: ["社区日历", "Community calendar"],
  };
  return (
    labels[item.source_kind || ""]?.[locale === "zh" ? 0 : 1] ||
    (locale === "zh" ? "日期待核验" : "Dates not checked")
  );
}
/** Compare reported precision in its original timezone; never add a displayed clock. */
export function passed(event: DeadlineEvent, now: number): boolean | undefined {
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
export function isDeadline(event: DeadlineEvent) {
  return event.is_deadline ?? deadlineTypes.has(event.type);
}
export function nextEvent(item: Conference, now: number) {
  return (item.events || [])
    .filter((e) => submissionTypes.has(e.type) && passed(e, now) === false)
    .sort(
      (a, b) =>
        Number(!!a.requires_existing_abstract) -
          Number(!!b.requires_existing_abstract) ||
        (a.utc || a.date).localeCompare(b.utc || b.date),
    )[0];
}
export function trackName(track: string, locale: string) {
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

/** Select one display edition without mutating latest metadata or its complete timeline. */
export function displayEdition(item: Conference, now: number): Conference {
  const year = nextEvent(item, now)?.edition_year || item.year;
  if (!year || year === item.year) return item;
  const edition = item.edition_summaries?.find((entry) => entry.year === year);
  return {
    ...item,
    year,
    location: edition?.location,
    start_date: edition?.start_date,
    end_date: edition?.end_date,
    main_start_date: edition?.main_start_date,
    main_end_date: edition?.main_end_date,
    date_note_zh: edition?.date_note_zh,
    date_note_en: edition?.date_note_en,
    website: edition?.website,
    url: edition?.website,
    source_kind: edition?.source_kind || "unknown",
    source_checked_at: edition?.source_checked_at,
  };
}

export function canExportCalendar(item: Conference) {
  return (
    !!item.start_date ||
    !!item.edition_summaries?.some((edition) => edition.start_date) ||
    !!item.events?.some((event) => /^\d{4}-\d{2}-\d{2}$/.test(event.date))
  );
}
