import type { ChatDocument, ChatDocumentPreview, ChatPageResult, ChatPaper, ChatStatus, ChatTurn, Conversation, ConversationSummary, SendPayload, SendResult } from "./types";
import type { VisionImage } from "../../shared/types";

export class ChatError extends Error {
  constructor(public status: number, public code: string) { super(code); }
}

async function request<T>(path: string, options: RequestInit = {}, prefix = "/api/v1/chat"): Promise<T> {
  const response = await fetch(`${prefix}${path}`, {
    credentials: "same-origin", ...options,
    headers: { "Content-Type": "application/json", ...options.headers },
  });
  if (!response.ok) {
    let code = "request_failed";
    try {
      const body = await response.json();
      if (typeof body?.detail?.code === "string") code = body.detail.code;
    } catch { /* Provider/server bodies are never displayed or logged. */ }
    throw new ChatError(response.status, code);
  }
  return response.status === 204 ? undefined as T : response.json() as Promise<T>;
}

export const getChatStatus = (signal?: AbortSignal) => request<ChatStatus>("/status", { signal });
export function getConversations(offset: number, signal?: AbortSignal, paperId?: string) {
  const params = new URLSearchParams({ offset: String(offset), limit: "20" });
  if (paperId) params.set("paper_id", paperId);
  return request<ChatPageResult<ConversationSummary>>(`/conversations?${params}`, { signal });
}
export const getConversation = (id: string, signal?: AbortSignal) => request<Conversation>(`/conversations/${encodeURIComponent(id)}`, { signal });
export const createConversation = (paperId: string | null, signal?: AbortSignal, language: "zh" | "en" = "zh") => request<Conversation>("/conversations", { method: "POST", body: JSON.stringify({ paper_id: paperId, language }), signal });
export const sendTurn = (id: string, payload: SendPayload, signal?: AbortSignal) => request<SendResult>(`/conversations/${encodeURIComponent(id)}/turns`, { method: "POST", body: JSON.stringify(payload), signal });
export const cancelTurn = (conversationId: string, turnId: string, signal?: AbortSignal) => request<ChatTurn>(`/conversations/${encodeURIComponent(conversationId)}/turns/${encodeURIComponent(turnId)}/cancel`, { method: "POST", body: "{}", signal });
export const deleteConversation = (id: string, signal?: AbortSignal) => request<void>(`/conversations/${encodeURIComponent(id)}`, { method: "DELETE", signal });
export const renameConversation = (id: string, title: string, expectedTitleRevision: number, signal?: AbortSignal) => request<ConversationSummary>(`/conversations/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify({ title, expected_title_revision: expectedTitleRevision }), signal });
export const openConversationEvents = (id: string) => new EventSource(`/api/v1/chat/conversations/${encodeURIComponent(id)}/events`);
export const uploadChatImage = (file: File, signal?: AbortSignal) => request<VisionImage>("/uploads", { method: "POST", body: file, headers: { "Content-Type": file.type, "X-Filename": encodeURIComponent(file.name) }, signal }, "/api/v1/vision");
export const deleteChatUpload = (id: string, signal?: AbortSignal) => request<void>(`/uploads/${encodeURIComponent(id)}`, { method: "DELETE", signal }, "/api/v1/vision");
export const uploadChatDocument = (file: File, signal?: AbortSignal) => request<ChatDocument>("/documents", { method: "POST", body: file, headers: { "Content-Type": file.type || "application/octet-stream", "X-Filename": encodeURIComponent(file.name) }, signal });
export const getChatDocument = (id: string, signal?: AbortSignal) => request<ChatDocumentPreview>(`/documents/${encodeURIComponent(id)}`, { signal });
export const deleteChatDocument = (id: string, signal?: AbortSignal) => request<void>(`/documents/${encodeURIComponent(id)}`, { method: "DELETE", signal });
export function searchChatPapers(q: string, offset: number, signal?: AbortSignal) {
  const query = new URLSearchParams({ q, offset: String(offset), limit: "10" });
  return request<ChatPageResult<ChatPaper>>(`/papers?${query}`, { signal });
}
