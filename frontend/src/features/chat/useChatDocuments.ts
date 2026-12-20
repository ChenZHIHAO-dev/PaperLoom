import { useCallback, useEffect, useRef, useState } from "react";
import { ChatError, deleteChatDocument, uploadChatDocument } from "./api";
import { safeChatError } from "./copy";
import type { ChatDocument, ChatStatus } from "./types";

export interface DraftDocument {
  key: string;
  filename: string;
  file: File | null;
  document: ChatDocument | null;
  status: "uploading" | "ready" | "failed";
  error: Error | null;
}

export const CHAT_DOCUMENT_ACCEPT = ".pdf,.txt,.md,.docx,application/pdf,text/plain,text/markdown,application/vnd.openxmlformats-officedocument.wordprocessingml.document";
let nextKey = 0;

/** Upload and private preview are storage-only; only explicit Send authorizes a model request. */
export function useChatDocuments(onChanged: () => void, onExpired: () => void, limits?: ChatStatus["limits"]) {
  const [items, setItems] = useState<DraftDocument[]>([]);
  const [error, setError] = useState<Error | null>(null);
  const current = useRef<DraftDocument[]>([]);
  const controllers = useRef(new Map<string, AbortController>());
  const cleanups = useRef(new Set<AbortController>());
  const live = useRef(true);
  const maxDocuments = limits?.documents_per_turn ?? 4;
  const maxBytes = limits?.document_bytes ?? 10 * 1024 * 1024;
  const replace = useCallback((next: DraftDocument[]) => { current.current = next; setItems(next); }, []);

  useEffect(() => {
    live.current = true;
    return () => {
      live.current = false;
      for (const controller of controllers.current.values()) controller.abort();
      for (const controller of cleanups.current) controller.abort();
      controllers.current.clear(); cleanups.current.clear(); current.current = [];
    };
  }, []);

  const discardAsset = useCallback((id: string) => {
    const controller = new AbortController();
    cleanups.current.add(controller);
    const timeout = setTimeout(() => controller.abort(), 15000);
    void deleteChatDocument(id, controller.signal).catch((failure) => {
      // A document retained after an uncertain send may already be bound to its saved turn.
      if (live.current && failure instanceof ChatError && failure.status === 401) onExpired();
    }).finally(() => { clearTimeout(timeout); cleanups.current.delete(controller); });
  }, [onExpired]);

  const upload = useCallback(async (key: string, file: File) => {
    const controller = new AbortController();
    controllers.current.set(key, controller);
    const timeout = setTimeout(() => controller.abort(), 60000);
    try {
      const document = await uploadChatDocument(file, controller.signal);
      if (!live.current) return;
      if (!current.current.some((item) => item.key === key)) { discardAsset(document.id); return; }
      replace(current.current.map((item) => item.key === key ? { ...item, document, file: null, status: "ready", error: null } : item));
    } catch (failure) {
      if (!live.current || !current.current.some((item) => item.key === key)) return;
      if (failure instanceof ChatError && failure.status === 401) { onExpired(); return; }
      const uploadError = failure instanceof ChatError ? safeChatError(failure) : new ChatError(0, "document_upload_failed");
      replace(current.current.map((item) => item.key === key ? { ...item, status: "failed", error: uploadError } : item));
    } finally { clearTimeout(timeout); controllers.current.delete(key); }
  }, [discardAsset, onExpired, replace]);

  const add = useCallback((files: File[]) => {
    if (!files.length) return;
    setError(null);
    if (current.current.length + files.length > maxDocuments) { setError(new ChatError(422, "document_too_many")); return; }
    if (files.some((file) => !/\.(pdf|txt|md|docx)$/i.test(file.name))) { setError(new ChatError(415, "unsupported_document_type")); return; }
    if (files.some((file) => file.size > maxBytes)) { setError(new ChatError(413, "document_too_large")); return; }
    const added: DraftDocument[] = files.map((file) => ({ key: `document-${++nextKey}`, filename: file.name, file, document: null, status: "uploading", error: null }));
    replace([...current.current, ...added]);
    onChanged();
    for (const item of added) void upload(item.key, item.file!);
  }, [maxBytes, maxDocuments, onChanged, replace, upload]);

  const remove = useCallback((key: string) => {
    const item = current.current.find((value) => value.key === key);
    controllers.current.get(key)?.abort();
    replace(current.current.filter((value) => value.key !== key));
    setError(null); onChanged();
    if (item?.document) discardAsset(item.document.id);
  }, [discardAsset, onChanged, replace]);

  const retry = useCallback((key: string) => {
    const item = current.current.find((value) => value.key === key);
    if (!item?.file || item.status !== "failed") return;
    replace(current.current.map((value) => value.key === key ? { ...value, status: "uploading", error: null } : value));
    setError(null); onChanged(); void upload(key, item.file);
  }, [onChanged, replace, upload]);

  const discard = useCallback(() => {
    for (const controller of controllers.current.values()) controller.abort();
    for (const item of current.current) if (item.document) discardAsset(item.document.id);
    replace([]); setError(null);
  }, [discardAsset, replace]);
  const accepted = useCallback(() => { replace([]); setError(null); }, [replace]);

  return { items, error, add, remove, retry, discard, accepted,
    ids: items.flatMap((item) => item.document ? [item.document.id] : []),
    ready: items.every((item) => item.status === "ready") };
}
