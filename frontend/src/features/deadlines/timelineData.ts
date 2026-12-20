import type { Conference, DeadlineEvent } from "../../shared/types";

const DAY = 86400000;
const PLOT_WIDTH = 1104;
export const stages = [
  ["abstract", "摘要", "Abstract"],
  ["full", "全文", "Paper"],
  ["rebuttal", "Rebuttal", "Rebuttal"],
  ["notification", "通知", "Decision"],
  ["meeting", "开会", "Meeting"],
] as const;
type Stage = (typeof stages)[number][0];
interface Mark {
  kind: Stage;
  date: string;
  end?: string;
  year?: number;
  event?: DeadlineEvent;
  left: number;
  width: number;
  lane: number;
}

export function dayValue(raw: string | undefined) {
  if (!raw || !/^\d{4}-\d{2}-\d{2}$/.test(raw)) return undefined;
  const value = Date.parse(raw + "T00:00:00Z");
  return Number.isFinite(value) &&
    new Date(value).toISOString().slice(0, 10) === raw
    ? value
    : undefined;
}

/** A calendar-date axis uses reported dates, never invented midnight deadlines. */
export function timelineMarks(
  item: Conference,
  start: number,
  end: number,
): Mark[] {
  const kinds: Record<string, Stage> = {
    abstract: "abstract",
    full: "full",
    submission: "full",
    paper: "full",
    rebuttal: "rebuttal",
    discussion_start: "rebuttal",
    rebuttal_start: "rebuttal",
    notification: "notification",
    final_decision: "notification",
    conference_start: "meeting",
  };
  const marks: Mark[] = [];
  for (const event of item.events || []) {
    const date = dayValue(event.date),
      kind = kinds[event.type];
    if (!kind || date === undefined || date < start || date >= end) continue;
    marks.push({
      kind,
      date: event.date,
      year: event.edition_year || item.year,
      event,
      left: (date - start) / (end - start),
      width: 0,
      lane: 0,
    });
  }
  for (const edition of item.edition_summaries?.length
    ? item.edition_summaries
    : [item]) {
    const first = dayValue(edition.start_date),
      last = dayValue(edition.end_date);
    if (
      first !== undefined &&
      last === undefined &&
      first >= start &&
      first < end
    ) {
      marks.push({
        kind: "meeting",
        date: edition.start_date!,
        year: edition.year,
        left: (first - start) / (end - start),
        width: 0,
        lane: 0,
      });
      continue;
    }
    if (
      first === undefined ||
      last === undefined ||
      first > last ||
      last < start ||
      first >= end
    )
      continue;
    marks.push({
      kind: "meeting",
      date: edition.start_date!,
      end: edition.end_date,
      year: edition.year,
      left: (Math.max(start, first) - start) / (end - start),
      width:
        (Math.min(end, last + DAY) - Math.max(start, first)) / (end - start),
      lane: 0,
    });
  }
  marks.sort((a, b) => a.left - b.left || a.kind.localeCompare(b.kind));
  // Pack actual dates into lanes. Hit areas remain 44px even for close deadlines.
  const laneEnds: number[] = [];
  for (const mark of marks) {
    const x = (mark.left + mark.width / 2) * (PLOT_WIDTH - 44);
    const hitWidth = Math.max(44, mark.width * (PLOT_WIDTH - 44));
    const hitStart = x - hitWidth / 2;
    const hitEnd = x + hitWidth / 2;
    let lane = laneEnds.findIndex((last) => last + 4 <= hitStart);
    if (lane < 0) lane = laneEnds.length;
    laneEnds[lane] = hitEnd;
    mark.lane = lane;
  }
  return marks;
}
