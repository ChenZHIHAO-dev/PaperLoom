import type { ModelConfigField } from "../../shared/modelConfig";

export interface ChatBudget {
  day: string;
  timezone: "UTC";
  limit: number;
  used: number;
  reserved: number;
  in_flight: number;
  remaining: number;
}

export interface ChatStatus {
  configured: boolean;
  missing_config_fields?: ModelConfigField[];
  revision: number;
  model: string;
  image_input: boolean;
  read_paper_figures?: boolean;
  budget: ChatBudget;
  limits: { question_chars: number; history_chars: number; max_turns: number; images_per_turn?: number; image_bytes?: number; model_images?: number; model_image_bytes?: number; documents_per_turn?: number; document_bytes?: number; document_chars?: number };
}

export interface ChatDocument {
  id: string;
  filename: string;
  mime: string;
  byte_size: number;
  characters: number;
  pages: number | null;
}
export interface ChatDocumentPreview extends ChatDocument {
  text: string;
}

export type TurnStatus = "queued" | "preparing" | "running" | "completed" | "failed" | "cancelled" | "interrupted";
export interface ChatTurn {
  id: string;
  user_text: string;
  assistant_text: string;
  status: TurnStatus;
  language: "zh" | "en";
  model: string;
  error_code: string | null;
  created_at: string;
  updated_at: string;
  input_tokens: number | null;
  output_tokens: number | null;
  total_tokens: number | null;
  usage_known: boolean;
  can_cancel: boolean;
  images?: VisionImage[];
  documents?: ChatDocument[];
  visuals?: VisualManifest | null;
}

export interface ConversationSummary {
  id: string;
  title: string;
  title_revision?: number;
  paper_id: string | null;
  paper_title: string | null;
  created_at: string;
  updated_at: string;
  active: boolean;
}

export interface ChatMaterial {
  scope: "full_text" | "abstract" | "card";
  format: "html" | "pdf" | "abstract" | "editorial_card";
  source_url: string;
  fallback_reason: string | null;
  visuals?: VisualManifest | null;
}
export interface Conversation extends Omit<ConversationSummary, "active"> {
  material: ChatMaterial | null;
  turns: ChatTurn[];
}

export interface ChatPaper {
  id: string;
  title: string;
  has_full_text: boolean;
  analysis_status: string | null;
}
export interface ChatPageResult<T> {
  items: T[];
  total: number;
  offset: number;
  limit: number;
  has_more: boolean;
  next_offset: number | null;
}
export interface SendPayload {
  content: string;
  language: "zh" | "en";
  request_id: string;
  expected_revision: number;
  image_ids: string[];
  document_ids: string[];
}
export interface SendResult {
  turn: ChatTurn;
  conversation: ConversationSummary;
  budget: ChatBudget;
  duplicate: boolean;
}
export interface RetrySend {
  conversationId: string;
  payload: SendPayload;
}
export type Translate = (zh: string, en: string) => string;
import type { VisionImage, VisualManifest } from "../../shared/types";
