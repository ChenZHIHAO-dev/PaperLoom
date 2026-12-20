import { api } from "../../shared/api";
import type {
  IngestionConfig,
  Paper,
  PaperList,
  Topic,
  CollectionSchedule,
  PublicationBackfillStatus,
  PublicationVerificationSchedule,
} from "../../shared/types";

export type Recognition = "best_paper" | "oral";
export type FeedPaper = Paper & {
  filter_metadata?: { citation_count: number | null; recognitions: Recognition[] };
};
type FeedResult = Omit<PaperList, "items"> & { items: FeedPaper[] };
export type FeedFilters = {
  topics_mode: "any" | "all";
  venue_kind: "all" | "conference" | "journal" | "unknown";
  venues: string[];
  year_from?: number;
  year_to?: number;
  min_citations?: number;
  recognitions: Recognition[];
};
export type FeedFilterOptions = {
  total: number;
  venue_kinds: { value: string; count: number }[];
  venues: { value: string; kind: string; count: number }[];
  years: { value: number; count: number }[];
  recognitions: { value: Recognition; count: number }[];
  coverage: {
    publication_year_known: number;
    publication_year_unknown: number;
    citation_count_known: number;
    citation_count_unknown: number;
    recognition_known: number;
    recognition_unknown: number;
  };
};
export const emptyFeedFilters = (): FeedFilters => ({
  topics_mode: "any", venue_kind: "all", venues: [], recognitions: [],
});

export const loadFeed = (
  topic: string,
  sort: string,
  interestTopics: string[] = [],
  offset = 0,
  limit = 50,
  filters: FeedFilters = emptyFeedFilters(),
  signal?: AbortSignal,
) => {
  const query = new URLSearchParams({
    topic,
    sort,
    offset: String(offset),
    limit: String(limit),
  });
  if (interestTopics.length)
    query.set("topics", [...new Set(interestTopics)].join(","));
  query.set("topics_mode", filters.topics_mode);
  query.set("venue_kind", filters.venue_kind);
  filters.venues.forEach((value) => query.append("venue", value));
  if (filters.year_from !== undefined) query.set("year_from", String(filters.year_from));
  if (filters.year_to !== undefined) query.set("year_to", String(filters.year_to));
  if (filters.min_citations !== undefined) query.set("min_citations", String(filters.min_citations));
  if (filters.recognitions.length) query.set("recognitions", filters.recognitions.join(","));
  return api<FeedResult>(`/feed?${query}`, { signal });
};
export const loadFeedFilterOptions = (signal?: AbortSignal) => api<FeedFilterOptions>("/feed/filters", { signal });
export const loadTopics = () => api<Topic[]>("/topics");

export const loadSourceStatus = () =>
  api<import("../../shared/types").SourceStatus>("/sources/status");
export const refreshSources = (config?: IngestionConfig) =>
  api<{ job_id: string; status: string }>("/sources/refresh", {
    method: "POST",
    ...(config ? { body: JSON.stringify(config) } : {}),
  });
export const resumeSourceJob = (jobId: string) =>
  api<{ job_id: string; status: string }>(
    `/sources/jobs/${encodeURIComponent(jobId)}/resume`,
    { method: "POST" },
  );
export const loadCollectionSchedule = () =>
  api<CollectionSchedule>("/sources/schedule");
export const toggleCollectionSchedule = (enabled: boolean) =>
  api<CollectionSchedule>("/sources/schedule", {
    method: "PATCH",
    body: JSON.stringify({ enabled }),
  });
export const saveCollectionSchedule = (schedule: {
  enabled: boolean;
  interval_minutes: number;
  config: IngestionConfig;
}) =>
  api<CollectionSchedule>("/sources/schedule", {
    method: "PUT",
    body: JSON.stringify(schedule),
  });
export const runCollectionSchedule = () =>
  api<{ job_id?: string; status?: string }>("/sources/schedule/run", {
    method: "POST",
  });
export const loadPublicationBackfillStatus = () =>
  api<PublicationBackfillStatus>("/sources/publications/status");
export const savePublicationVerificationInterval = (retryIntervalDays: number) =>
  api<PublicationVerificationSchedule>("/sources/publications/schedule", {
    method: "PUT",
    body: JSON.stringify({ retry_interval_days: retryIntervalDays }),
  });
export const togglePublicationVerification = (enabled: boolean) =>
  api<PublicationVerificationSchedule>("/sources/publications/schedule", {
    method: "PATCH",
    body: JSON.stringify({ enabled }),
  });
export const refreshPublicationMetadata = () =>
  api<{ status: string }>("/sources/publications/refresh", {
    method: "POST",
  });
