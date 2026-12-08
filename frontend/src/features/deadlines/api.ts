import { api } from "../../shared/api";
import type { ConferenceList, PaperList } from "../../shared/types";

export interface ConferenceFilters {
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
      ...filters,
      offset: String(offset),
      limit: String(limit),
    })}`,
  );

export const loadConferencePapers = (id: string, offset = 0, limit = 12) =>
  api<PaperList>(
    `/deadlines/${encodeURIComponent(id)}/papers?${new URLSearchParams({ offset: String(offset), limit: String(limit) })}`,
  );
