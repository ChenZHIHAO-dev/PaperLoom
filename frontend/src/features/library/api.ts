import { api } from "../../shared/api";
import type { PaperList } from "../../shared/types";
export const loadLibrary = () => api<PaperList>("/library");
export const setPaperSaved = (id: string, saved: boolean) =>
  api<{ saved: boolean }>(`/library/${encodeURIComponent(id)}`, {
    method: "PUT",
    body: JSON.stringify({ saved }),
  });
