import type { ConferenceFilters } from "./api";

export type PlanningView = "ccf" | "systems" | "followed" | "journals";
export type DisplayMode = "cards" | "table" | "timeline";
export type TimezoneChoice =
  "local" | "Asia/Shanghai" | "Etc/GMT+12" | "UTC" | "America/Los_Angeles";
export const defaultFilters: ConferenceFilters = {
  profile: "all",
  sort: "rank",
  days: 0,
  rank: "A,B",
  field: "ai",
  kind: "conference",
  status: "upcoming",
  query: "",
};
export function viewFilters(view: PlanningView): ConferenceFilters {
  return view === "systems" || view === "followed"
    ? {
        ...defaultFilters,
        profile: view === "systems" ? "ai_systems" : "all",
        field: "all",
        rank: "all",
        status: "all",
        sort: "deadline",
      }
    : {
        ...defaultFilters,
        kind: view === "journals" ? "journal" : "conference",
        status: view === "journals" ? "all" : "upcoming",
      };
}
const oneOf = <T extends string>(
  value: string | null,
  allowed: readonly T[],
  fallback: T,
): T => (allowed.includes(value as T) ? (value as T) : fallback);
export function readPlanningLocation(search: string) {
  const q = new URLSearchParams(search);
  const view = oneOf(
    q.get("ddl_view"),
    ["ccf", "systems", "followed", "journals"] as const,
    "ccf",
  );
  const defaults = viewFilters(view);
  const field = oneOf(
    q.get("ddl_field"),
    ["all", "ai", "cg", "ct", "db", "ds", "hi", "mx", "nw", "sc", "se"],
    defaults.field,
  );
  const rank = oneOf(
    q.get("ddl_rank"),
    ["all", "A,B", "A", "B", "C", "unranked"],
    defaults.rank,
  );
  const status = oneOf(
    q.get("ddl_status"),
    ["all", "upcoming", "expired", "unknown"],
    defaults.status,
  );
  const rawDays = Number(q.get("ddl_days") || 0);
  const days =
    [0, 30, 90, 180].includes(rawDays) && status === "upcoming"
      ? (rawDays as 0 | 30 | 90 | 180)
      : 0;
  const tags = [
    ...new Set(
      (q.get("ddl_tags") || "")
        .split(",")
        .filter((t) =>
          [
            "arch",
            "systems",
            "ai_infra",
            "ai",
            "network",
            "eda_fpga",
            "hpc_storage",
          ].includes(t),
        ),
    ),
  ].join(",");
  const filters: ConferenceFilters = {
    ...defaults,
    field,
    rank,
    status,
    days,
    sort: oneOf(
      q.get("ddl_sort"),
      ["rank", "deadline", "conference_date"] as const,
      defaults.sort,
    ),
    tags: view === "systems" ? tags : undefined,
    query: (q.get("ddl_q") || "").slice(0, 200),
    new_submission_only: view !== "journals" && q.get("ddl_new") === "1",
    official_only: view !== "journals" && q.get("ddl_official") === "1",
  };
  const rawPage = Number(q.get("ddl_page"));
  const rawVenue = q.get("venue");
  return {
    view,
    filters,
    page:
      Number.isSafeInteger(rawPage) && rawPage > 0 && rawPage <= 10000
        ? rawPage
        : 1,
    mode: q.has("ddl_mode")
      ? oneOf(
          q.get("ddl_mode"),
          ["cards", "table", "timeline"] as const,
          "cards",
        )
      : undefined,
    timezone: oneOf(
      q.get("ddl_tz"),
      [
        "local",
        "Asia/Shanghai",
        "Etc/GMT+12",
        "UTC",
        "America/Los_Angeles",
      ] as const,
      "local",
    ),
    priority: q.get("ddl_priority") === "1",
    venue:
      rawVenue && /^[a-z0-9][a-z0-9_-]{0,100}$/i.test(rawVenue)
        ? rawVenue
        : null,
  };
}
export type PlanningLocation = Omit<
  ReturnType<typeof readPlanningLocation>,
  "mode"
> & { mode: DisplayMode };

/** Keep app routing intact; only the module-owned parameters are replaced. */
export function planningUrl(search: string, value: PlanningLocation) {
  const q = new URLSearchParams(search);
  for (const key of [...q.keys()])
    if (key.startsWith("ddl_") || key === "venue") q.delete(key);
  q.set("view", "deadlines");
  q.set("ddl_view", value.view);
  q.set("ddl_field", value.filters.field);
  q.set("ddl_rank", value.filters.rank);
  q.set("ddl_status", value.filters.status);
  q.set("ddl_sort", value.filters.sort);
  if (value.filters.tags) q.set("ddl_tags", value.filters.tags);
  if (value.filters.query) q.set("ddl_q", value.filters.query);
  if (value.filters.days) q.set("ddl_days", String(value.filters.days));
  if (value.filters.new_submission_only) q.set("ddl_new", "1");
  if (value.filters.official_only) q.set("ddl_official", "1");
  if (value.page > 1) q.set("ddl_page", String(value.page));
  if (value.priority) q.set("ddl_priority", "1");
  q.set("ddl_mode", value.mode);
  q.set("ddl_tz", value.timezone);
  if (value.venue) q.set("venue", value.venue);
  return `/?${q}`;
}
