import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "../../shared/api";
import { openManagementEvents } from "./api";
import type { ManagementVersions } from "./types";

const slices = ["overview", "config", "tasks", "usage"] as const;

function versionsFrom(value: string): ManagementVersions | null {
  try {
    const parsed: unknown = JSON.parse(value);
    if (!parsed || typeof parsed !== "object") return null;
    const row = parsed as Record<string, unknown>;
    if (!slices.every((key) => typeof row[key] === "string" && row[key].length > 0)) return null;
    return Object.fromEntries(slices.map((key) => [key, row[key]])) as ManagementVersions;
  } catch {
    return null;
  }
}

/** One owner-scoped connection. Native SSE reconnection never starts a polling loop. */
export function useManagementEvents(onExpired: () => void) {
  const [versions, setVersions] = useState<ManagementVersions | null>(null);
  const [connection, setConnection] = useState<"connecting" | "connected" | "reconnecting" | "unavailable">("connecting");
  const [attempt, setAttempt] = useState(0);
  const [initialFallback, setInitialFallback] = useState(false);
  const [sessionCheck, setSessionCheck] = useState(0);
  const receivedEvent = useRef(false);
  useEffect(() => {
    let current = true;
    let source: EventSource;
    let closedChecked = false;
    let disconnectNotice: ReturnType<typeof setTimeout> | undefined;
    const clearDisconnectNotice = () => { clearTimeout(disconnectNotice); disconnectNotice = undefined; };
    const firstEventDeadline = setTimeout(() => { if (current) setInitialFallback(true); }, 8000);
    setConnection("connecting");
    try {
      source = openManagementEvents();
    } catch {
      setConnection("unavailable");
      setInitialFallback(true);
      clearTimeout(firstEventDeadline);
      return () => { current = false; };
    }
    const change = (event: Event) => {
      if (!current) return;
      const next = versionsFrom((event as MessageEvent<string>).data);
      if (!next) return;
      clearTimeout(firstEventDeadline);
      clearDisconnectNotice();
      receivedEvent.current = true;
      setVersions((previous) => previous && slices.every((key) => previous[key] === next[key]) ? previous : next);
      setConnection("connected");
    };
    const expired = () => {
      if (!current) return;
      source.close();
      onExpired();
    };
    source.addEventListener("change", change);
    source.addEventListener("auth_expired", expired);
    source.onopen = () => {
      if (current) { closedChecked = false; clearDisconnectNotice(); setConnection("connected"); }
    };
    source.onerror = () => {
      if (current) {
        setInitialFallback(true);
        if (source.readyState === EventSource.CLOSED) {
          clearDisconnectNotice();
          setConnection("unavailable");
          if (receivedEvent.current && !closedChecked) { closedChecked = true; setSessionCheck((value) => value + 1); }
        }
        else if (!receivedEvent.current) setConnection("reconnecting");
        else if (!disconnectNotice) disconnectNotice = setTimeout(() => { if (current) setConnection("reconnecting"); }, 8000);
      }
    };
    return () => {
      current = false;
      clearTimeout(firstEventDeadline);
      clearDisconnectNotice();
      source.removeEventListener("change", change);
      source.removeEventListener("auth_expired", expired);
      source.close();
    };
  }, [attempt, onExpired]);
  const reconnect = useCallback(() => setAttempt((value) => value + 1), []);
  return { versions, connection, reconnect, initialFallback, sessionCheck };
}

/** Load only an opened, invalidated slice. Unchanged responses keep their object identity. */
export function useManagementResource<T>(
  enabled: boolean,
  version: string | null | undefined,
  queryKey: string,
  read: (signal: AbortSignal) => Promise<T>,
  onExpired: () => void,
) {
  const [data, setData] = useState<{ key: string; value: T } | null>(null);
  const dataRef = useRef(data);
  const [error, setError] = useState<ApiError | Error | null>(null);
  const [pending, setPending] = useState(false);
  const [invalidation, setInvalidation] = useState(0);
  const loaded = useRef<string | null>(null);
  const signature = JSON.stringify([version, queryKey, invalidation]);
  const accept = useCallback((value: T) => {
    const previous = dataRef.current;
    if (!previous || previous.key !== queryKey || JSON.stringify(previous.value) !== JSON.stringify(value)) {
      const next = { key: queryKey, value };
      dataRef.current = next;
      setData(next);
    }
    setError(null);
  }, [queryKey]);
  const invalidate = useCallback(() => setInvalidation((value) => value + 1), []);
  useEffect(() => {
    if (!enabled || !version || loaded.current === signature) {
      setPending(false);
      return;
    }
    let current = true;
    const controller = new AbortController();
    const deadline = setTimeout(() => controller.abort(), 15000);
    setPending(true);
    setError(null);
    read(controller.signal).then((value) => {
      if (!current) return;
      loaded.current = signature;
      accept(value);
    }).catch((failure: unknown) => {
      if (!current) return;
      if (failure instanceof ApiError && failure.status === 401) onExpired();
      else setError(failure instanceof ApiError ? new ApiError(failure.status, "") : new Error("request_failed"));
    }).finally(() => {
      clearTimeout(deadline);
      if (current) setPending(false);
    });
    return () => { current = false; controller.abort(); clearTimeout(deadline); };
  }, [enabled, version, queryKey, read, onExpired, signature, accept]);
  const value = data?.key === queryKey ? data.value : null;
  return { value, error, loading: !value && pending, accept, invalidate };
}
