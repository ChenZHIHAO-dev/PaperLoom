import { api } from "../../shared/api";
import type { PaperList, Topic } from "../../shared/types";
export const loadFeed = (topic: string, sort: string) =>
  api<PaperList>(`/feed?topic=${encodeURIComponent(topic)}&sort=${sort}`);
export const loadTopics = () => api<Topic[]>("/topics");

export const loadSourceStatus = () =>
  api<import("../../shared/types").SourceStatus>("/sources/status");
export const refreshSources = () =>
  api<{ job_id: string; status: string }>("/sources/refresh", {
    method: "POST",
  });
