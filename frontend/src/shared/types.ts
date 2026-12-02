export type Locale = "zh" | "en";
export type Theme = "light" | "dark" | "system";
export type View =
  "discover" | "search" | "library" | "deadlines" | "settings" | "profile";
export interface User {
  id: number | string;
  username: string;
  role?: string;
}
export interface Topic {
  id: string;
  label_zh: string;
  label_en: string;
}
export interface Paper {
  id: string;
  arxiv_id: string;
  title: string;
  title_zh: string;
  authors: string[];
  year: number;
  venue: string;
  topic: string;
  topic_label_zh: string;
  topic_label_en: string;
  abstract: string;
  summary_zh: string;
  summary_en: string;
  tags: string[];
  url: string;
  pdf_url: string;
  cover_style: string;
  saved: boolean;
  note: string;
  reading_scope: string;
  source: string;
  published_at: string;
  abstract_is_excerpt?: boolean;
  bibliography_only?: boolean;
  source_url?: string;
  last_synced_at?: string;
  source_version?: string;
  author_list_complete?: boolean;
  reading: Record<string, string>;
  reading_sources?: {
    field: string;
    label: string;
    url: string;
    pdf_page?: number;
    section?: string;
  }[];
  conditions?: {
    models?: string | string[];
    hardware?: string | string[];
    workloads?: string | string[];
    metrics?: string | string[];
    source_url?: string;
    source_label?: string;
  };
  review_scope_zh?: string;
  review_scope_en?: string;
}
export interface PaperList {
  items: Paper[];
  total: number;
}
export interface Conference {
  id: string;
  name?: string;
  short_name?: string;
  title?: string;
  field_zh?: string;
  field_en?: string;
  website?: string;
  url?: string;
  deadline?: string | null;
  timezone?: string;
  confirmed?: boolean;
  year?: number;
  location?: string;
  main_start_date?: string;
  main_end_date?: string;
  date_note_zh?: string;
  date_note_en?: string;
  start_date?: string;
  end_date?: string;
  events?: DeadlineEvent[];
  unknown_reason?: string;
  reason_zh?: string;
  reason_en?: string;
  track?: string;
  eligibility_note_zh?: string;
  eligibility_note_en?: string;
}

export interface DeadlineEvent {
  type: string;
  label_zh: string;
  label_en: string;
  date: string;
  timezone: string | null;
  time?: string | null;
  utc?: string | null;
  status?: string;
  track?: string;
  precision: "date" | "minute";
  source_url: string;
  verified_at?: string;
}
export interface SourceRecord {
  id: string;
  name: string;
  kind: string;
  url: string;
  status: string;
  records: number;
  last_sync: string | null;
  last_attempt: string | null;
  error: string | null;
  enabled: boolean;
  warning?: string | null;
  primary_url?: string;
  fetch_url?: string;
  channel?: string;
}
export interface SourceStatus {
  sources: SourceRecord[];
  job: {
    id: string;
    status: string;
    started_at?: string;
    finished_at?: string;
    imported: number;
    errors: string[];
  } | null;
  total_records: number;
  seed_records: number;
  live_records: number;
  refresh_available: boolean;
}
