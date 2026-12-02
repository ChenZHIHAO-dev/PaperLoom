import { api } from "../../shared/api";
import type { PaperList } from "../../shared/types";
export const searchPapers = (query: string) =>
  api<PaperList>(`/search?q=${encodeURIComponent(query)}&topic=all`);
