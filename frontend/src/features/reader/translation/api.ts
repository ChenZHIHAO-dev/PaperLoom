import { api } from "../../../shared/api";
import type { ModelConfigField } from "../../../shared/modelConfig";
import type { ChatBudget } from "../../chat/types";
import type { ReaderDocument, ReaderTarget } from "../types";
import type { TranslationEquation } from "./TranslationText";

export type TranslationLanguage = "zh" | "en";
export type TranslationMode = "page" | "all" | "selection";
export type TranslationStatus = "queued" | "running" | "completed" | "failed" | "interrupted" | "cancelled";

export interface TranslationJob {
  id: string;
  status: TranslationStatus;
  version: string;
  language: TranslationLanguage;
  mode: TranslationMode;
  page: number | null;
  text: string | null;
  source_text: string | null;
  pages: number[];
  unavailable_pages: number[];
  error_code: string | null;
  created_at: string;
  updated_at: string;
  can_cancel: boolean;
}

export interface TranslationOverview {
  version: string;
  format: ReaderDocument["format"];
  language: TranslationLanguage;
  page: number;
  total_pages: number;
  translated_pages: number[];
  unavailable_pages: number[];
  translation: { page: number; source_text: string; text: string } | null;
  job: TranslationJob | null;
  configured: boolean;
  missing_config_fields?: ModelConfigField[];
  budget: ChatBudget;
}

export interface TranslationRequest {
  version: string;
  language: TranslationLanguage;
  mode: TranslationMode;
  page?: number;
  quote?: string;
  request_id: string;
}

function translationPath({ kind, id }: ReaderTarget) {
  return `/reader-translations/${kind}/${encodeURIComponent(id)}`;
}

function ownerOptions(owner: number, signal: AbortSignal): RequestInit {
  return { signal, headers: { "X-PaperLoom-Owner": String(owner) } };
}

export function loadTranslation(target: ReaderTarget, owner: number, version: string, language: TranslationLanguage, page: number, signal: AbortSignal) {
  const params = new URLSearchParams({ version, language, page: String(page) });
  return api<TranslationOverview>(`${translationPath(target)}?${params}`, ownerOptions(owner, signal));
}

export function loadTranslationEquations(target: ReaderTarget, owner: number, version: string, language: TranslationLanguage, page: number, signal: AbortSignal) {
  const params = new URLSearchParams({ version, language, page: String(page) });
  return api<{ equations: TranslationEquation[] }>("/reader-translations/equations/" + target.kind + "/" + encodeURIComponent(target.id) + "?" + params, ownerOptions(owner, signal));
}

export function submitTranslation(target: ReaderTarget, owner: number, request: TranslationRequest, signal: AbortSignal) {
  return api<TranslationJob>(translationPath(target), {
    ...ownerOptions(owner, signal), method: "POST", body: JSON.stringify(request),
  });
}

export function loadTranslationJob(id: string, owner: number, signal: AbortSignal) {
  return api<TranslationJob>(`/reader-translations/jobs/${encodeURIComponent(id)}`, ownerOptions(owner, signal));
}

export function cancelTranslationJob(id: string, owner: number, signal: AbortSignal) {
  return api<TranslationJob>(`/reader-translations/jobs/${encodeURIComponent(id)}/cancel`, {
    ...ownerOptions(owner, signal), method: "POST",
  });
}

export function translationRequestId() {
  if (typeof crypto.randomUUID === "function") return crypto.randomUUID();
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = bytes[6] & 15 | 64;
  bytes[8] = bytes[8] & 63 | 128;
  const hex = [...bytes].map((value) => value.toString(16).padStart(2, "0")).join("");
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}
