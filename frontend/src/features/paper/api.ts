import { api } from "../../shared/api";
import type { Paper } from "../../shared/types";
export const loadPaper = (id: string) =>
  api<Paper>(`/papers/${encodeURIComponent(id)}`);
export const saveNote = (id: string, note: string) =>
  api<{ note: string }>(`/library/${encodeURIComponent(id)}/note`, {
    method: "PATCH",
    body: JSON.stringify({ note }),
  });
