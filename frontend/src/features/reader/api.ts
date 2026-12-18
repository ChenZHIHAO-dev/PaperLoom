import { api } from "../../shared/api";
import type { ReaderAnnotation, ReaderPosition, ReaderSelection, ReaderSnapshot, ReaderTarget } from "./types";

function readerPath({ kind, id }: ReaderTarget) {
  return `/reader/${kind}/${encodeURIComponent(id)}`;
}

export function loadReader(target: ReaderTarget, skipPdf: boolean, signal: AbortSignal, owner?: number) {
  return api<ReaderSnapshot>(`${readerPath(target)}?skip_pdf=${skipPdf}`, {
    signal, headers: owner === undefined ? undefined : { "X-PaperLoom-Owner": String(owner) },
  });
}

export function prepareReader(target: ReaderTarget, skipPdf: boolean, signal: AbortSignal, owner?: number) {
  return api<ReaderSnapshot>(`${readerPath(target)}/prepare?skip_pdf=${skipPdf}`, {
    method: "POST", signal, headers: owner === undefined ? undefined : { "X-PaperLoom-Owner": String(owner) },
  });
}

function writeOptions(owner: number, method: string, payload?: unknown, keepalive = false): RequestInit {
  const body = payload === undefined ? undefined : JSON.stringify(payload);
  return {
    method, body,
    headers: { "X-PaperLoom-Owner": String(owner) },
    keepalive: keepalive && !!body && new TextEncoder().encode(body).length < 60 * 1024,
  };
}

export function savePosition(target: ReaderTarget, owner: number, version: string, position: ReaderPosition) {
  return api<ReaderPosition>(`${readerPath(target)}/progress`, writeOptions(owner, "PUT", { ...position, version }, true));
}

export function setPaperRead(target: ReaderTarget, owner: number, read: boolean) {
  return api<{ is_read: boolean }>(`${readerPath(target)}/read`, writeOptions(owner, "PUT", { read }));
}

export function savePaperNote(target: ReaderTarget, owner: number, note: string) {
  const id = encodeURIComponent(target.id);
  const path = target.kind === "local" ? `/library/local/${id}` : `/library/${id}/note`;
  return api<{ note: string }>(path, writeOptions(owner, "PATCH", { note }, true));
}

export function addAnnotation(target: ReaderTarget, owner: number, version: string, selection: ReaderSelection, note: string) {
  return api<ReaderAnnotation>(`${readerPath(target)}/annotations`, writeOptions(owner, "POST", { ...selection, version, note }));
}

export function deleteAnnotation(target: ReaderTarget, owner: number, id: string) {
  return api<void>(`${readerPath(target)}/annotations/${encodeURIComponent(id)}`, writeOptions(owner, "DELETE"));
}

export function linkPdf(target: ReaderTarget, owner: number, localId: string | null) {
  return api<ReaderSnapshot>(`${readerPath(target)}/link`, writeOptions(owner, "PUT", { local_id: localId }));
}
