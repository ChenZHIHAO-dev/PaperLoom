import { useCallback, useEffect, useRef, useState } from "react";
import { ChatError } from "./api";
import { safeChatError } from "./copy";

/** Owner-session read cache. Language changes and reopening a saved result never submit work. */
export function useChatRead<T>(
  key: string | null,
  read: (signal: AbortSignal) => Promise<T>,
  onExpired: () => void,
  merge?: (previous: T, next: T) => T,
) {
  const [data, setData] = useState<{ key: string; value: T } | null>(null);
  const [error, setError] = useState<Error | null>(null);
  const [fetching, setFetching] = useState(false);
  const [serial, setSerial] = useState(0);
  const current = useRef({ key, serial, data, merge });
  current.current = { key, serial, data: current.current.data, merge };
  const loaded = useRef<string | null>(null);
  const accept = useCallback((value: T, target?: string, markLoaded = false) => {
    const state = current.current;
    const targetKey = target ?? state.key;
    if (targetKey === null) return;
    const previous = state.data?.key === targetKey ? state.data.value : null;
    const next = previous && state.merge ? state.merge(previous, value) : value;
    if (!previous || JSON.stringify(previous) !== JSON.stringify(next)) {
      const entry = { key: targetKey, value: next };
      current.current.data = entry;
      setData(entry);
    }
    if (markLoaded) loaded.current = JSON.stringify([targetKey, state.serial]);
    setError(null);
  }, []);
  const update = useCallback((change: (value: T | null) => T | null, target?: string) => {
    const targetKey = target ?? current.current.key;
    const previous = current.current.data;
    const next = change(previous?.key === targetKey ? previous.value : null);
    if (next !== null && targetKey !== null) accept(next, targetKey);
  }, [accept]);
  const refresh = useCallback(() => setSerial((value) => value + 1), []);
  const clear = useCallback(() => {
    loaded.current = null;
    current.current.data = null;
    setData(null);
    setError(null);
  }, []);
  const signature = JSON.stringify([key, serial]);
  useEffect(() => {
    if (key === null || loaded.current === signature) return;
    let live = true;
    const controller = new AbortController();
    const deadline = setTimeout(() => controller.abort(), 15000);
    setFetching(true);
    setError(null);
    read(controller.signal).then((value) => {
      if (live) { loaded.current = signature; accept(value, key); }
    }).catch((failure: unknown) => {
      if (!live) return;
      if (failure instanceof ChatError && failure.status === 401) onExpired();
      else setError(safeChatError(failure));
    }).finally(() => {
      clearTimeout(deadline);
      if (live) setFetching(false);
    });
    return () => { live = false; controller.abort(); clearTimeout(deadline); };
  }, [key, signature, read, onExpired, accept]);
  const value = data?.key === key ? data.value : null;
  return { value, error, fetching, loading: !value && fetching, refresh, accept, update, clear };
}
