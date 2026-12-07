import { api } from "../../shared/api";
import type {
  IngestionConfig,
  PaperList,
  SourceJob,
  Topic,
  CollectionSchedule,
  PublicationBackfillStatus,
  PublicationVerificationSchedule,
} from "../../shared/types";
export const loadFeed = (
  topic: string,
  sort: string,
  interestTopics: string[] = [],
  offset = 0,
  limit = 50,
) => {
  const query = new URLSearchParams({
    topic,
    sort,
    offset: String(offset),
    limit: String(limit),
  });
  if (interestTopics.length)
    query.set("topics", [...new Set(interestTopics)].join(","));
  return api<PaperList>(`/feed?${query}`);
};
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
export const loadSourceJob = (jobId: string) =>
  api<SourceJob>(`/sources/jobs/${encodeURIComponent(jobId)}`);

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
export const loadPublicationVerificationSchedule = () =>
  api<PublicationVerificationSchedule>("/sources/publications/schedule");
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
