import { useCallback, useEffect, useRef, useState } from "react";

/** One write at a time. When another edit arrives, the next write uses the latest value. */
export function useAutosave<Value>(initial: Value, write: (value: Value) => Promise<unknown>, delay: number) {
  const latest = useRef(initial);
  const saved = useRef(initial);
  const pending = useRef<Promise<boolean> | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const mounted = useRef(false);
  const writer = useRef(write);
  writer.current = write;
  const [status, setStatus] = useState<"idle" | "dirty" | "saving" | "saved" | "failed">("idle");

  const flush = useCallback(function flush() {
    window.clearTimeout(timer.current);
    if (pending.current) return pending.current;
    if (Object.is(latest.current, saved.current)) return Promise.resolve(true);

    const send = async () => {
      if (mounted.current) setStatus("saving");
      try {
        while (!Object.is(latest.current, saved.current)) {
          const value = latest.current;
          await writer.current(value);
          saved.current = value;
        }
        if (mounted.current) setStatus("saved");
        return true;
      } catch {
        if (mounted.current) setStatus("failed");
        return false;
      }
    };
    const request = send().finally(() => { pending.current = null; });
    pending.current = request;
    return request;
  }, []);

  const update = useCallback((value: Value) => {
    if (Object.is(latest.current, value)) return;
    latest.current = value;
    if (!pending.current) setStatus(Object.is(saved.current, value) ? "saved" : "dirty");
    window.clearTimeout(timer.current);
    if (!Object.is(saved.current, value) || pending.current) {
      timer.current = window.setTimeout(() => void flush(), delay);
    }
  }, [delay, flush]);
  const seed = useCallback((value: Value) => {
    latest.current = value;
    saved.current = value;
  }, []);

  useEffect(() => {
    mounted.current = true;
    const persist = () => { void flush(); };
    window.addEventListener("pagehide", persist);
    return () => {
      mounted.current = false;
      window.removeEventListener("pagehide", persist);
      void flush();
    };
  }, [flush]);
  return { status, update, flush, seed };
}
