import { useCallback, useEffect, useRef, useState } from "react";
import { openConversationEvents } from "./api";
import { isActiveTurn } from "./copy";
import type { ChatTurn } from "./types";

function turnFrom(value: string): ChatTurn | null {
  try {
    const turn = JSON.parse(value) as ChatTurn;
    return typeof turn?.id === "string" && typeof turn.user_text === "string" && typeof turn.assistant_text === "string" &&
      typeof turn.updated_at === "string" && ["queued", "preparing", "running", "completed", "failed", "cancelled", "interrupted"].includes(turn.status)
      ? turn : null;
  } catch { return null; }
}

export function useChatStream({ id, active, onTurn, onMaterialReady, onFinished, onSessionCheck, onExpired }: {
  id: string | null;
  active: boolean;
  onTurn: (id: string, turn: ChatTurn) => void;
  onMaterialReady: (id: string, turnId: string) => void;
  onFinished: (id: string, turnId: string) => void;
  onSessionCheck: () => void;
  onExpired: () => void;
}) {
  const [connection, setConnection] = useState<"connecting" | "connected" | "disconnected">("connecting");
  const [attempt, setAttempt] = useState(0);
  const runningSeen = useRef(new Set<string>());
  useEffect(() => {
    if (!id || !active) return;
    let live = true;
    let source: EventSource;
    let notice: ReturnType<typeof setTimeout> | undefined;
    let latestId: string | null = null;
    let closedChecked = false;
    const clearNotice = () => { clearTimeout(notice); notice = undefined; };
    setConnection("connecting");
    try { source = openConversationEvents(id); }
    catch { setConnection("disconnected"); onSessionCheck(); return; }
    source.onopen = () => { if (live) { clearNotice(); closedChecked = false; setConnection("connected"); } };
    const receive = (event: Event) => {
      if (!live) return;
      const turn = turnFrom((event as MessageEvent<string>).data);
      if (!turn) return;
      clearNotice();
      setConnection("connected");
      latestId = turn.id;
      onTurn(id, turn);
      if (turn.status === "running" && !runningSeen.current.has(turn.id)) {
        runningSeen.current.add(turn.id);
        onMaterialReady(id, turn.id);
      }
      if (!isActiveTurn(turn)) onFinished(id, turn.id);
    };
    const done = () => {
      if (!live) return;
      source.close();
      if (latestId) onFinished(id, latestId);
      else onSessionCheck();
    };
    const expired = () => { if (live) { source.close(); onExpired(); } };
    source.addEventListener("turn", receive);
    source.addEventListener("done", done);
    source.addEventListener("auth_expired", expired);
    source.onerror = () => {
      if (!live) return;
      if (source.readyState === EventSource.CLOSED) {
        clearNotice(); setConnection("disconnected");
        if (!closedChecked) { closedChecked = true; onSessionCheck(); }
      } else if (!notice) notice = setTimeout(() => { if (live) setConnection("disconnected"); }, 8000);
    };
    return () => {
      live = false; clearNotice();
      source.removeEventListener("turn", receive); source.removeEventListener("done", done); source.removeEventListener("auth_expired", expired);
      source.close();
    };
  }, [id, active, attempt, onTurn, onMaterialReady, onFinished, onSessionCheck, onExpired]);
  const reconnect = useCallback(() => setAttempt((value) => value + 1), []);
  return { connection: active ? connection : "idle", reconnect };
}
