import { isActiveTurn } from "./copy";
import type { ChatTurn, Conversation } from "./types";

export function newestTurn(previous: ChatTurn, next: ChatTurn) {
  if (next.updated_at < previous.updated_at) return previous;
  if (next.updated_at === previous.updated_at && (
    (!isActiveTurn(previous) && isActiveTurn(next)) ||
    (next.status === previous.status && next.assistant_text.length < previous.assistant_text.length)
  )) return previous;
  return next;
}

export function mergeTurns(previous: ChatTurn[], next: ChatTurn[]) {
  const merged = new Map(previous.map((turn) => [turn.id, turn]));
  for (const turn of next) merged.set(turn.id, merged.has(turn.id) ? newestTurn(merged.get(turn.id)!, turn) : turn);
  return [...merged.values()];
}

export function mergeConversation(previous: Conversation, next: Conversation): Conversation {
  if (previous.id !== next.id) return next;
  const keepTitle = (previous.title_revision ?? 0) > (next.title_revision ?? 0) ||
    ((previous.title_revision ?? 0) === (next.title_revision ?? 0) && previous.updated_at > next.updated_at);
  return { ...next, ...(keepTitle ? { title: previous.title, title_revision: previous.title_revision } : {}), turns: mergeTurns(previous.turns, next.turns) };
}
