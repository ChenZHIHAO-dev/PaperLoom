import { api } from "../../shared/api";
import type { Paper } from "../../shared/types";

export type LibrarySource = "all" | "local" | "cloud";
export type LibraryFilter = "all" | "notes";
export interface Folder { id: string; name: string; parent_id: string | null }
export type LibraryItem = (LocalPaper | CloudPaper) & { folder_id: string | null };

export interface LocalPaper {
  kind: "local";
  id: string;
  title: string;
  authors: string[];
  year: number | null;
  filename: string;
  pages: number;
  byte_size: number;
  created_at: string;
  note: string;
  pdf_url: string;
}

export interface CloudPaper {
  kind: "cloud";
  id: string;
  paper: Paper;
}

export interface LibraryCollection {
  items: LibraryItem[];
  folders: Folder[];
  total: number;
  offset: number;
  limit: number;
  has_more: boolean;
  next_offset: number | null;
  counts: { all: number; local: number; cloud: number; notes: number };
}

export interface LibraryQuery {
  folder?: string;
  source: LibrarySource;
  filter: LibraryFilter;
  q: string;
  offset: number;
  limit: number;
}

export function loadLibrary(query: LibraryQuery, signal: AbortSignal, owner?: number) {
  const params = new URLSearchParams({
    source: query.source,
    filter: query.filter,
    q: query.q,
    offset: String(query.offset),
    limit: String(query.limit),
  });
  if (query.folder) params.set("folder", query.folder);
  return api<LibraryCollection>(`/library/collection?${params}`, {
    signal, headers: owner === undefined ? undefined : { "X-PaperLoom-Owner": String(owner) },
  });
}

export function folderRequest<T>(owner: number, method: "POST" | "PATCH" | "DELETE" | "PUT",
  destination: string, body?: object) {
  return api<T>(`/library/folders${destination}`, {
    method, headers: { "X-PaperLoom-Owner": String(owner) }, body: JSON.stringify(body),
  });
}

export function uploadLocalPaper(file: File, signal: AbortSignal, owner?: number) {
  return api<{ item: LocalPaper; duplicate: boolean }>("/library/local", {
    method: "POST",
    signal,
    body: file,
    headers: {
      "Content-Type": "application/pdf", "X-Filename": encodeURIComponent(file.name),
      ...(owner === undefined ? {} : { "X-PaperLoom-Owner": String(owner) }),
    },
  });
}

export function editLocalPaper(id: string, title: string, note: string, signal: AbortSignal) {
  return api<LocalPaper>(`/library/local/${encodeURIComponent(id)}`, {
    method: "PATCH",
    signal,
    body: JSON.stringify({ title, note }),
  });
}

export function deleteLocalPaper(id: string, signal: AbortSignal) {
  return api<void>(`/library/local/${encodeURIComponent(id)}`, { method: "DELETE", signal });
}

export const setPaperSaved = (id: string, saved: boolean) =>
  api<{ saved: boolean }>(`/library/${encodeURIComponent(id)}`, {
    method: "PUT",
    body: JSON.stringify({ saved }),
  });
