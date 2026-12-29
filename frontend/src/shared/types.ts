export type Locale = "zh" | "en";
export type Theme = "light" | "dark" | "system";
export interface VisionImage {
  id: string;
  url: string;
  filename: string;
  mime: string;
  width: number;
  height: number;
  kind: "upload" | "paper_page";
  page?: number;
  label?: string;
  source_url?: string;
}
export interface VisualManifest {
  status: "disabled" | "ready" | "partial" | "unavailable";
  images: VisionImage[];
  total_pages: number | null;
  candidate_pages: number[];
  selected_pages: number[];
  omitted_pages: number[];
  failed_pages: number[];
  reason: string | null;
  source_url: string;
  parser_version: string;
}
export type View =
  | "discover"
  | "search"
  | "library"
  | "space"
  | "deadlines"
  | "chat"
  | "settings"
  | "profile";
export interface User {
  id: number | string;
  username: string;
  role?: string;
}
export interface Topic {
  id: string;
  label_zh: string;
  label_en: string;
  group?: string;
  parent_id?: string | null;
  acquisition_preset?: {
    categories: string[];
    keywords: string[];
  };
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
  topic_ids?: string[];
  topic_assignment?: string;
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
  acquisition_sources?: {
    source_id: string;
    native_id: string;
    url: string;
    channel: string;
    name: string;
  }[];
  published_at: string;
  doi?: string;
  author_reported_publication?: string;
  publication?: {
    status:
      | "unknown"
      | "author_reported"
      | "source_record"
      | "editorial_label"
      | "verified"
      | "review_required";
    venue: string | null;
    kind?: "conference" | "journal" | null;
    doi: string | null;
    source_url: string;
    year?: number | null;
    checked_at?: string | null;
    warning?: string | null;
    lookup_outcome?: "matched" | "no_match" | "incomplete" | "not_checked";
    provider_outcomes?: {
      provider: string;
      status: string;
      outcome: string;
      error_code?: string | null;
      retry_at?: string | null;
    }[];
    candidates?: {
      title: string;
      venue: string;
      kind?: "conference" | "journal" | null;
      year?: number | null;
      doi?: string | null;
      provider: string;
      source_url: string;
    }[];
    evidence?: {
      provider: string;
      url: string;
      method?: string;
      checked_at?: string;
    }[];
  };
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
  search_match?: {
    fields: string[];
    field: string;
    snippet: string;
    terms: string[];
  };
}
export interface PaperList {
  items: Paper[];
  total: number;
  offset?: number;
  limit?: number;
  has_more?: boolean;
  next_offset?: number | null;
}
export interface Conference {
  recent_date_change?: boolean;
  date_changes?: DeadlineChange[];
  research_tags?: string[];
  submission_eligibility?:
    "new_submission" | "existing_abstract" | "closed" | "unknown";
  edition_summaries?: {
    year: number;
    location?: string;
    main_start_date?: string;
    main_end_date?: string;
    date_note_zh?: string;
    date_note_en?: string;
    source_checked_at?: string;
    start_date?: string;
    end_date?: string;
    website?: string;
    source_kind?: string;
  }[];
  id: string;
  name?: string;
  short_name?: string;
  title?: string;
  full_name?: string;
  kind?: "conference" | "journal";
  ccf_rank?: string | null;
  ccf_field_id?: string;
  ccf_field_zh?: string;
  ccf_field_en?: string;
  classification_source?: string;
  bibliography_url?: string;
  source_kind?: string;
  source_checked_at?: string;
  community_checked_at?: string;
  date_conflict?: boolean;
  conflicting_events?: {
    type: string;
    official_date: string;
    community_date: string;
  }[];
  date_status?: string;
  next_deadline?: DeadlineEvent | null;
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

export interface DeadlineChange {
  edition_year: number;
  track: string;
  type: string;
  label_zh?: string;
  label_en?: string;
  source_kind: "community" | "official";
  source_url: string;
  precision: "date" | "minute";
  timezone: string | null;
  before: string;
  after: string;
  detected_at: string;
}

export interface DeadlineEvent {
  source_checked_at?: string | null;
  days_remaining?: number | null;
  edition_year?: number;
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
  source_kind?: string;
  is_deadline?: boolean;
  requires_existing_abstract?: boolean;
}

interface ConferenceField {
  id: string;
  label_zh: string;
  label_en: string;
}

export interface DeadlineSync {
  status?: string;
  last_attempt?: string | null;
  last_success?: string | null;
  next_check?: string | null;
  message?: string | null;
  error?: string | null;
  interval_hours?: number;
  provider_status?: Record<string, {
    status?: string;
    last_attempt?: string | null;
    last_success?: string | null;
    error_class?: "timeout" | "http_error" | "parse_error" | "redirect_blocked" | null;
  }>;
}

export interface ConferenceList {
  coverage?: { official: number; community: number; unknown: number; total: number };
  items: Conference[];
  total: number;
  offset: number;
  limit: number;
  fields?: ConferenceField[];
  sync?: DeadlineSync;
}
interface SourceRecord {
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
  scope?: string;
  pagination?: string;
}
export interface IngestionConfig {
  sources: string[];
  mode: "incremental" | "backfill";
  categories?: string[];
  date_from?: string;
  date_to?: string;
  max_candidates?: number | null;
  // Historical responses retain paging; new UI requests send max_candidates only.
  page_size?: number;
  max_pages?: number;
  max_new_papers?: number | null;
  keywords: string[];
  exclude_keywords: string[];
  research_topics?: string[];
}
interface IngestionStats {
  fetched: number;
  inserted: number;
  updated: number;
  unchanged: number;
  older_skipped: number;
  filtered: number;
  invalid: number;
  missing_abstract: number;
  pages: number;
  failed: number;
  deferred?: number;
}
interface IngestionCheckpoint {
  offset: number;
  pages: number;
  total?: number | null;
  complete: boolean;
  channel?: string;
  reason?: string;
  coverage?: string;
  filter_reasons?: Record<string, number>;
}
export interface SourceJob {
  id: string;
  status: string;
  started_at?: string;
  finished_at?: string;
  imported: number;
  errors: string[];
  config?: IngestionConfig | null;
  stats?: IngestionStats | null;
  checkpoints?: Record<string, IngestionCheckpoint>;
  resumable?: boolean;
  window_start?: string;
  window_end?: string;
}
export interface SourceStatus {
  sources: SourceRecord[];
  job: SourceJob | null;
  total_records: number;
  seed_records: number;
  live_records: number;
  refresh_available: boolean;
  retry_after?: number;
}

export interface CollectionSchedule {
  enabled: boolean;
  interval_minutes: number;
  config: IngestionConfig;
  next_run_at: string | null;
  last_run_at?: string | null;
  last_job_id?: string | null;
  last_error?: string | null;
  running?: boolean;
  updated_at?: string | null;
}

export interface PublicationVerificationSchedule {
  enabled: boolean;
  retry_interval_days: number;
  updated_at: string;
  next_check_at: string | null;
}

export interface PublicationBackfillStatus {
  schedule?: PublicationVerificationSchedule;
  eligible?: number;
  eligible_ready?: number;
  eligible_blocked?: number;
  lookup_outcomes?: {
    matched: number;
    no_match: number;
    incomplete: number;
    not_checked: number;
  };
  providers?: {
    id: string;
    name: string;
    status: "ready" | "cooldown" | "blocked";
    last_outcome?: string | null;
    error_code?: string | null;
    message?: string | null;
    retry_at?: string | null;
    cooldown_seconds?: number;
    requests?: number;
    successes?: number;
    no_matches?: number;
    failures?: number;
    skipped?: number;
  }[];
  total: number;
  linked: number;
  pending: number;
  checked: number;
  last_run_at?: string | null;
  last_stats?: Record<string, number> | null;
  last_error?: string | null;
  running: boolean;
}
