import { expandTopicIds } from "../../shared/topics";
import type { IngestionConfig } from "../../shared/types";

export const defaults: IngestionConfig = {
  sources: ["arxiv", "usenix_osdi25"],
  mode: "incremental",
  max_candidates: 150,
  keywords: [],
  exclude_keywords: [],
  research_topics: [],
};
export const terms = (text: string) =>
  text
    .split(/[,，]/)
    .map((v) => v.trim())
    .filter(Boolean);
export const candidateLimit = (value: IngestionConfig) => value.max_candidates ?? (value.page_size ?? 50) * (value.max_pages ?? 3);

/** Only an explicit new scope/save converts legacy paging into a global budget. */
export function collectionScope(value: IngestionConfig): IngestionConfig {
  const scope = { ...value };
  delete scope.page_size;
  delete scope.max_pages;
  delete scope.categories;
  return { ...scope, max_candidates: candidateLimit(value), research_topics: expandTopicIds(value.research_topics) };
}
