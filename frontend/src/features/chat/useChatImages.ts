import { useCallback, useEffect, useRef, useState } from "react";
import type { VisionImage } from "../../shared/types";
import { ChatError, deleteChatUpload, uploadChatImage } from "./api";
import { safeChatError } from "./copy";

export interface DraftImage {
  key: string;
  filename: string;
  file: File | null;
  image: VisionImage | null;
  status: "uploading" | "ready" | "failed";
  error: Error | null;
}
const formats = new Set(["image/png", "image/jpeg", "image/webp"]);
let nextKey = 0;

/** Uploads only store authenticated assets. A model request still requires explicit Send. */
export function useChatImages(onChanged: () => void, onExpired: () => void) {
  const [items, setItems] = useState<DraftImage[]>([]);
  const [error, setError] = useState<Error | null>(null);
  const current = useRef<DraftImage[]>([]);
  const controllers = useRef(new Map<string, AbortController>());
  const cleanups = useRef(new Set<AbortController>());
  const live = useRef(true);
  const replace = useCallback((next: DraftImage[]) => { current.current = next; setItems(next); }, []);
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
    void deleteChatUpload(id, controller.signal).catch((failure) => {
      // A retained image may already belong to an accepted request. Never delete its history.
      if (live.current && failure instanceof ChatError && failure.status === 401) onExpired();
    }).finally(() => { clearTimeout(timeout); cleanups.current.delete(controller); });
  }, [onExpired]);

  const upload = useCallback(async (key: string, file: File) => {
    const controller = new AbortController();
    controllers.current.set(key, controller);
    const timeout = setTimeout(() => controller.abort(), 60000);
    try {
      const image = await uploadChatImage(file, controller.signal);
      if (!live.current) return;
      if (!current.current.some((item) => item.key === key)) { discardAsset(image.id); return; }
      replace(current.current.map((item) => item.key === key ? { ...item, image, file: null, status: "ready", error: null } : item));
    } catch (failure) {
      if (!live.current || !current.current.some((item) => item.key === key)) return;
      if (failure instanceof ChatError && failure.status === 401) { onExpired(); return; }
      replace(current.current.map((item) => item.key === key ? { ...item, status: "failed", error: safeChatError(failure) } : item));
    } finally { clearTimeout(timeout); controllers.current.delete(key); }
  }, [discardAsset, onExpired, replace]);

  const add = useCallback((files: File[]) => {
    if (!files.length) return;
    setError(null);
    if (current.current.length + files.length > 4) { setError(new ChatError(422, "vision_too_many_images")); return; }
    if (files.some((file) => !formats.has(file.type))) { setError(new ChatError(415, "vision_image_invalid")); return; }
    if (files.some((file) => file.size > 8 * 1024 * 1024)) { setError(new ChatError(413, "vision_image_too_large")); return; }
    const added: DraftImage[] = files.map((file) => ({ key: `image-${++nextKey}`, filename: file.name, file, image: null, status: "uploading", error: null }));
    replace([...current.current, ...added]);
    onChanged();
    for (const item of added) void upload(item.key, item.file!);
  }, [onChanged, replace, upload]);

  const remove = useCallback((key: string) => {
    const item = current.current.find((value) => value.key === key);
    controllers.current.get(key)?.abort();
    replace(current.current.filter((value) => value.key !== key));
    setError(null); onChanged();
    if (item?.image) discardAsset(item.image.id);
  }, [discardAsset, onChanged, replace]);
  const retry = useCallback((key: string) => {
    const item = current.current.find((value) => value.key === key);
    if (!item?.file || item.status !== "failed") return;
    replace(current.current.map((value) => value.key === key ? { ...value, status: "uploading", error: null } : value));
    setError(null); onChanged(); void upload(key, item.file);
  }, [onChanged, replace, upload]);
  const discard = useCallback(() => {
    for (const controller of controllers.current.values()) controller.abort();
    for (const item of current.current) if (item.image) discardAsset(item.image.id);
    replace([]); setError(null);
  }, [discardAsset, replace]);
  const accepted = useCallback(() => { replace([]); setError(null); }, [replace]);
  return { items, error, add, remove, retry, discard, accepted,
    ids: items.flatMap((item) => item.image ? [item.image.id] : []),
    ready: items.every((item) => item.status === "ready") };
}
