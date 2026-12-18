import { useCallback, useEffect, useRef, useState } from "react";
import { cancelTurn, ChatError, createConversation, deleteConversation, getChatStatus, getConversation, getConversations, renameConversation, sendTurn } from "./api";
import { characters, isActiveTurn, safeChatError } from "./copy";
import { mergeConversation, mergeTurns } from "./conversation";
import { useChatRead } from "./useChatRead";
import { useChatStream } from "./useChatStream";
import { useChatImages } from "./useChatImages";
import { useChatDocuments } from "./useChatDocuments";
import type { ChatPaper, ChatTurn, RetrySend } from "./types";

function requestId() {
  if (typeof crypto.randomUUID === "function") return crypto.randomUUID();
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = bytes[6] & 15 | 64;
  bytes[8] = bytes[8] & 63 | 128;
  const hex = [...bytes].map((value) => value.toString(16).padStart(2, "0")).join("");
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

export function useChatWorkspace({ routeId, onSelect, onExpired, contextPaper }: {
  routeId: string | null;
  onSelect: (id: string | null) => void;
  onExpired: () => void;
  contextPaper?: ChatPaper;
}) {
  const [selectedId, setSelectedId] = useState(routeId);
  const selected = useRef(selectedId);
  const [offset, setOffset] = useState(0);
  const [draft, setDraftValue] = useState("");
  const [paper, setPaperValue] = useState<ChatPaper | null>(null);
  const [retry, setRetry] = useState<RetrySend | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Error | null>(null);
  const [feedback, setFeedback] = useState<"duplicate" | "deleted" | "cancelled" | null>(null);
  const live = useRef(true);
  const pending = useRef(false);
  const mutations = useRef(new Map<AbortController, ReturnType<typeof setTimeout>>());
  const finished = useRef(new Set<string>());
  const attachmentChanged = useCallback(() => { setRetry(null); setError(null); setFeedback(null); }, []);
  const images = useChatImages(attachmentChanged, onExpired);
  useEffect(() => {
    live.current = true;
    return () => { live.current = false; for (const [controller, timer] of mutations.current) { controller.abort(); clearTimeout(timer); } mutations.current.clear(); };
  }, []);

  const status = useChatRead("status", getChatStatus, onExpired);
  const documents = useChatDocuments(attachmentChanged, onExpired, status.value?.limits);
  const contextId = contextPaper?.id;
  const readHistory = useCallback((signal: AbortSignal) => getConversations(offset, signal, contextId), [offset, contextId]);
  const history = useChatRead(`${contextId ?? ""}:${offset}`, readHistory, onExpired);
  const readConversation = useCallback((signal: AbortSignal) => getConversation(selectedId!, signal), [selectedId]);
  const conversation = useChatRead(selectedId, readConversation, onExpired, mergeConversation);
  const active = !!conversation.value?.turns.some(isActiveTurn);

  const resetDraft = useCallback(() => { setDraftValue(""); setRetry(null); setError(null); setFeedback(null); images.discard(); documents.discard(); }, [images.discard, documents.discard]);
  const selectConversation = useCallback((id: string | null) => {
    if (pending.current || id === selected.current) return;
    selected.current = id;
    setSelectedId(id);
    conversation.clear();
    setPaperValue(null);
    resetDraft();
    onSelect(id);
  }, [conversation.clear, onSelect, resetDraft]);
  const newChat = useCallback(() => {
    if (pending.current) return;
    if (selected.current === null) { resetDraft(); setPaperValue(null); }
    else selectConversation(null);
  }, [resetDraft, selectConversation]);
  useEffect(() => {
    if (routeId !== selected.current) {
      selected.current = routeId;
      setSelectedId(routeId);
      conversation.clear();
      setPaperValue(null);
      resetDraft();
    }
  }, [routeId, conversation.clear, resetDraft]);
  useEffect(() => {
    const page = history.value;
    if (page && offset > 0 && !page.items.length) setOffset(page.total ? Math.floor((page.total - 1) / page.limit) * page.limit : 0);
  }, [history.value, offset]);

  const receiveTurn = useCallback((id: string, turn: ChatTurn) => {
    if (selected.current !== id) return;
    conversation.update((previous) => previous && { ...previous, updated_at: turn.updated_at, turns: mergeTurns(previous.turns, [turn]) }, id);
  }, [conversation.update]);
  const materialReady = useCallback((id: string) => { if (selected.current === id) conversation.refresh(); }, [conversation.refresh]);
  const finishTurn = useCallback((id: string, turnId: string) => {
    if (finished.current.has(turnId)) return;
    finished.current.add(turnId);
    if (selected.current === id) conversation.refresh();
    status.refresh();
    history.refresh();
  }, [conversation.refresh, status.refresh, history.refresh]);
  const checkSession = useCallback(() => { status.refresh(); conversation.refresh(); }, [status.refresh, conversation.refresh]);
  const stream = useChatStream({ id: selectedId, active, onTurn: receiveTurn, onMaterialReady: materialReady, onFinished: finishTurn, onSessionCheck: checkSession, onExpired });

  function beginMutation() {
    if (pending.current) return null;
    pending.current = true;
    setBusy(true);
    setError(null);
    setFeedback(null);
    const controller = new AbortController();
    mutations.current.set(controller, setTimeout(() => controller.abort(), 20000));
    return controller;
  }
  function endMutation(controller: AbortController) {
    clearTimeout(mutations.current.get(controller));
    mutations.current.delete(controller);
    pending.current = false;
    if (live.current) setBusy(false);
  }
  function setDraft(value: string) {
    setDraftValue(value);
    setRetry(null);
    setError(null);
    setFeedback(null);
  }
  function setPaper(value: ChatPaper | null) {
    if (selected.current !== null || pending.current) return;
    setPaperValue(value);
    setRetry(null);
  }

  async function send(language: "zh" | "en", repeat = false) {
    const stored = repeat ? retry : null;
    if ((repeat && !stored) || (!draft.trim() && !images.ids.length && !documents.ids.length) || !images.ready || !documents.ready || pending.current ||
      (stored && (stored.conversationId !== selected.current || stored.payload.content !== draft || JSON.stringify(stored.payload.image_ids) !== JSON.stringify(images.ids) || JSON.stringify(stored.payload.document_ids) !== JSON.stringify(documents.ids)))) return;
    if (!stored && (!status.value?.configured || status.value.budget.remaining < 1 || active || (selectedId && !conversation.value))) return;
    const limits = status.value?.limits;
    if (!stored && limits && (characters(draft) > limits.question_chars || (conversation.value?.turns.length ?? 0) >= limits.max_turns ||
      (conversation.value?.turns.reduce((sum, turn) => sum + characters(turn.user_text) + characters(turn.assistant_text) + (turn.documents?.reduce((total, document) => total + document.characters, 0) ?? 0), 0) ?? 0) + characters(draft) + documents.items.reduce((sum, item) => sum + (item.document?.characters ?? 0), 0) > limits.history_chars)) return;
    const controller = beginMutation();
    if (!controller) return;
    let target = selected.current;
    let attempt: RetrySend | null = stored;
    try {
      if (!target) {
        const created = await createConversation(contextId ?? paper?.id ?? null, controller.signal, language);
        if (!live.current) return;
        target = created.id;
        selected.current = target;
        conversation.accept(created, target, true);
        setSelectedId(target);
        setPaperValue(null);
        onSelect(target);
        setOffset(0);
        history.refresh();
      }
      attempt = stored ?? { conversationId: target, payload: { content: draft, language, request_id: requestId(), expected_revision: status.value!.revision, image_ids: [...images.ids], document_ids: [...documents.ids] } };
      const response = await sendTurn(target, attempt.payload, controller.signal);
      if (!live.current) return;
      conversation.update((previous) => previous && { ...previous, ...response.conversation, turns: mergeTurns(previous.turns, [response.turn]) }, target);
      status.update((previous) => previous && { ...previous, budget: response.budget });
      setRetry(null);
      setDraftValue("");
      images.accepted();
      documents.accepted();
      setFeedback(response.duplicate ? "duplicate" : null);
      setOffset(0);
      history.refresh();
      if (!isActiveTurn(response.turn)) finishTurn(target, response.turn.id);
    } catch (failure) {
      if (!live.current) return;
      if (failure instanceof ChatError && failure.status === 401) { onExpired(); return; }
      setError(safeChatError(failure));
      const uncertain = !(failure instanceof ChatError) || failure.status >= 500;
      setRetry(uncertain && attempt ? attempt : null);
      conversation.refresh();
      status.refresh();
      history.refresh();
    } finally { endMutation(controller); }
  }

  async function cancel(turn: ChatTurn) {
    const id = selected.current;
    if (!id || !turn.can_cancel || !["queued", "preparing"].includes(turn.status)) return;
    const controller = beginMutation();
    if (!controller) return;
    try {
      const cancelled = await cancelTurn(id, turn.id, controller.signal);
      if (!live.current) return;
      receiveTurn(id, cancelled);
      setFeedback(cancelled.status === "cancelled" ? "cancelled" : null);
      finishTurn(id, cancelled.id);
    } catch (failure) {
      if (!live.current) return;
      if (failure instanceof ChatError && failure.status === 401) onExpired();
      else { setError(safeChatError(failure)); conversation.refresh(); status.refresh(); }
    } finally { endMutation(controller); }
  }

  async function remove(id: string) {
    const controller = beginMutation();
    if (!controller) return false;
    try {
      await deleteConversation(id, controller.signal);
      if (!live.current) return false;
      conversation.clear();
      selected.current = null;
      setSelectedId(null);
      setPaperValue(null);
      resetDraft();
      setFeedback("deleted");
      onSelect(null);
      history.clear();
      history.refresh();
      return true;
    } catch (failure) {
      if (!live.current) return false;
      if (failure instanceof ChatError && failure.status === 401) onExpired();
      else { setError(safeChatError(failure)); conversation.refresh(); history.refresh(); }
      return false;
    } finally { endMutation(controller); }
  }

  async function rename(title: string, expectedRevision: number) {
    const id = selected.current;
    if (!id) return false;
    const controller = beginMutation();
    if (!controller) return false;
    try {
      const summary = await renameConversation(id, title, expectedRevision, controller.signal);
      if (!live.current) return false;
      conversation.update((previous) => previous && { ...previous, ...summary }, id);
      history.update((previous) => previous && { ...previous, items: previous.items.map((item) => item.id === id ? summary : item) });
      history.refresh();
      return true;
    } catch (failure) {
      if (!live.current) return false;
      if (failure instanceof ChatError && failure.status === 401) onExpired();
      else { setError(safeChatError(failure)); conversation.refresh(); history.refresh(); }
      return false;
    } finally { endMutation(controller); }
  }

  const refresh = useCallback(() => { status.refresh(); history.refresh(); conversation.refresh(); }, [status.refresh, history.refresh, conversation.refresh]);
  return { selectedId, status, history, conversation, offset, setOffset, draft, setDraft, paper, setPaper, retry, busy, error, feedback, images, documents,
    active, stream, selectConversation, newChat, send, cancel, remove, rename, refresh };
}
