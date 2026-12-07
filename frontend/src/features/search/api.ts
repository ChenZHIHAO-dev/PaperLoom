import { api } from "../../shared/api";
import type { PaperList } from "../../shared/types";
export const searchPapers = (
  query: string,
  scope: "all" | "title" = "all",
  offset = 0,
  limit = 50,
) => {
  const params = new URLSearchParams({
    q: query,
    topic: "all",
    scope,
    offset: String(offset),
    limit: String(limit),
  });
  return api<PaperList>(`/search?${params}`);
};
