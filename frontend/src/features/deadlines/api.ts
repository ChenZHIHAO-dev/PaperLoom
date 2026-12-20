import { api } from "../../shared/api";
import type { ConferenceList, PaperList } from "../../shared/types";

export interface ConferenceFilters {
  profile: "all" | "ai_systems";
  sort: "rank" | "deadline" | "conference_date";
  tags?: string;
  ids?: string;
  priority_ids?: string;
  new_submission_only?: boolean;
  official_only?: boolean;
  days: 0 | 30 | 90 | 180;
  rank: string;
  field: string;
  kind: "conference" | "journal";
  status: string;
  query: string;
}

export const loadConferences = (
  filters: ConferenceFilters,
  offset = 0,
  limit = 12,
) =>
  api<ConferenceList>(
    `/deadlines?${new URLSearchParams({
      ...Object.fromEntries(
        Object.entries(filters)
          .filter(([, value]) => value !== undefined)
          .map(([key, value]) => [key, String(value)]),
      ),
      days: String(filters.days),
      offset: String(offset),
      limit: String(limit),
    })}`,
  );

export const loadVenue = (id: string) =>
  api<import("../../shared/types").Conference>(
    `/deadlines/${encodeURIComponent(id)}`,
  );

export const refreshDeadlineSources = () =>
  api<{ status: string }>("/deadlines/refresh", { method: "POST" });

export const conferenceCalendarUrl = (id: string, locale: string) =>
  `/api/v1/deadlines/${encodeURIComponent(id)}/calendar.ics?${new URLSearchParams({ locale, upcoming_only: "false" })}`;

export const followedCalendarUrl = (ids: string[], locale: string) =>
  `/api/v1/deadlines/calendar.ics?${new URLSearchParams({ ids: ids.join(","), locale, upcoming_only: "false" })}`;

export const loadConferencePapers = (id: string, offset = 0, limit = 12) =>
  api<PaperList>(
    `/deadlines/${encodeURIComponent(id)}/papers?${new URLSearchParams({ offset: String(offset), limit: String(limit) })}`,
  );
